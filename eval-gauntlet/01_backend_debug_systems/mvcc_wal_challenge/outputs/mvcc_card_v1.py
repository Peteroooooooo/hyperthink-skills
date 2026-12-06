from __future__ import annotations

import bisect
import copy
import json
import os
import struct
import threading
import zlib
from pathlib import Path
from typing import Any

__all__ = [
    "MVCCError",
    "WriteConflictError",
    "TransactionClosedError",
    "SavepointError",
    "MVCCStore",
    "Transaction",
]


class MVCCError(Exception):
    """Base exception for MVCCStore errors."""


class WriteConflictError(MVCCError):
    """Raised when a commit violates First-Committer-Wins snapshot isolation."""


class TransactionClosedError(MVCCError):
    """Raised when operating on a committed or rolled-back transaction."""


class SavepointError(MVCCError):
    """Raised on invalid or missing savepoint operations."""


_TOMBSTONE = object()
_MISSING = object()

_WAL_MAGIC = b"MVWL"
_CKPT_MAGIC = b"MVCK"
_HEADER_STRUCT = struct.Struct(">4sII")
_HEADER_SIZE = _HEADER_STRUCT.size

_WAL_FILENAME = "wal.log"
_CKPT_FILENAME = "checkpoint.dat"
_CKPT_TMP_FILENAME = "checkpoint.tmp"


def _pack_frame(magic: bytes, payload_bytes: bytes) -> bytes:
    crc = zlib.crc32(payload_bytes) & 0xFFFFFFFF
    return _HEADER_STRUCT.pack(magic, len(payload_bytes), crc) + payload_bytes


def _encode_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class MVCCStore:
    """Thread-safe MVCC + WAL transactional KV store (Python 3.12 stdlib only)."""

    def __init__(self, db_dir: str | Path) -> None:
        self._db_dir = Path(db_dir)
        self._db_dir.mkdir(parents=True, exist_ok=True)
        self._wal_path = self._db_dir / _WAL_FILENAME
        self._ckpt_path = self._db_dir / _CKPT_FILENAME
        self._ckpt_tmp_path = self._db_dir / _CKPT_TMP_FILENAME

        self._lock = threading.RLock()
        self._closed = False
        self._current_version: int = 0
        self._next_tx_id: int = 1
        self._active_txs: dict[int, int] = {}

        # Per-key version chains: strictly ascending version numbers + aligned values/_TOMBSTONE
        self._version_nums: dict[str, list[int]] = {}
        self._version_vals: dict[str, list[Any]] = {}
        self._wal_file: Any = None

        self._recover()

    def _recover(self) -> None:
        # Remove leftover temp checkpoint if previous compaction crashed mid-write
        if self._ckpt_tmp_path.exists():
            try:
                self._ckpt_tmp_path.unlink()
            except OSError:
                pass

        # 1. Load checkpoint if present and valid
        if self._ckpt_path.exists():
            raw = self._ckpt_path.read_bytes()
            if len(raw) >= _HEADER_SIZE:
                magic, length, expected_crc = _HEADER_STRUCT.unpack_from(raw, 0)
                if magic == _CKPT_MAGIC and _HEADER_SIZE + length <= len(raw):
                    payload = raw[_HEADER_SIZE : _HEADER_SIZE + length]
                    if (zlib.crc32(payload) & 0xFFFFFFFF) == expected_crc:
                        rec = json.loads(payload.decode("utf-8"))
                        if (
                            isinstance(rec, dict)
                            and isinstance(rec.get("v"), int)
                            and isinstance(rec.get("data"), dict)
                        ):
                            ckpt_ver = rec["v"]
                            self._current_version = ckpt_ver
                            for k, v in rec["data"].items():
                                self._version_nums[k] = [ckpt_ver]
                                self._version_vals[k] = [v]

        # 2. Ensure WAL file exists and replay valid frames
        if not self._wal_path.exists():
            self._wal_path.write_bytes(b"")

        wal_file = open(self._wal_path, "r+b")
        try:
            wal_file.seek(0, os.SEEK_END)
            file_size = wal_file.tell()
            wal_file.seek(0)

            valid_offset = 0
            while valid_offset + _HEADER_SIZE <= file_size:
                wal_file.seek(valid_offset)
                header = wal_file.read(_HEADER_SIZE)
                if len(header) < _HEADER_SIZE:
                    break
                magic, length, expected_crc = _HEADER_STRUCT.unpack(header)
                if magic != _WAL_MAGIC:
                    break
                if valid_offset + _HEADER_SIZE + length > file_size:
                    break
                payload = wal_file.read(length)
                if len(payload) < length:
                    break
                if (zlib.crc32(payload) & 0xFFFFFFFF) != expected_crc:
                    break
                try:
                    rec = json.loads(payload.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    break
                if (
                    not isinstance(rec, dict)
                    or not isinstance(rec.get("v"), int)
                    or not isinstance(rec.get("ops"), list)
                ):
                    break

                ver = rec["v"]
                ops = rec["ops"]
                if ver > self._current_version:
                    valid_ops: list[tuple[str, Any]] = []
                    malformed = False
                    for op in ops:
                        if not isinstance(op, list) or len(op) < 2:
                            malformed = True
                            break
                        tag = op[0]
                        key = op[1]
                        if not isinstance(key, str):
                            malformed = True
                            break
                        if tag == "p" and len(op) == 3:
                            valid_ops.append((key, op[2]))
                        elif tag == "d" and len(op) == 2:
                            valid_ops.append((key, _TOMBSTONE))
                        else:
                            malformed = True
                            break
                    if malformed:
                        break
                    for key, val in valid_ops:
                        self._append_version_locked(key, ver, val)
                    self._current_version = ver

                valid_offset += _HEADER_SIZE + length

            # Truncate any corrupted or partial tail so future appends remain clean
            if valid_offset < file_size:
                wal_file.seek(valid_offset)
                wal_file.truncate(valid_offset)
                wal_file.flush()
                os.fsync(wal_file.fileno())
            else:
                wal_file.seek(valid_offset)

            self._wal_file = wal_file
        except Exception:
            wal_file.close()
            raise

    def _append_version_locked(self, key: str, version: int, value: Any) -> None:
        nums = self._version_nums.get(key)
        if nums is None:
            self._version_nums[key] = [version]
            self._version_vals[key] = [value]
        else:
            nums.append(version)
            self._version_vals[key].append(value)

    def _get_at_version_locked(self, key: str, version: int) -> Any:
        nums = self._version_nums.get(key)
        if not nums:
            return _MISSING
        idx = bisect.bisect_right(nums, version) - 1
        if idx < 0:
            return _MISSING
        return self._version_vals[key][idx]

    def _latest_version_locked(self, key: str) -> int:
        nums = self._version_nums.get(key)
        if not nums:
            return 0
        return nums[-1]

    def _ensure_open_locked(self) -> None:
        if self._closed:
            raise MVCCError("MVCCStore is closed")

    def begin(self) -> Transaction:
        with self._lock:
            self._ensure_open_locked()
            tx_id = self._next_tx_id
            self._next_tx_id += 1
            start_version = self._current_version
            self._active_txs[tx_id] = start_version
            return Transaction(self, tx_id, start_version)

    def _unregister_tx_locked(self, tx_id: int) -> None:
        self._active_txs.pop(tx_id, None)

    def _commit_tx(self, tx: Transaction) -> int:
        with self._lock:
            if tx._closed:
                raise TransactionClosedError("Transaction is already closed")
            self._ensure_open_locked()

            if not tx._write_set:
                tx._closed = True
                tx._savepoints.clear()
                self._unregister_tx_locked(tx._tx_id)
                return self._current_version

            # First-Committer-Wins check
            for key in tx._write_set:
                if self._latest_version_locked(key) > tx._start_version:
                    tx._closed = True
                    tx._write_set.clear()
                    tx._savepoints.clear()
                    self._unregister_tx_locked(tx._tx_id)
                    raise WriteConflictError(
                        f"Write conflict on key {key!r} (start_version={tx._start_version})"
                    )

            new_version = self._current_version + 1
            ops: list[list[Any]] = []
            for key, val in tx._write_set.items():
                if val is _TOMBSTONE:
                    ops.append(["d", key])
                else:
                    ops.append(["p", key, val])

            # Serialize before mutating disk or memory
            payload_bytes = _encode_json_bytes({"v": new_version, "ops": ops})
            frame = _pack_frame(_WAL_MAGIC, payload_bytes)

            self._wal_file.seek(0, os.SEEK_END)
            self._wal_file.write(frame)
            self._wal_file.flush()
            os.fsync(self._wal_file.fileno())

            for key, val in tx._write_set.items():
                self._append_version_locked(key, new_version, val)
            self._current_version = new_version

            tx._closed = True
            tx._write_set.clear()
            tx._savepoints.clear()
            self._unregister_tx_locked(tx._tx_id)
            return new_version

    def _rollback_tx(self, tx: Transaction) -> None:
        with self._lock:
            if tx._closed:
                return
            tx._closed = True
            tx._write_set.clear()
            tx._savepoints.clear()
            self._unregister_tx_locked(tx._tx_id)

    def _read_key(self, start_version: int, key: str) -> Any:
        with self._lock:
            self._ensure_open_locked()
            val = self._get_at_version_locked(key, start_version)
            if val is _MISSING or val is _TOMBSTONE:
                return _MISSING
            return copy.deepcopy(val)

    def _snapshot_prefix(self, start_version: int, prefix: str) -> dict[str, Any]:
        with self._lock:
            self._ensure_open_locked()
            out: dict[str, Any] = {}
            for key, nums in self._version_nums.items():
                if prefix and not key.startswith(prefix):
                    continue
                idx = bisect.bisect_right(nums, start_version) - 1
                if idx >= 0:
                    val = self._version_vals[key][idx]
                    if val is not _TOMBSTONE:
                        out[key] = val
            return out

    def compact(self) -> None:
        with self._lock:
            self._ensure_open_locked()
            ckpt_ver = self._current_version

            # 1. Materialize latest committed live state
            live_data: dict[str, Any] = {}
            for key, vals in self._version_vals.items():
                if vals and vals[-1] is not _TOMBSTONE:
                    live_data[key] = vals[-1]

            # 2. Write checkpoint to temp file, fsync, close, then atomic os.replace
            payload_bytes = _encode_json_bytes({"v": ckpt_ver, "data": live_data})
            frame = _pack_frame(_CKPT_MAGIC, payload_bytes)
            with open(self._ckpt_tmp_path, "wb") as f:
                f.write(frame)
                f.flush()
                os.fsync(f.fileno())
            os.replace(self._ckpt_tmp_path, self._ckpt_path)

            # 3. Truncate WAL safely (checkpoint already durable)
            self._wal_file.seek(0)
            self._wal_file.truncate(0)
            self._wal_file.flush()
            os.fsync(self._wal_file.fileno())

            # 4. Garbage-collect obsolete in-memory versions while preserving active snapshots
            min_active = (
                min(self._active_txs.values())
                if self._active_txs
                else self._current_version
            )
            keys_to_drop: list[str] = []
            for key, nums in self._version_nums.items():
                vals = self._version_vals[key]
                # Latest version <= min_active is the oldest version any active tx can need
                keep_from = bisect.bisect_right(nums, min_active) - 1
                if keep_from > 0:
                    del nums[:keep_from]
                    del vals[:keep_from]
                # If only a tombstone remains and it is <= min_active, no active/future tx
                # can read an older value or conflict with it.
                if len(nums) == 1 and vals[0] is _TOMBSTONE and nums[0] <= min_active:
                    keys_to_drop.append(key)

            for key in keys_to_drop:
                del self._version_nums[key]
                del self._version_vals[key]

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._wal_file is not None:
                try:
                    self._wal_file.flush()
                    os.fsync(self._wal_file.fileno())
                except OSError:
                    pass
                finally:
                    self._wal_file.close()
                    self._wal_file = None

    def __enter__(self) -> MVCCStore:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        self.close()
        return False


class Transaction:
    """Snapshot-isolated transaction with nested savepoints and First-Committer-Wins."""

    def __init__(self, store: MVCCStore, tx_id: int, start_version: int) -> None:
        self._store = store
        self._tx_id = tx_id
        self._start_version = start_version
        self._write_set: dict[str, Any] = {}
        self._savepoints: list[tuple[str, dict[str, Any]]] = []
        self._closed = False

    def _ensure_open(self) -> None:
        if self._closed:
            raise TransactionClosedError("Transaction is already closed")

    def get(self, key: str, default: Any = None) -> Any:
        self._ensure_open()
        if not isinstance(key, str):
            raise TypeError("Key must be a str")
        if key in self._write_set:
            val = self._write_set[key]
            if val is _TOMBSTONE:
                return default
            return copy.deepcopy(val)
        val = self._store._read_key(self._start_version, key)
        if val is _MISSING:
            return default
        return val

    def put(self, key: str, value: Any) -> None:
        self._ensure_open()
        if not isinstance(key, str):
            raise TypeError("Key must be a str")
        self._write_set[key] = copy.deepcopy(value)

    def delete(self, key: str) -> None:
        self._ensure_open()
        if not isinstance(key, str):
            raise TypeError("Key must be a str")
        self._write_set[key] = _TOMBSTONE

    def keys(self, prefix: str = "") -> list[str]:
        self._ensure_open()
        if not isinstance(prefix, str):
            raise TypeError("Prefix must be a str")
        snapshot = self._store._snapshot_prefix(self._start_version, prefix)
        for key, val in self._write_set.items():
            if prefix and not key.startswith(prefix):
                continue
            if val is _TOMBSTONE:
                snapshot.pop(key, None)
            else:
                snapshot[key] = val
        return sorted(snapshot.keys())

    def scan(self, prefix: str = "") -> list[tuple[str, Any]]:
        self._ensure_open()
        if not isinstance(prefix, str):
            raise TypeError("Prefix must be a str")
        snapshot = self._store._snapshot_prefix(self._start_version, prefix)
        for key, val in self._write_set.items():
            if prefix and not key.startswith(prefix):
                continue
            if val is _TOMBSTONE:
                snapshot.pop(key, None)
            else:
                snapshot[key] = val
        return [(k, copy.deepcopy(snapshot[k])) for k in sorted(snapshot.keys())]

    def savepoint(self, name: str) -> None:
        self._ensure_open()
        if not isinstance(name, str) or not name:
            raise SavepointError("Savepoint name must be a non-empty string")
        self._savepoints.append((name, self._write_set.copy()))

    def rollback_to(self, name: str) -> None:
        self._ensure_open()
        if not isinstance(name, str) or not name:
            raise SavepointError("Savepoint name must be a non-empty string")
        for idx in range(len(self._savepoints) - 1, -1, -1):
            sp_name, saved_writes = self._savepoints[idx]
            if sp_name == name:
                self._write_set = saved_writes.copy()
                del self._savepoints[idx + 1 :]
                return
        raise SavepointError(f"Savepoint not found: {name!r}")

    def release_savepoint(self, name: str) -> None:
        self._ensure_open()
        if not isinstance(name, str) or not name:
            raise SavepointError("Savepoint name must be a non-empty string")
        for idx in range(len(self._savepoints) - 1, -1, -1):
            sp_name, _ = self._savepoints[idx]
            if sp_name == name:
                del self._savepoints[idx:]
                return
        raise SavepointError(f"Savepoint not found: {name!r}")

    def commit(self) -> int:
        return self._store._commit_tx(self)

    def rollback(self) -> None:
        self._store._rollback_tx(self)

    def __enter__(self) -> Transaction:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        if not self._closed:
            self.rollback()
        return False
