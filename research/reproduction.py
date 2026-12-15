"""Verify and export sealed local research results without contacting a network."""

from __future__ import annotations

import json
import os
import re
import tarfile
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ingest.fire.evidence import replay_evidence

from .archive import raw
from .protocol import FIRE, STUDIES, digest, parse, sha
from .warehouse import db_open, engine, latest, read_packet


def _snapshot(root: Path, study: str) -> Path:
    if study not in STUDIES:
        raise ValueError("Unknown study")
    base = (root / "warehouse" / study).resolve()
    target = latest(root, study).resolve()
    if target.parent != base or not (target / "research.duckdb").is_file():
        raise ValueError("Invalid snapshot pointer")
    return target


def _inside(root: Path, rel: str) -> Path:
    path = root / rel
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"Invalid archive file: {rel}")
    return path


def _rows(root: Path, study: str, identifier: str | None = None) -> Iterator[dict[str, Any]]:
    snap = _snapshot(root, study)
    with db_open(snap / "research.duckdb", True) as db:
        query = """select o.id,o.study,o.url,o.sha256,o.bundle,o.seal,o.policy,o.revision
             , coalesce((select list(e.digest order by e.digest) from evidence_records e where e.id=o.id), []) as evidence_index
            from observations o where o.study=?"""
        values: list[str] = [study]
        if identifier is not None:
            query += " and (o.id=? or o.sha256=? or exists (select 1 from evidence_records e where e.id=o.id and e.digest=?))"
            values.extend([identifier] * 3)
            query += " limit 2"
        cursor = db.execute(query, values)
        while batch := cursor.fetchmany(128):
            for row in batch:
                yield dict(zip(("id", "study", "url", "sha", "path", "seal", "policy", "revision", "evidence_index"), row, strict=True))


def _verified(root: Path, row: dict[str, Any], check_raw: bool = True) -> tuple[dict[str, Any], bool]:
    if not re.fullmatch(r"[0-9a-f]{64}", row["sha"]):
        raise ValueError("Invalid source hash")
    _inside(root, row["path"])
    packet = read_packet(root, row)
    parse(row["url"])
    if packet.get("policy") != row["policy"] or packet.get("revision") != row["revision"]:
        raise ValueError("Snapshot and bundle provenance differ")
    if row["id"] != digest([row["study"], row["url"], row["sha"]]):
        raise ValueError("Result identity mismatch")
    if sorted(e.get("digest") for e in packet["evidence"]) != row["evidence_index"]:
        raise ValueError("Snapshot evidence index does not match the sealed bundle")
    for evidence in packet["evidence"]:
        src = evidence.get("source", {})
        if src.get("url") != row["url"] or src.get("sha256") != row["sha"]:
            raise ValueError("Evidence source mismatch")
        replayed = replay_evidence(evidence)
        if not replayed.digest_valid or not replayed.matches:
            raise ValueError(f"Evidence replay failed: {replayed.detail}")
    path = raw(root, row["sha"])
    exists = path.is_file()
    if exists and check_raw:
        _inside(root, str(path.relative_to(root)))
        if sha(path) != row["sha"]:
            raise ValueError("Source hash mismatch")
    return packet, exists


def integrity(root: Path, study: str) -> dict[str, Any]:
    """Check each snapshot bundle, its evidence and every locally present input."""
    observations = evidence_count = inputs = missing_inputs = 0
    for row in _rows(root, study):
        packet, exists = _verified(root, row)
        observations += 1
        evidence_count += len(packet["evidence"])
        inputs += int(exists)
        missing_inputs += int(not exists)
    if not observations:
        raise ValueError("Snapshot has no observations")
    snapshot_path = _snapshot(root, study)
    summary_file = snapshot_path / "summary.json"
    summary = json.loads(summary_file.read_text()) if summary_file.is_file() else {}
    return {
        "study": study,
        "snapshot": str(snapshot_path),
        "unprocessed": summary.get("unprocessed"),
        "listing_failures": summary.get("listing_failures"),
        "observations": observations,
        "evidence": evidence_count,
        "verified_inputs": inputs,
        "missing_inputs": missing_inputs,
    }


def replay(root: Path, study: str, identifier: str, source: bool = False) -> dict[str, Any]:
    """Replay one exact result or evidence digest, optionally recomputing from raw bytes."""
    matches = list(_rows(root, study, identifier))
    if len(matches) != 1:
        raise ValueError(f"Expected one matching observation, found {len(matches)}")
    row = matches[0]
    packet, present = _verified(root, row)
    if source:
        if not present:
            raise FileNotFoundError("Original source file is unavailable")
        if engine(study) != row["policy"]:
            raise ValueError("Current research code differs from the recorded policy; check out the matching code first")
        _, product, _, _, _ = parse(row["url"])
        path = raw(root, row["sha"])
        if product in FIRE:
            from .fire import analyze

            result = analyze(path, row["url"], row["sha"], row["revision"])
        else:
            from .environment import analyze as analyze_environment

            result = analyze_environment(path, row["url"], row["sha"], row["revision"], independent=True)
        result.update(id=row["id"], study=study, url=row["url"], sha256=row["sha"], policy=row["policy"], revision=row["revision"])
        if digest(result) != row["seal"]:
            raise ValueError("Recomputed result differs from the sealed result")
    return {
        "id": row["id"],
        "url": row["url"],
        "sha256": row["sha"],
        "policy": row["policy"],
        "revision": row["revision"],
        "evidence_replayed": len(packet["evidence"]),
        "source_recomputed": source,
        "source_available": present,
    }


def export(root: Path, study: str, output: Path | None = None, *, include_raw: bool = False) -> dict[str, Any]:
    """Stream a checked, self-describing tar.gz including results and optional raw data."""
    checked = integrity(root, study)
    if include_raw and checked["missing_inputs"]:
        raise FileNotFoundError("Some original inputs have been evicted or are missing")
    snap = _snapshot(root, study)
    if output is None:
        output = root / "exports" / (study + "-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + ".tar.gz")
    output = output.expanduser().absolute()
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(output)
    fd, partial = tempfile.mkstemp(prefix=".research-export-", dir=output.parent)
    os.close(fd)
    manifest_fd, manifest_name = tempfile.mkstemp(prefix="research-manifest-")
    count = 0
    try:
        with os.fdopen(manifest_fd, "w", encoding="utf-8") as manifest, tarfile.open(partial, "w:gz") as tar:

            def add(path: Path, name: str, kind: str, extra: dict[str, Any] | None = None) -> None:
                nonlocal count
                if path.is_symlink() or not path.is_file():
                    raise ValueError(f"Invalid export file: {path}")
                item = {"path": name, "kind": kind, "sha256": sha(path), "bytes": path.stat().st_size}
                if extra:
                    item.update(extra)
                manifest.write(json.dumps(item, sort_keys=True) + "\n")
                tar.add(path, arcname=name, recursive=False)
                count += 1

            add(snap / "research.duckdb", "snapshot/research.duckdb", "snapshot")
            for name in ("summary.json",):
                if (snap / name).exists():
                    add(snap / name, "snapshot/" + name, "snapshot")
            if (root / "protocol.json").exists():
                add(root / "protocol.json", "protocol.json", "protocol")
            for row in _rows(root, study):
                # Verify again at point of inclusion in case files changed after integrity().
                _verified(root, row, check_raw=False)
                add(
                    _inside(root, row["path"]),
                    row["path"],
                    "result",
                    {
                        "id": row["id"],
                        "source_url": row["url"],
                        "source_sha256": row["sha"],
                        "policy": row["policy"],
                        "revision": row["revision"],
                        "seal": row["seal"],
                    },
                )
            if include_raw:
                with db_open(snap / "research.duckdb", True) as db:
                    cursor = db.execute("select distinct sha256 from observations where study=?", [study])
                    while batch := cursor.fetchmany(128):
                        for (source_hash,) in batch:
                            path = raw(root, source_hash)
                            _inside(root, str(path.relative_to(root)))
                            if sha(path) != source_hash:
                                raise ValueError("Source hash mismatch during export")
                            add(path, str(path.relative_to(root)), "source")
            report = snap / "report"
            if report.exists():
                for path in sorted(report.rglob("*")):
                    if path.is_symlink():
                        raise ValueError("Report contains a symlink")
                    if path.is_file():
                        add(path, "report/" + str(path.relative_to(report)), "report")
            manifest.flush()
            tar.add(manifest_name, arcname="manifest.jsonl", recursive=False)
        os.link(partial, output)
    finally:
        os.unlink(partial)
        os.unlink(manifest_name)
    return {**checked, "output": str(output), "files": count, "includes_raw": include_raw, "sha256": sha(output)}
