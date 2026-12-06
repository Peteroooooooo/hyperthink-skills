from __future__ import annotations

import bisect
import copy
import json
import os
import struct
import threading
import weakref
import zlib
from pathlib import Path
from typing import Any, BinaryIO

__all__ = [
    "MVCCError",
    "WriteConflictError",
    "TransactionClosedError",
    "SavepointError",
    "MVCCStore",
    "Transaction",
]


class MVCCError(Exception):
    """Base exception for all MVCCStore errors."""


class WriteConflictError(MVCCError):
    """Raised when a transaction fails First-Committer-Wins conflict detection."""


class TransactionClosedError(MVCCError):
    """Raised when an operation is attempted on a committed or rolled-back transaction."""


class SavepointError(MVCCError):
    """Raised on invalid savepoint names or missing savepoints."""


_DELETED = object()
_WAL_MAGIC = b"MVWL"
_SNAP_MAGIC = b"MVSN"
_HEADER_STRUCT = struct.Struct(">4sII")  # magic (4B), payload_len (4B), crc32 (4B)


def _encode_frame(magic: bytes, payload_obj: Any) -> bytes:
    payload = json.dumps(payload_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    length = len(payload)
    crc = zlib.crc32(struct.pack(">I", length))
    crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
    return _HEADER_STRUCT.pack(magic, length, crc) + payload


def _decode_frame_from_stream(stream: BinaryIO, expected_magic: bytes) -> tuple[bool, Any, int]:
    """Read and validate one framed record from stream.

    Returns (ok, decoded_obj, end_offset). If ok is False, end_offset is the
    starting offset of the invalid/truncated frame.
    """
    start_pos = stream.tell()
    header = stream.read(_HEADER_STRUCT.size)
    if len(header) < _HEADER_STRUCT.size:
        return False, None, start_pos

    magic, length, expected_crc = _HEADER_STRUCT.unpack(header)
    if magic != expected_magic:
        return False, None, start_pos

    payload = stream.read(length)
    if len(payload) < length:
        return False, None, start_pos

    actual_crc = zlib.crc32(struct.pack(">I", length))
    actual_crc = zlib.crc32(payload, actual_crc) & 0xFFFFFFFF
    if actual_crc != expected_crc:
        return False, None, start_pos

    try:
        obj = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, None, start_pos

    return True, obj, stream.tell()


class Transaction:
    """MVCC transaction providing Snapshot Isolation and nested savepoints."""

    def __init__(self, store: MVCCStore, tx_id: int, start_version: int) -> None:
        self._store = store
        self._tx_id = tx_id
        self._start_version = start_version
        self._write_set: dict[str, Any] = {}
        self._savepoints: list[tuple[str, dict[str, Any]]] = []
        self._closed = False
        self._finalizer = weakref.finalize(self, store._unregister_tx, tx_id)

    def _ensure_open(self) -> None:
        if self._closed:
            raise TransactionClosedError("Transaction is already closed")

    def get(self, key: str, default: Any = None) -> Any:
        self._ensure_open()
        if key in self._write_set:
            val = self._write_set[key]
            if val is _DELETED:
                return default
            return copy.deepcopy(val)
        return self._store._read_at_version(key, self._start_version, default)

    def put(self, key: str, value: Any) -> None:
        self._ensure_open()
        if not isinstance(key, str):
            raise TypeError("Key must be a str")
        self._write_set[key] = copy.deepcopy(value)

    def delete(self, key: str) -> None:
        self._ensure_open()
        if not isinstance(key, str):
            raise TypeError("Key must be a str")
        self._write_set[key] = _DELETED

    def keys(self, prefix: str = "") -> list[str]:
        self._ensure_open()
        snapshot_keys = self._store._keys_at_version(self._start_version, prefix)
        result = set(snapshot_keys)
        for k, v in self._write_set.items():
            if k.startswith(prefix):
                if v is _DELETED:
                    result.discard(k)
                else:
                    result.add(k)
        return sorted(result)

    def scan(self, prefix: str = "") -> list[tuple[str, Any]]:
        self._ensure_open()
        snapshot_items = self._store._scan_at_version(self._start_version, prefix)
        merged: dict[str, Any] = dict(snapshot_items)
        for k, v in self._write_set.items():
            if k.startswith(prefix):
                if v is _DELETED:
                    merged.pop(k, None)
                else:
                    merged[k] = copy.deepcopy(v)
        return sorted(merged.items(), key=lambda item: item[0])

    def savepoint(self, name: str) -> None:
        self._ensure_open()
        if not isinstance(name, str) or not name:
            raise SavepointError("Savepoint name must be a non-empty string")
        # Shallow copy of _write_set is safe because values are deep-copied on put
        # and never mutated in place.
        self._savepoints.append((name, dict(self._write_set)))

    def rollback_to(self, name: str) -> None:
        self._ensure_open()
        if not isinstance(name, str) or not name:
            raise SavepointError("Savepoint name must be a non-empty string")
        for idx in range(len(self._savepoints) - 1, -1, -1):
            if self._savepoints[idx][0] == name:
                self._write_set = dict(self._savepoints[idx][1])
                # Keep the target savepoint; discard any inner savepoints after it.
                del self._savepoints[idx + 1 :]
                return
        raise SavepointError(f"Savepoint not found: {name!r}")

    def release_savepoint(self, name: str) -> None:
        self._ensure_open()
        if not isinstance(name, str) or not name:
            raise SavepointError("Savepoint name must be a non-empty string")
        for idx in range(len(self._savepoints) - 1, -1, -1):
            if self._savepoints[idx][0] == name:
                # Release target savepoint and all inner savepoints after it.
                del self._savepoints[idx:]
                return
        raise SavepointError(f"Savepoint not found: {name!r}")

    def commit(self) -> int:
        self._ensure_open()
        try:
            return self._store._commit_tx(self)
        finally:
            self._close_internal()

    def rollback(self) -> None:
        if self._closed:
            return
        self._close_internal()

    def _close_internal(self) -> None:
        if not self._closed:
            self._closed = True
            self._write_set.clear()
            self._savepoints.clear()
            self._finalizer()

    def __enter__(self) -> Transaction:
        self._ensure_open()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if not self._closed:
            self.rollback()


class MVCCStore:
    """Thread-safe MVCC + WAL transactional KV store with Snapshot Isolation."""

    def __init__(self, db_dir: str | Path) -> None:
        self._db_dir = Path(db_dir)
        self._db_dir.mkdir(parents=True, exist_ok=True)

        self._snapshot_path = self._db_dir / "snapshot.dat"
        self._snapshot_tmp_path = self._db_dir / "snapshot.tmp"
        self._wal_path = self._db_dir / "wal.log"

        self._lock = threading.RLock()
        self._version: int = 0
        # key -> list of (version, value | _DELETED), sorted ascending by version
        self._versions: dict[str, list[tuple[int, Any]]] = {}
        self._active_txs: dict[int, int] = {}  # tx_id -> start_version
        self._next_tx_id: int = 1
        self._wal_file: BinaryIO | None = None
        self._closed: bool = False

        self._recover()

    def _ensure_open(self) -> None:
        if self._closed:
            raise MVCCError("MVCCStore is closed")

    def _recover(self) -> None:
        # Clean up any stale temporary snapshot file from an interrupted compaction.
        if self._snapshot_tmp_path.exists():
            try:
                self._snapshot_tmp_path.unlink()
            except OSError:
                pass

        # 1. Load snapshot if present and valid.
        if self._snapshot_path.exists():
            with open(self._snapshot_path, "rb") as sf:
                ok, snap_obj, _ = _decode_frame_from_stream(sf, _SNAP_MAGIC)
            if ok and isinstance(snap_obj, dict):
                snap_ver = snap_obj.get("v")
                snap_data = snap_obj.get("data")
                if isinstance(snap_ver, int) and snap_ver >= 0 and isinstance(snap_data, dict):
                    self._version = snap_ver
                    for k, v in snap_data.items():
                        if isinstance(k, str):
                            self._versions[k] = [(snap_ver, v)]

        # 2. Ensure WAL exists and open in r+b mode for recovery + appending.
        if not self._wal_path.exists():
            with open(self._wal_path, "wb"):
                pass

        wal_file = open(self._wal_path, "r+b")
        try:
            wal_file.seek(0, os.SEEK_END)
            file_size = wal_file.tell()
            wal_file.seek(0)

            valid_offset = 0
            while valid_offset < file_size:
                ok, rec, end_offset = _decode_frame_from_stream(wal_file, _WAL_MAGIC)
                if not ok or not isinstance(rec, dict):
                    break

                rec_ver = rec.get("v")
                ops = rec.get("ops")
                if not isinstance(rec_ver, int) or rec_ver <= 0 or not isinstance(ops, list):
                    break

                # Validate ops structure before mutating state
                parsed_ops: list[tuple[str, str, Any]] = []
                valid_ops = True
                for entry in ops:
                    if not isinstance(entry, list) or len(entry) < 2:
                        valid_ops = False
                        break
                    op = entry[0]
                    key = entry[1]
                    if not isinstance(key, str):
                        valid_ops = False
                        break
                    if op == "P" and len(entry) == 3:
                        parsed_ops.append(("P", key, entry[2]))
                    elif op == "D" and len(entry) == 2:
                        parsed_ops.append(("D", key, _DELETED))
                    else:
                        valid_ops = False
                        break

                if not valid_ops:
                    break

                # Apply record if newer than snapshot version
                if rec_ver > self._version:
                    for op, key, val in parsed_ops:
                        chain = self._versions.get(key)
                        if chain is None:
                            self._versions[key] = [(rec_ver, val)]
                        else:
                            chain.append((rec_ver, val))
                    self._version = rec_ver

                valid_offset = end_offset

            # Truncate any corrupt or partially written tail so future appends stay clean.
            if valid_offset < file_size:
                wal_file.seek(valid_offset)
                wal_file.truncate(valid_offset)
                wal_file.flush()
                os.fsync(wal_file.fileno())
            else:
                wal_file.seek(valid_offset)

            # Compact in-memory version chains since no transactions are active yet.
            self._gc_versions_locked()
            self._wal_file = wal_file
        except Exception:
            wal_file.close()
            raise

    def begin(self) -> Transaction:
        with self._lock:
            self._ensure_open()
            tx_id = self._next_tx_id
            self._next_tx_id += 1
            start_ver = self._version
            self._active_txs[tx_id] = start_ver
            return Transaction(self, tx_id, start_ver)

    def _unregister_tx(self, tx_id: int) -> None:
        with self._lock:
            self._active_txs.pop(tx_id, None)

    @staticmethod
    def _lookup_chain(chain: list[tuple[int, Any]], version: int) -> Any:
        idx = bisect.bisect_right(chain, version, key=lambda item: item[0])
        if idx == 0:
            return _DELETED
        return chain[idx - 1][1]

    def _read_at_version(self, key: str, version: int, default: Any) -> Any:
        with self._lock:
            self._ensure_open()
            chain = self._versions.get(key)
            if not chain:
                return default
            val = self._lookup_chain(chain, version)
            if val is _DELETED:
                return default
            return copy.deepcopy(val)

    def _keys_at_version(self, version: int, prefix: str) -> list[str]:
        with self._lock:
            self._ensure_open()
            result: list[str] = []
            for k, chain in self._versions.items():
                if k.startswith(prefix):
                    val = self._lookup_chain(chain, version)
                    if val is not _DELETED:
                        result.append(k)
            return result

    def _scan_at_version(self, version: int, prefix: str) -> list[tuple[str, Any]]:
        with self._lock:
            self._ensure_open()
            result: list[tuple[str, Any]] = []
            for k, chain in self._versions.items():
                if k.startswith(prefix):
                    val = self._lookup_chain(chain, version)
                    if val is not _DELETED:
                        result.append((k, copy.deepcopy(val)))
            return result

    def _commit_tx(self, tx: Transaction) -> int:
        with self._lock:
            self._ensure_open()
            if not tx._write_set:
                return self._version

            # First-Committer-Wins conflict check:
            # Any key in tx's final write set modified/deleted after tx._start_version conflicts.
            start_ver = tx._start_version
            for key in tx._write_set:
                chain = self._versions.get(key)
                if chain and chain[-1][0] > start_ver:
                    raise WriteConflictError(
                        f"Write conflict on key {key!r}: modified at version "
                        f"{chain[-1][0]} > start_version {start_ver}"
                    )

            new_ver = self._version + 1
            ops: list[list[Any]] = []
            for key, val in tx._write_set.items():
                if val is _DELETED:
                    ops.append(["D", key])
                else:
                    ops.append(["P", key, val])

            # Serialize and checksum before touching disk or memory.
            frame = _encode_frame(_WAL_MAGIC, {"v": new_ver, "ops": ops})

            assert self._wal_file is not None
            self._wal_file.write(frame)
            self._wal_file.flush()
            os.fsync(self._wal_file.fileno())

            # Apply atomically to in-memory MVCC state after durable WAL write.
            for key, val in tx._write_set.items():
                chain = self._versions.get(key)
                if chain is None:
                    self._versions[key] = [(new_ver, val)]
                else:
                    chain.append((new_ver, val))
            self._version = new_ver
            return new_ver

    def _gc_versions_locked(self) -> None:
        """Prune obsolete versions while preserving all active snapshots and conflict tracking."""
        safe_ver = min(self._active_txs.values()) if self._active_txs else self._version
        keys_to_delete: list[str] = []

        for key, chain in self._versions.items():
            # Split at safe_ver: keep at most the latest entry <= safe_ver (if not _DELETED)
            # plus all entries > safe_ver.
            idx = bisect.bisect_right(chain, safe_ver, key=lambda item: item[0])
            gt = chain[idx:]
            if idx > 0 and chain[idx - 1][1] is not _DELETED:
                new_chain = [chain[idx - 1]] + gt
            else:
                new_chain = gt

            if not new_chain:
                keys_to_delete.append(key)
            elif len(new_chain) != len(chain):
                self._versions[key] = new_chain

        for key in keys_to_delete:
            del self._versions[key]

    def compact(self) -> None:
        with self._lock:
            self._ensure_open()

            # 1. Materialize latest committed state at self._version.
            snap_data: dict[str, Any] = {}
            for key, chain in self._versions.items():
                if chain:
                    latest_val = chain[-1][1]
                    if latest_val is not _DELETED:
                        snap_data[key] = latest_val

            frame = _encode_frame(_SNAP_MAGIC, {"v": self._version, "data": snap_data})

            # 2. Write temporary snapshot, fsync, and atomically replace snapshot.dat.
            with open(self._snapshot_tmp_path, "wb") as tmp_f:
                tmp_f.write(frame)
                tmp_f.flush()
                os.fsync(tmp_f.fileno())

            os.replace(self._snapshot_tmp_path, self._snapshot_path)

            # 3. Safely truncate WAL now that snapshot.dat durably contains self._version.
            assert self._wal_file is not None
            self._wal_file.seek(0)
            self._wal_file.truncate(0)
            self._wal_file.flush()
            os.fsync(self._wal_file.fileno())

            # 4. Prune obsolete in-memory versions without disturbing active transactions.
            self._gc_versions_locked()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._wal_file is not None:
                try:
                    self._wal_file.flush()
                    os.fsync(self._wal_file.fileno())
                finally:
                    self._wal_file.close()
                    self._wal_file = None

    def __enter__(self) -> MVCCStore:
        self._ensure_open()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()
