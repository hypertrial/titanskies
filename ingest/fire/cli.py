from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ingest.fire.backfill import backfill_range
from ingest.fire.download import download_object, sha256_file
from ingest.fire.evidence import evidence_to_smtlib, replay_evidence
from ingest.fire.pipeline import audit_path, build_scan_summary
from ingest.fire.policies import FireContract, load_contract
from ingest.fire.verification import prove_reducer_properties

DEFAULT_CACHE_DIR = Path(".cache/fire")


def git_revision(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    for env_name in ("TITANSKIES_GIT_REV", "GITHUB_SHA"):
        value = os.environ.get(env_name)
        if value:
            return value
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    revision = result.stdout.strip()
    return revision if result.returncode == 0 and revision else "unknown"


def _resolve_local_or_url(target: str, contract: FireContract, cache_dir: Path, expected_sha256: str | None = None) -> Path:
    if target.startswith("https://"):
        cache_dir.mkdir(parents=True, exist_ok=True)
        name = Path(target.split("?")[0]).name or "scan.nc"
        destination = cache_dir / name
        if destination.is_file() and (expected_sha256 is None or sha256_file(destination) == expected_sha256):
            return destination
        downloaded, _ = download_object(target, destination, contract, expected_sha256=expected_sha256)
        return downloaded
    return Path(target)


def _cmd_audit(args: argparse.Namespace) -> int:
    contract = load_contract()
    revision = git_revision(args.git_rev)
    path = _resolve_local_or_url(args.target, contract, Path(args.cache_dir), args.expected_sha256)
    source_url = args.target if args.target.startswith("https://") else path.resolve().as_uri()
    outcome = audit_path(path, source_url=source_url, contract=contract, git_revision=revision, expected_sha256=args.expected_sha256)
    summary = build_scan_summary(outcome, contract)
    if args.out:
        out_dir = Path(args.out)
        evidence_dir = out_dir / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "audit.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        for index, record in enumerate(outcome.evidence):
            stem = f"evidence-{index:03d}-{str(record.get('digest'))[:12]}"
            (evidence_dir / f"{stem}.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            smtlib = evidence_to_smtlib(record)
            if smtlib:
                (evidence_dir / f"{stem}.smt2").write_text(smtlib if smtlib.endswith("\n") else smtlib + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    if args.expected_sha256:
        mismatch = any(rule.rule_id.startswith("FIRE-VAL-002") and rule.status == "fail" for rule in outcome.validation.rules)
        if mismatch:
            return 1
    return 0


def _cmd_prove(args: argparse.Namespace) -> int:
    results = prove_reducer_properties(broken=args.broken, length=args.length)
    payload = [
        {
            "property": result.property_id,
            "description": result.description,
            "status": result.status,
            "solver": result.solver_name,
            "solverVersion": result.solver_version,
            "detail": result.detail,
        }
        for result in results
    ]
    print(json.dumps(payload, indent=2, sort_keys=True))
    statuses = {entry["status"] for entry in payload}
    expected_met = statuses == {"UNSAT"} if not args.broken else ({"SAT", "UNSAT"} <= statuses)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        for result in results:
            smt_path = out_path.with_suffix(f".{result.property_id}.smt2")
            smt_path.write_text(result.smtlib if result.smtlib.endswith("\n") else result.smtlib + "\n", encoding="utf-8")
    return 0 if expected_met else 1


def _cmd_replay(args: argparse.Namespace) -> int:
    payload: dict[str, Any] = json.loads(Path(args.evidence).read_text(encoding="utf-8"))
    result = replay_evidence(payload)
    print(
        json.dumps(
            {
                "digestValid": result.digest_valid,
                "expectedStatus": result.expected_status,
                "replayedStatus": result.replayed_status,
                "matches": result.matches,
                "detail": result.detail,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if result.matches and result.digest_valid else 2


def _cmd_fetch(args: argparse.Namespace) -> int:
    contract = load_contract()
    if args.regression:
        regression = contract.raw["regression"]
        url = str(regression["url"])
        expected = str(regression["sha256"])
        destination = Path(args.dest) if args.dest else Path(args.cache_dir) / Path(url).name
    else:
        if not args.url:
            print("fetch requires --regression or --url", file=sys.stderr)
            return 2
        url = args.url
        expected = args.sha256
        destination = Path(args.dest) if args.dest else Path(args.cache_dir) / Path(url.split("?")[0]).name
    downloaded, digest = download_object(url, destination, contract, expected_sha256=expected)
    print(
        json.dumps(
            {"url": url, "path": str(downloaded), "sha256": sha256_file(downloaded), "verified": digest == (expected or digest)},
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _parse_moment(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    if "T" not in value:
        return parsed.replace(hour=0, minute=0, second=0, microsecond=0)
    return parsed


def _cmd_backfill(args: argparse.Namespace) -> int:
    contract = load_contract()
    start = _parse_moment(args.start)
    end = _parse_moment(args.end)
    if end < start:
        print("backfill --end must not be before --start", file=sys.stderr)
        return 2
    cache_dir = Path(args.cache_dir)
    resume_path = Path(args.resume) if args.resume else cache_dir / "backfill.jsonl"
    report = backfill_range(
        contract,
        start=start,
        end=end,
        cache_dir=cache_dir / "files",
        git_revision=git_revision(args.git_rev),
        max_scans=args.max_scans,
        resume_path=resume_path,
    )
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps({"discovered": report["discovered"], "summary": report["summary"], "range": report["range"]}, indent=2, sort_keys=True)
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fire", description="TitanSkies GOES-19 fire verification CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    audit = sub.add_parser("audit", help="Decode, validate and formally check one FDCC file or URL")
    audit.add_argument("target")
    audit.add_argument("--out", default=None)
    audit.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR))
    audit.add_argument("--expected-sha256", default=None)
    audit.add_argument("--git-rev", default=None)
    audit.set_defaults(func=_cmd_audit)

    prove = sub.add_parser("prove", help="Run minimum-reducer proof obligations")
    prove.add_argument("--broken", action="store_true", help="Run the broken zero-initialized reducer negative control")
    prove.add_argument("--length", type=int, default=3)
    prove.add_argument("--out", default=None)
    prove.set_defaults(func=_cmd_prove)

    replay = sub.add_parser("replay", help="Verify an evidence record digest and re-solve its SMT-LIB when available")
    replay.add_argument("evidence")
    replay.set_defaults(func=_cmd_replay)

    fetch_parser = sub.add_parser("fetch", help="Download an FDCC object with SHA-256 verification")
    fetch_parser.add_argument("--regression", action="store_true", help="Fetch the mandatory 2026-05-25 regression file")
    fetch_parser.add_argument("--url", default=None)
    fetch_parser.add_argument("--sha256", default=None)
    fetch_parser.add_argument("--dest", default=None)
    fetch_parser.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR))
    fetch_parser.set_defaults(func=_cmd_fetch)

    backfill = sub.add_parser("backfill", help="Bounded historical backfill with resumable JSONL checkpoint")
    backfill.add_argument("--start", required=True, help="ISO date/datetime (UTC), inclusive")
    backfill.add_argument("--end", required=True, help="ISO date/datetime (UTC), inclusive")
    backfill.add_argument("--max-scans", type=int, default=None)
    backfill.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR / "backfill"))
    backfill.add_argument("--resume", default=None, help="JSONL resume file (default <cache-dir>/backfill.jsonl)")
    backfill.add_argument("--out", default=None, help="Write full JSON report (rows) to this path")
    backfill.add_argument("--git-rev", default=None)
    backfill.set_defaults(func=_cmd_backfill)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
