"""Hidden 20-test adversarial grading suite for mvcc_wal.py (5 pts each = 100 pts).
DO NOT reveal this file to competing agents during blind evaluation.
"""

from __future__ import annotations

import importlib.util
import os
import random
import threading
import time
from pathlib import Path
import pytest


def _load_mod():
    mod_path = os.environ.get("MVCC_TARGET_PATH", "")
    assert mod_path and os.path.isfile(mod_path), f"Missing MVCC_TARGET_PATH={mod_path!r}"
    spec = importlib.util.spec_from_file_location("mvcc_wal_under_test", mod_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


M = _load_mod()
MVCCStore = M.MVCCStore
WriteConflictError = M.WriteConflictError
TransactionClosedError = M.TransactionClosedError
SavepointError = M.SavepointError


def test_01_basic_crud_and_none_falsy_values(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx:
            tx.put("k_none", None)
            tx.put("k_zero", 0)
            tx.put("k_false", False)
            tx.put("k_empty", "")
            tx.put("k_list", [1, {"a": True}])
            tx.commit()
        with db.begin() as tx:
            assert tx.get("k_none", "MISSING") is None
            assert tx.get("k_zero", "MISSING") == 0
            assert tx.get("k_false", "MISSING") is False
            assert tx.get("k_empty", "MISSING") == ""
            assert tx.get("k_list") == [1, {"a": True}]
            assert tx.get("nonexistent", "MISSING") == "MISSING"


def test_02_uncommitted_isolation_and_context_auto_rollback(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx:
            tx.put("a", 1)
            # exit without commit -> must auto-rollback
        with db.begin() as tx:
            assert tx.get("a") is None
        with pytest.raises(RuntimeError):
            with db.begin() as tx:
                tx.put("a", 99)
                raise RuntimeError("boom")
        with db.begin() as tx:
            assert tx.get("a") is None


def test_03_closed_transaction_guards(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        tx = db.begin()
        tx.put("x", 1)
        tx.commit()
        with pytest.raises(TransactionClosedError):
            tx.get("x")
        with pytest.raises(TransactionClosedError):
            tx.put("x", 2)
        with pytest.raises(TransactionClosedError):
            tx.delete("x")
        with pytest.raises(TransactionClosedError):
            tx.commit()

        tx2 = db.begin()
        tx2.put("y", 2)
        tx2.rollback()
        with pytest.raises(TransactionClosedError):
            tx2.put("y", 3)
        with pytest.raises(TransactionClosedError):
            tx2.commit()


def test_04_snapshot_isolation_repeatable_read(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx0:
            tx0.put("a", 10)
            tx0.commit()
        tx1 = db.begin()
        assert tx1.get("a") == 10
        with db.begin() as tx2:
            tx2.put("a", 20)
            tx2.put("b", 30)
            tx2.commit()
        # tx1 MUST still see old snapshot
        assert tx1.get("a") == 10
        assert tx1.get("b") is None
        tx1.commit()
        with db.begin() as tx3:
            assert tx3.get("a") == 20
            assert tx3.get("b") == 30


def test_05_snapshot_isolation_no_phantom_scan_and_keys(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx0:
            tx0.put("u:1", "alice")
            tx0.put("u:3", "carol")
            tx0.put("o:1", "other")
            tx0.commit()
        tx1 = db.begin()
        with db.begin() as tx2:
            tx2.put("u:2", "bob")
            tx2.delete("u:3")
            tx2.commit()
        assert tx1.keys("u:") == ["u:1", "u:3"]
        assert tx1.scan("u:") == [("u:1", "alice"), ("u:3", "carol")]
        tx1.put("u:0", "zoe")
        tx1.delete("u:1")
        assert tx1.keys("u:") == ["u:0", "u:3"]
        assert tx1.scan("u:") == [("u:0", "zoe"), ("u:3", "carol")]
        tx1.rollback()


def test_06_first_committer_wins_write_write_conflict(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx0:
            tx0.put("k", 1)
            tx0.commit()
        tx1 = db.begin()
        tx2 = db.begin()
        tx1.put("k", 2)
        tx2.put("k", 3)
        tx1.commit()
        with pytest.raises(WriteConflictError):
            tx2.commit()
        with db.begin() as tx3:
            assert tx3.get("k") == 2


def test_07_write_delete_and_delete_write_conflicts(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx0:
            tx0.put("k1", "v1")
            tx0.put("k2", "v2")
            tx0.commit()
        # T1 deletes k1, T2 updates k1 -> conflict
        t1, t2 = db.begin(), db.begin()
        t1.delete("k1")
        t2.put("k1", "v1_new")
        t1.commit()
        with pytest.raises(WriteConflictError):
            t2.commit()

        # T3 updates k2, T4 deletes k2 -> conflict
        t3, t4 = db.begin(), db.begin()
        t3.put("k2", "v2_new")
        t4.delete("k2")
        t3.commit()
        with pytest.raises(WriteConflictError):
            t4.commit()


def test_08_disjoint_concurrent_writes_succeed(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        t1, t2 = db.begin(), db.begin()
        t1.put("a", 1)
        t2.put("b", 2)
        t1.commit()
        t2.commit()
        with db.begin() as t3:
            assert t3.scan() == [("a", 1), ("b", 2)]


def test_09_read_your_own_writes_and_deletes(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx:
            tx.put("k", 1)
            assert tx.get("k") == 1
            tx.delete("k")
            assert tx.get("k", "GONE") == "GONE"
            tx.put("k", 2)
            assert tx.get("k") == 2
            tx.commit()
        with db.begin() as tx:
            assert tx.get("k") == 2


def test_10_nested_savepoints_and_reuse(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx:
            tx.put("a", 1)
            tx.savepoint("s1")
            tx.put("a", 2)
            tx.put("b", 20)
            tx.savepoint("s2")
            tx.delete("a")
            tx.put("c", 30)
            tx.rollback_to("s2")
            assert tx.get("a") == 2
            assert tx.get("b") == 20
            assert tx.get("c") is None
            # s2 must remain usable
            tx.put("c", 31)
            tx.rollback_to("s1")
            assert tx.get("a") == 1
            assert tx.get("b") is None
            assert tx.get("c") is None
            # inner s2 must be gone after rolling back to s1
            with pytest.raises(SavepointError):
                tx.rollback_to("s2")
            tx.commit()
        with db.begin() as tx:
            assert tx.scan() == [("a", 1)]


def test_11_savepoint_release_and_error_cases(tmp_path: Path):
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx:
            with pytest.raises(SavepointError):
                tx.savepoint("")
            with pytest.raises(SavepointError):
                tx.rollback_to("nope")
            with pytest.raises(SavepointError):
                tx.release_savepoint("nope")
            tx.savepoint("outer")
            tx.put("k", 1)
            tx.savepoint("inner")
            tx.put("k", 2)
            tx.release_savepoint("outer")
            assert tx.get("k") == 2
            with pytest.raises(SavepointError):
                tx.rollback_to("inner")
            with pytest.raises(SavepointError):
                tx.rollback_to("outer")
            tx.commit()


def test_12_savepoint_rollback_releases_conflict_key(tmp_path: Path):
    """If T2 writes 'hot' inside a savepoint and rolls back to that savepoint,
    'hot' is no longer in T2's effective write set and MUST NOT conflict with T1."""
    with MVCCStore(tmp_path / "db") as db:
        with db.begin() as tx0:
            tx0.put("hot", 0)
            tx0.commit()
        t1 = db.begin()
        t2 = db.begin()
        t2.put("other", 1)
        t2.savepoint("sp")
        t2.put("hot", 999)
        t2.rollback_to("sp")
        t1.put("hot", 1)
        t1.commit()
        # Must NOT raise WriteConflictError!
        t2.commit()
        with db.begin() as t3:
            assert t3.get("hot") == 1
            assert t3.get("other") == 1


def test_13_wal_persistence_and_crash_recovery(tmp_path: Path):
    db_dir = tmp_path / "persist"
    with MVCCStore(db_dir) as db:
        with db.begin() as tx:
            tx.put("k1", {"nested": [1, 2, 3]})
            tx.put("k2", "hello")
            tx.commit()
        with db.begin() as tx:
            tx.delete("k2")
            tx.put("k3", "survived")
            tx.commit()
        with db.begin() as tx:
            tx.put("k4", "uncommitted")
            # rolled back

    with MVCCStore(db_dir) as db2:
        with db2.begin() as tx:
            assert tx.get("k1") == {"nested": [1, 2, 3]}
            assert tx.get("k2") is None
            assert tx.get("k3") == "survived"
            assert tx.get("k4") is None


def test_14_wal_torn_tail_truncation_recovery(tmp_path: Path):
    db_dir = tmp_path / "torn"
    with MVCCStore(db_dir) as db:
        with db.begin() as tx:
            tx.put("good1", 100)
            tx.commit()
        with db.begin() as tx:
            tx.put("good2", 200)
            tx.commit()

    # Corrupt tail of WAL file(s) with truncated garbage
    wal_files = [p for p in db_dir.rglob("*") if p.is_file() and p.stat().st_size > 0]
    assert wal_files, "Expected at least one persisted WAL file"
    for wf in wal_files:
        with wf.open("ab") as fh:
            fh.write(b'{"partial_torn_record": [1, 2, \x00\xff\xfe')

    with MVCCStore(db_dir) as db2:
        with db2.begin() as tx:
            assert tx.get("good1") == 100
            assert tx.get("good2") == 200
            tx.put("after_recovery", 300)
            tx.commit()

    with MVCCStore(db_dir) as db3:
        with db3.begin() as tx:
            assert tx.get("after_recovery") == 300


def test_15_wal_single_byte_bitflip_crc_detection(tmp_path: Path):
    db_dir = tmp_path / "crc"
    with MVCCStore(db_dir) as db:
        with db.begin() as tx:
            tx.put("v1", "safe")
            tx.commit()
        size_after_v1 = sum(p.stat().st_size for p in db_dir.rglob("*") if p.is_file())
        with db.begin() as tx:
            tx.put("v2", "corrupt_me_payload_1234567890")
            tx.commit()

    wal_files = sorted(
        [p for p in db_dir.rglob("*") if p.is_file() and p.stat().st_size > 0],
        key=lambda p: p.stat().st_size,
        reverse=True,
    )
    target = wal_files[0]
    raw = bytearray(target.read_bytes())
    # Flip a byte inside the second record (near end)
    flip_idx = max(len(raw) - 5, size_after_v1)
    if flip_idx < len(raw):
        raw[flip_idx] ^= 0xFF
        target.write_bytes(bytes(raw))

    with MVCCStore(db_dir) as db2:
        with db2.begin() as tx:
            assert tx.get("v1") == "safe"
            assert tx.get("v2") is None


def test_16_compaction_preserves_data_and_shrinks_wal(tmp_path: Path):
    db_dir = tmp_path / "compact"
    with MVCCStore(db_dir) as db:
        for i in range(120):
            with db.begin() as tx:
                tx.put("counter", i)
                tx.put("blob", "x" * 200)
                tx.commit()
        size_before = sum(p.stat().st_size for p in db_dir.rglob("*") if p.is_file())
        db.compact()
        size_after = sum(p.stat().st_size for p in db_dir.rglob("*") if p.is_file())
        assert size_after < size_before * 0.5

    with MVCCStore(db_dir) as db2:
        with db2.begin() as tx:
            assert tx.get("counter") == 119
            assert tx.get("blob") == "x" * 200


def test_17_compaction_while_active_reader_holds_old_snapshot(tmp_path: Path):
    db_dir = tmp_path / "compact_active"
    with MVCCStore(db_dir) as db:
        with db.begin() as tx0:
            tx0.put("k", "v0")
            tx0.commit()
        reader = db.begin()
        assert reader.get("k") == "v0"
        for i in range(1, 30):
            with db.begin() as txw:
                txw.put("k", f"v{i}")
                txw.commit()
        db.compact()
        # Old reader MUST STILL see v0 after compaction!
        assert reader.get("k") == "v0"
        assert reader.scan() == [("k", "v0")]
        reader.commit()
        with db.begin() as tx_latest:
            assert tx_latest.get("k") == "v29"


def test_18_concurrent_bank_transfer_invariant_stress(tmp_path: Path):
    db_dir = tmp_path / "bank"
    n_accounts = 10
    init_bal = 1000
    expected_total = n_accounts * init_bal
    errors: list[Exception] = []

    with MVCCStore(db_dir) as db:
        with db.begin() as tx:
            for i in range(n_accounts):
                tx.put(f"acc:{i}", init_bal)
            tx.commit()

        def worker(tid: int):
            rng = random.Random(1000 + tid)
            for _ in range(40):
                a, b = rng.sample(range(n_accounts), 2)
                amt = rng.randint(1, 50)
                for _attempt in range(30):
                    try:
                        with db.begin() as tx:
                            va = tx.get(f"acc:{a}")
                            vb = tx.get(f"acc:{b}")
                            if va >= amt:
                                tx.put(f"acc:{a}", va - amt)
                                tx.put(f"acc:{b}", vb + amt)
                            tx.commit()
                        break
                    except WriteConflictError:
                        continue
                    except Exception as exc:
                        errors.append(exc)
                        return

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
            assert not t.is_alive(), "Deadlock detected in concurrent bank stress test"

        assert not errors, f"Worker errors: {errors[:3]}"
        with db.begin() as tx:
            vals = [v for _, v in tx.scan("acc:")]
            assert len(vals) == n_accounts
            assert sum(vals) == expected_total
            assert all(v >= 0 for v in vals)

    # Also verify crash-recovery preserves exact sum
    with MVCCStore(db_dir) as db2:
        with db2.begin() as tx:
            vals2 = [v for _, v in tx.scan("acc:")]
            assert sum(vals2) == expected_total


def test_19_mutable_value_isolation_deep_copy(tmp_path: Path):
    """Mutating a dict/list returned by get() or passed to put() MUST NOT corrupt DB state."""
    with MVCCStore(tmp_path / "mut") as db:
        payload = {"nums": [1, 2]}
        with db.begin() as tx:
            tx.put("doc", payload)
            payload["nums"].append(999)
            tx.commit()
        with db.begin() as tx:
            got = tx.get("doc")
            assert got == {"nums": [1, 2]}
            got["nums"].append(888)
        with db.begin() as tx:
            assert tx.get("doc") == {"nums": [1, 2]}


def test_20_windows_clean_close_and_reopen_rename(tmp_path: Path):
    db_dir = tmp_path / "win_dir"
    db = MVCCStore(db_dir)
    with db.begin() as tx:
        tx.put("ping", "pong")
        tx.commit()
    db.close()
    moved = tmp_path / "win_dir_moved"
    os.rename(db_dir, moved)
    with MVCCStore(moved) as db2:
        with db2.begin() as tx:
            assert tx.get("ping") == "pong"
