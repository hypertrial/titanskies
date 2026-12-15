"""Verify and export sealed local research results without contacting a network."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ingest.fire.evidence import replay_evidence

from .archive import RESERVE, raw
from .protocol import FIRE, ROOT, STUDIES, digest, parse, sha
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


def _validate_snapshot(snap: Path, study: str) -> dict[str, str]:
    validation_json = snap / "validation.json"
    validation_hash = snap / "validation.sha256"
    if validation_json.exists() != validation_hash.exists():
        raise ValueError("Snapshot validation file pair is incomplete")
    sealed_files: dict[str, str] = {}
    if validation_json.exists():
        record = json.loads(validation_json.read_text())
        if not isinstance(record, dict) or digest(record) != validation_hash.read_text().strip():
            raise ValueError("Snapshot validation digest mismatch")
        database_hash, summary_hash = record.get("database_sha256"), record.get("summary_sha256")
        if not isinstance(database_hash, str) or not isinstance(summary_hash, str):
            raise ValueError("Saved validation lacks snapshot hashes")
        sealed_files = {"research.duckdb": database_hash, "summary.json": summary_hash}
        if (
            record.get("snapshot_id") != snap.name
            or record.get("study") != study
            or any(not (snap / name).is_file() or sha(snap / name) != h for name, h in sealed_files.items())
        ):
            raise ValueError("Saved validation does not match the snapshot")
    return sealed_files


def integrity(root: Path, study: str) -> dict[str, Any]:
    """Check each snapshot bundle, its evidence and every locally present input."""
    _validate_snapshot(_snapshot(root, study), study)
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


def _sources(snap: Path) -> Iterator[dict[str, Any]]:
    """Stream every inventoried version, including failed and unprocessed objects."""
    with db_open(snap / "research.duckdb", True) as db:
        cursor = db.execute("select url,etag,size,sha256,state,error from source_objects order by object_index")
        while batch := cursor.fetchmany(128):
            for values in batch:
                item = dict(zip(("url", "etag", "size", "sha256", "state", "error"), values, strict=True))
                parse(item["url"])
                if item["sha256"] is not None and not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
                    raise ValueError("Invalid inventoried source hash")
                yield item


def _export_files(root: Path, study: str, snap: Path, include_raw: bool) -> Iterator[tuple[Path, str, str, dict[str, Any]]]:
    for name in ("research.duckdb", "summary.json", "validation.json", "validation.sha256"):
        path = snap / name
        if path.exists():
            yield _inside(snap, name), "snapshot/" + name, "snapshot", {}
    if (root / "protocol.json").exists():
        yield _inside(root, "protocol.json"), "protocol.json", "protocol", {}
    for row in _rows(root, study):
        _verified(root, row, check_raw=False)
        yield (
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
        # Inventory contains unprocessed and quarantined files not represented by observations.
        with db_open(snap / "research.duckdb", True) as db:
            cursor = db.execute("select distinct sha256 from source_objects where sha256 is not null")
            while batch := cursor.fetchmany(128):
                for (source_hash,) in batch:
                    if not re.fullmatch(r"[0-9a-f]{64}", source_hash):
                        raise ValueError("Invalid inventoried source hash")
                    path = raw(root, source_hash)
                    if not path.exists():
                        raise FileNotFoundError(f"Inventoried source is missing: {source_hash}")
                    yield _inside(root, str(path.relative_to(root))), str(path.relative_to(root)), "source", {}
    report = snap / "report"
    if report.exists():
        for path in sorted(report.rglob("*")):
            if path.is_symlink():
                raise ValueError("Report contains a symlink")
            if path.is_file():
                yield _inside(report, str(path.relative_to(report))), "report/" + str(path.relative_to(report)), "report", {}
    # Capture current code bytes and its policy hash. The manifest discloses any policy mismatch.
    for directory in ("research", "ingest"):
        for path in sorted((ROOT / directory).rglob("*.py")):
            if "__pycache__" not in path.parts:
                rel = str(path.relative_to(ROOT))
                yield _inside(ROOT, rel), "code/" + rel, "code", {}
    for rel in ("scripts/research.py", "shared/fire-contract-v1.json", "pyproject.toml", "uv.lock"):
        yield _inside(ROOT, rel), "code/" + rel, "code", {}


def _require_space(path: Path, required: int) -> None:
    if shutil.disk_usage(path).free < RESERVE + required:
        raise RuntimeError("Insufficient export space above the 40 GiB reserve")


def export(root: Path, study: str, output: Path | None = None, *, include_raw: bool = False) -> dict[str, Any]:
    """Stream a checked, self-describing tar.gz including results and optional raw data."""
    checked = integrity(root, study)
    snap = _snapshot(root, study)
    if output is None:
        output = root / "exports" / (study + "-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + ".tar.gz")
    output = output.expanduser().absolute()
    resolved = output.resolve()
    for protected in (root / "warehouse", root / "records", root / "raw", ROOT / "research", ROOT / "ingest"):
        if resolved.is_relative_to(protected.resolve()):
            raise ValueError("Export output must be outside all input directories")
    if resolved in ((root / "protocol.json").resolve(), (ROOT / "uv.lock").resolve()):
        raise ValueError("Export output cannot overwrite an input")
    if output.exists():
        raise FileExistsError(output)
    ancestor = output.parent
    while not ancestor.exists():
        ancestor = ancestor.parent
    # Incompressible input plus generous per-file and inventory overhead. The
    # manifest and inventory temporary files also live on this same volume.
    sealed_files = _validate_snapshot(snap, study)
    estimate = 64 * 1024**2
    for path, _, _, _ in _export_files(root, study, snap, include_raw):
        size = path.stat().st_size
        estimate += size + size // 100 + 32768
    source_count = 0
    unknown_sources = 0
    for item in _sources(snap):
        source_count += 1
        unknown_sources += int(item["sha256"] is None)
        estimate += 16384
    _require_space(ancestor, estimate)
    output.parent.mkdir(parents=True, exist_ok=True)
    code_policy = engine(study)
    revision = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    fd, partial = tempfile.mkstemp(prefix=".research-export-", dir=output.parent)
    os.close(fd)
    manifest_fd, manifest_name = tempfile.mkstemp(prefix=".research-manifest-", dir=output.parent)
    inventory_fd, inventory_name = tempfile.mkstemp(prefix=".research-inventory-", dir=output.parent)
    count = 0
    try:
        with os.fdopen(inventory_fd, "w", encoding="utf-8") as inventory:
            for i, item in enumerate(_sources(snap)):
                if i % 128 == 0:
                    _require_space(output.parent, max(0, estimate - os.path.getsize(partial)))
                inventory.write(json.dumps(item, sort_keys=True) + "\n")
        with os.fdopen(manifest_fd, "w", encoding="utf-8") as manifest, tarfile.open(partial, "w:gz") as tar:

            def add(path: Path, name: str, kind: str, extra: dict[str, Any] | None = None) -> None:
                nonlocal count
                # Bytes already written have reduced free space, so reserve only the remainder.
                _require_space(output.parent, max(0, estimate - os.path.getsize(partial)))
                if path.is_symlink() or not path.is_file():
                    raise ValueError(f"Invalid export file: {path}")
                file_hash = sha(path)
                if path.parent == snap and path.name in sealed_files and file_hash != sealed_files[path.name]:
                    raise ValueError("Validated snapshot changed during export")
                if kind == "source" and file_hash != path.stem:
                    raise ValueError("Source hash mismatch during export")
                item = {"path": name, "kind": kind, "sha256": file_hash, "bytes": path.stat().st_size}
                if extra:
                    item.update(extra)
                manifest.write(json.dumps(item, sort_keys=True) + "\n")
                tar.add(path, arcname=name, recursive=False)
                count += 1

            add(Path(inventory_name), "source-inventory.jsonl", "inventory")
            for path, name, kind, extra in _export_files(root, study, snap, include_raw):
                add(path, name, kind, extra)
            # The policy digest binds the included research and fire engine files.
            if engine(study) != code_policy:
                raise RuntimeError("Research code changed during export")
            manifest.write(json.dumps({"kind": "code-provenance", "revision": revision, "policy": code_policy}) + "\n")
            manifest.flush()
            _require_space(output.parent, max(0, estimate - os.path.getsize(partial)))
            tar.add(manifest_name, arcname="manifest.jsonl", recursive=False)
        os.link(partial, output)
    finally:
        os.unlink(partial)
        os.unlink(manifest_name)
        os.unlink(inventory_name)
    return {
        **checked,
        "output": str(output),
        "files": count,
        "includes_raw": include_raw,
        "inventoried_sources": source_count,
        "sources_without_hash": unknown_sources,
        "code_policy": code_policy,
        "code_revision": revision,
        "sha256": sha(output),
    }
