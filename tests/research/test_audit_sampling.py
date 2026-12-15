from datetime import UTC, datetime

import pytest

from research import archive
from research import audit_sampling as sampling


def _object(hour: int, minute: int = 0, revision: int = 1) -> tuple[str, str, int]:
    stamp = f"2025127{hour:02}{minute:02}000"
    ending = f"2025127{hour:02}{minute:02}300"
    created = f"2025127{hour:02}{minute:02}4{revision}0"
    return (
        f"https://noaa-goes18.s3.amazonaws.com/ABI-L2-FDCC/2025/127/{hour:02}/OR_ABI-L2-FDCC-M6_G18_s{stamp}_e{ending}_c{created}.nc",
        f"tag{revision}",
        3,
    )


def test_select_is_deterministic_balanced_and_deduplicates_revisions():
    rows = [_object(hour, minute) for hour in (0, 6, 12, 18) for minute in (0, 1, 2)]
    rows.append(_object(0, 0, 2))
    selected = sampling._choose(rows, "seed", 8)
    assert selected == sampling._choose(list(reversed(rows)), "seed", 8)
    assert [sampling.parse(r[0])[2].hour // 6 for r in selected] == [0, 1, 2, 3] * 2
    assert len({sampling.identity(r[0]) for r in selected}) == 8
    assert all(r != _object(0, 0, 1) for r in selected)
    assert len(sampling._revisions(rows, [_object(0, 0, 2)])) == 2


def test_confirmation_excludes_previously_seen_identities(tmp_path, monkeypatch):
    db = sampling._ledger(tmp_path)
    rows = [_object(hour, minute) for hour in (0, 6, 12, 18) for minute in (0, 1)]
    excluded = {sampling.identity(_object(hour)[0]) for hour in (0, 6, 12, 18)}
    monkeypatch.setattr(sampling, "CUTS", {"G18": sampling.CUTS["G18"]})
    monkeypatch.setattr(sampling, "FIRE", {"ABI-L2-FDCC": 5})
    monkeypatch.setattr(sampling, "_list", lambda *_: rows)
    monkeypatch.setattr(sampling, "_existing_ids", lambda *_: excluded)
    sampling._releases(db, tmp_path, {"seed": "s", "end": "2025-05-22"})
    records = db.execute("SELECT url,phase FROM samples").fetchall()
    confirm = [record for record in records if record["phase"] == "confirmation"]
    assert len(confirm) == 1
    assert sampling.identity(confirm[0]["url"]) not in excluded
    assert sum(record["phase"] == "screen" for record in records) == 3
    db.close()


def test_listing_failure_is_recorded_and_retried(tmp_path, monkeypatch):
    db = sampling._ledger(tmp_path)
    day = datetime(2025, 5, 7, tzinfo=UTC)
    monkeypatch.setattr(archive, "day_list", lambda *_: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(RuntimeError, match="listing failed"):
        sampling._list(db, "G18", "ABI-L2-FDCC", day)
    assert db.execute("SELECT error FROM listings").fetchone()[0] == "offline"
    monkeypatch.setattr(archive, "day_list", lambda *_: iter([_object(0)]))
    assert sampling._list(db, "G18", "ABI-L2-FDCC", day) == [_object(0)]
    assert db.execute("SELECT error FROM listings").fetchone()[0] is None
    db.close()


def test_acquire_reuses_saved_hash_and_rejects_changed_plan(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    folder = root / "audit"
    row = _object(0)
    h = __import__("hashlib").sha256(b"abc").hexdigest()
    archive.write_once(archive.raw(root, h), b"abc")
    jobs = archive.connect(root)
    jobs.execute("INSERT INTO objects(study,url,etag,size,sha,state) VALUES (?,?,?,?,?,'done')", ("may-2025", *row, h))
    jobs.commit()
    jobs.close()

    def schedule(db, root, plan):
        sampling._insert(db, "releases", [row], "screen", "test")

    monkeypatch.setattr(sampling, "_prefetch", lambda *_: None)
    monkeypatch.setattr(sampling, "_releases", schedule)
    monkeypatch.setattr(archive, "download", lambda *_: pytest.fail("Unexpected download"))
    plan = {"seed": "seed", "end": "2025-05-08"}
    result = list(sampling.acquire(root, folder, plan, "releases", []))
    assert result[0]["sha"] == h
    assert result[0]["path"].read_bytes() == b"abc"
    assert result == list(sampling.acquire(root, folder, plan, "releases", []))
    with pytest.raises(ValueError, match="manifest changed"):
        list(sampling.acquire(root, folder, {"seed": "other", "end": plan["end"]}, "releases", []))


def test_budget_cannot_be_bypassed(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    folder = root / "audit"
    row = _object(0)
    monkeypatch.setattr(sampling, "_prefetch", lambda *_: None)
    monkeypatch.setattr(sampling, "_environment", lambda db, root, plan: sampling._insert(db, "environment", [row], "matched", "test"))
    monkeypatch.setattr(sampling.storage, "safe", lambda *_: False)
    with pytest.raises(RuntimeError, match="disk reserve"):
        list(sampling.acquire(root, folder, {"seed": "s", "end": "2025-05-08"}, "environment", []))


def test_archived_studies_share_budget_and_exclude_seen_confirmation(tmp_path, monkeypatch):
    from contextlib import closing

    url, etag, size = _object(0)
    env = url.replace("FDCC", "LSTF")
    digest = "a" * 64
    archive.write_once(archive.raw(tmp_path, digest), b"abc")
    for suffix in ("001", "002"):
        with closing(sampling._ledger(tmp_path / f"rollout-2-archive-{suffix}")) as db, db:
            sampling._insert(db, "environment", [(env, etag, size)], "matched", "test")
            sampling._insert(db, "releases", [_object(i) for i in (0, 6, 12, 18)], "screen", "test")
            db.execute("update samples set sha=?", [digest])
    monkeypatch.setattr(sampling, "CUTS", {"G18": sampling.CUTS["G18"]})
    monkeypatch.setattr(sampling, "FIRE", {"ABI-L2-FDCC": 5})
    monkeypatch.setattr(sampling, "_list", lambda *_: [_object(i) for i in (0, 6, 12, 18)])
    with closing(sampling._ledger(tmp_path / "rollout-2")) as db:
        assert sampling._nonfire_used(tmp_path, db) == size
        sampling._releases(db, tmp_path, {"seed": "s", "end": "2025-05-22"})
        assert {row[0] for row in db.execute("select distinct phase from samples")} == {"screen"}


def test_archived_input_reused_at_budget_limit(tmp_path, monkeypatch):
    import hashlib
    from contextlib import closing

    url, etag, size = _object(0)
    row = (url.replace("FDCC", "LSTF"), etag, size)
    digest = hashlib.sha256(b"abc").hexdigest()
    archive.write_once(archive.raw(tmp_path, digest), b"abc")
    with closing(sampling._ledger(tmp_path / "rollout-2-archive-001")) as db, db:
        sampling._insert(db, "environment", [row], "matched", "test")
        db.execute("update samples set sha=?", [digest])
    monkeypatch.setattr(sampling, "NONFIRE_BUDGET", size)
    monkeypatch.setattr(sampling, "_prefetch", lambda *_: None)
    monkeypatch.setattr(sampling, "_environment", lambda db, *_: sampling._insert(db, "environment", [row], "matched", "test"))
    monkeypatch.setattr(archive, "download", lambda *_: pytest.fail("Unexpected download"))
    result = list(sampling.acquire(tmp_path, tmp_path / "rollout-2", {"end": "2025-05-08"}, "environment", []))
    assert result[0]["sha"] == digest
