"""Merge per-chunk fresh backfill reports into whole-window reports (tooling only).

Preserves the fire-backfill-report v1 schema so scripts/count_power_minima.py
(May) and scripts/audit_goes_window.py (Sep-Nov) consume merged outputs
unchanged. Summary is recomputed with ingest.fire.backfill.summarize_rows.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ingest.fire.backfill import summarize_rows  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("reports", nargs="+", type=Path)
    args = ap.parse_args()
    rows: list[dict] = []
    discovered = 0
    seen_keys: dict[str, str | None] = {}
    duplicate_keys = 0
    for path in args.reports:
        report = json.loads(path.read_text(encoding="utf-8"))
        discovered += int(report["discovered"])
        for row in report["rows"]:
            key = row.get("key")
            if key in seen_keys:
                duplicate_keys += 1
                if seen_keys[key] != row.get("sha256"):
                    raise ValueError(f"duplicate key {key} with differing sha256 across chunk reports")
                continue
            seen_keys[key] = row.get("sha256")
            rows.append(row)
    print(f"deduplicated {duplicate_keys} duplicate keys from overlapping chunk ranges")
    rows.sort(key=lambda r: (r.get("scanStart") or "", r.get("key") or ""))
    merged = {
        "kind": "fire-backfill-report",
        "schemaVersion": 1,
        "interpretationId": "fire-interpretation-v2",
        "range": {"start": args.start, "end": args.end},
        "discovered": len(rows),
        "summary": summarize_rows(rows),
        "historicalReference": {},
        "rows": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(merged, indent=1) + "\n", encoding="utf-8")
    print(f"merged {len(args.reports)} reports -> {len(rows)} rows, discovered={len(rows)}, failures={merged['summary']['failures']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
