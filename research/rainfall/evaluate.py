"""Scientific policy for ranking exploratory patterns separately from proof outcomes."""

from __future__ import annotations

import json
import math
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path
from typing import Any

from research.protocol import digest

from . import compute, proof, science, store


def policy() -> str:
    return compute.fingerprint("primary", "secondary", "science", "proof", "evaluate")


def check_scalar(first: dict, second: dict, name: str) -> bool:
    for k, v in first["attributes"].get(name, {}).items():
        other = second["metadata_attributes"]["scalars"].get(name, {}).get(k)
        if isinstance(other, list) and len(other) == 1:
            other = other[0]
        if other != v:
            return False
    return True


def details(d: dict, product: str) -> dict:
    a, b = d["first"], d["second"]
    report = science.compare(a, b, product)
    report["version"] = d["version"]
    attrs = a["metadata_attributes"]["quality"]
    valid = report["quality_diagnostics"]["valid_flags"]
    good = report["quality_diagnostics"]["bit0_good_flags"]
    metrics = report["metrics"]
    scalars = a["scalars"]
    fields = {field["name"]: field for field in report["fields"]}
    for name, field in fields.items():
        if report["agreement"] and a["raw_kinds"].get(name) == "nonfinite":
            field["status"] = "nonfinite"
    if not all(check_scalar(a, b, k) for k in fields):
        report["agreement"] = False
        for field in fields.values():
            field["status"] = "reader_disagreement"

    def value(key: str) -> float | None:
        field = fields.get(key)
        if field and field["status"] == "exploratory":
            return field["raw"]
        return None

    percentages = {}
    if product == "legacy" and valid:
        for key, mask, val in zip(
            attrs.get("flag_meanings", "").split(), attrs.get("flag_masks", []), attrs.get("flag_values", []), strict=True
        ):
            name = "percent_" + key
            if name not in attrs:
                continue
            count = sum(
                n for i, n in enumerate(a["quality_counts"]) if i != (int(attrs.get("_FillValue", 255)) & 255) and (i & mask) == val
            )
            percentages[name] = {"raw": attrs[name], "fraction": count / valid, "percentage": 100 * count / valid}
    report["quality_percentages"] = percentages
    if product == "enterprise":
        # Retrieval success (bit zero clear) and optimal quality (all bits clear)
        # are different predicates. Record the competing interpretation as well.
        optimal = a["quality_counts"][0]
        alt = {
            "total_number_retrievals": good,
            "percentage_optimal_retrievals": 100 * optimal / valid if valid else None,
            "percentage_bad_retrievals": 100 * (valid - optimal) / valid if valid else None,
        }
        report["reconciled"] = bool(
            report["agreement"]
            and good == report["quality_diagnostics"]["bit0_clear_grid_metrics"]["all_count"]
            and good == value("quality_information.total_number_retrievals")
        )
        report["quality_diagnostics"]["success_and_optimal"] = alt
        for field in fields.values():
            name = field["name"].split(".")[-1]
            field["bit0_alternative"] = {
                "total_number_retrievals": valid,
                "percentage_optimal_retrievals": 100 * good / valid if valid else None,
                "percentage_bad_retrievals": 100 * (valid - good) / valid if valid else None,
            }[name]
            field["calculated"] = alt[field["name"].split(".")[-1]]
            if field["calculated"] is not None and field["raw"] is not None and report["agreement"]:
                field["status"] = "consistent" if math.isclose(field["raw"], field["calculated"], abs_tol=1e-5) else "exploratory"
        return report
    rec = value("total_pixels_with_successful_retrieval") == metrics["all_count"] == good
    if rec:
        fields["total_pixels_with_successful_retrieval"]["status"] = "consistent"
    report["reconciled"] = rec
    cert = report["proof_certificate"]
    if cert and report["agreement"]:
        c = cert["result"]
        options = {"mean_rainfall_rate": c["status"], "total_pixels_with_rain": c.get("rain_count_status", "inconclusive")}
        for label, stat in [
            ("minimum", "minimum_rainfall_rate"),
            ("maximum", "maximum_rainfall_rate"),
            ("rain_sum", "total_rain_volume"),
            ("standard_deviation", "standard_deviation_rainfall_rate"),
        ]:
            options[stat] = c.get("scalar_comparisons", {}).get(label, {}).get("status", "inconclusive")
        for name, option in options.items():
            if value(name) is None:
                continue
            fields[name]["status"] = option if rec else "inconclusive"
            if name == "total_pixels_with_rain" and rec and c.get("rain_count_interval") == [scalars[name]] * 2:
                fields[name]["status"] = "consistent"
        if not rec:
            report["proof"] = {"status": "inconclusive", "reason": "Unresolved quality or count population"}
        if fields["mean_rainfall_rate"]["status"] != "interpretation_dependent_contradiction":
            report["proof"].pop("conditional_candidate", None)
        # Only endpoint codes can conceal out-of-range retrievals under the clipping model.
        f = fields["rainfall_rate_outlier_pixel_count"]
        limits = a["metadata_attributes"]["rain"].get("valid_range")
        if limits:
            f["endpoint_count"] = sum(a["hist"][int(i)] for i in limits)
            f["calculated"] = sum(n for i, n in enumerate(a["hist"]) if n and not 0 <= i * a["scale"] + a["offset"] <= 100)
    return report


def solver_check(certificate: dict) -> dict:
    """Check intersection of the certified mean intervals. SAT is not a witness for every pixel."""
    import z3

    if not proof.verify(certificate):
        raise ValueError("Invalid interval proof")
    r = certificate["result"]
    if not r.get("reported_interval"):
        return {"status": "unavailable"}
    x = z3.Real("mean_mm_h")
    solver = z3.Solver()
    solver.set(timeout=2000)
    for interval in (r["reported_interval"], r["mean_interval"]):
        left, right = [z3.RealVal(str(Fraction(*v))) for v in interval]
        solver.add(x >= left, x <= right)
    try:
        verdict = str(solver.check())
        if verdict == "unknown" and "timeout" in solver.reason_unknown():
            verdict = "timeout"
        return {"status": verdict, "smt2": solver.to_smt2()}
    except z3.Z3Exception as exc:
        return {"status": "error", "message": str(exc)}


def summarize(result: dict) -> dict:
    fields = {x["name"]: x for x in result["fields"]}
    compact = {k: result[k] for k in ("agreement", "version", "metrics", "fields", "quality_percentages")}
    compact["proof_status"] = result["proof"]["status"]
    cert = result.get("proof_certificate")
    compact["certificate"] = cert["sha256"] if cert else None
    compact["reconciled"] = result.get("reconciled")
    q = result["quality_diagnostics"]
    compact["quality_valid"] = q["valid_flags"]
    compact["bit0_mean"] = q["bit0_clear_grid_metrics"]["all_mean"]
    m = result["metrics"]
    mean = fields.get("mean_rainfall_rate", {})
    raw = mean.get("raw")
    compact["mean"] = raw
    compact["mean_state"] = mean.get("status")
    compact["masked"] = mean.get("masked")
    compact["volume_state"] = fields.get("total_rain_volume", {}).get("status")
    compact["closest"] = None
    if result["agreement"] and raw is not None and raw >= 0:
        residual = {k: abs(raw - m[k]) for k in ("wet_mean", "all_mean", "threshold_mean") if m[k] is not None}
        if residual:
            best = min(residual.values())
            tied = [k for k, v in residual.items() if v <= best + 1e-9]
            compact["closest"] = tied[0] if len(tied) == 1 else "ambiguous"
    return compact


def process(job: tuple) -> tuple:
    root, row = job
    try:
        d = compute.read_pair(root, row["h"], row["url"])
        answer = details(d, row["product"])
        result = summarize(answer)
        return row, result, None
    except Exception as exc:
        return row, None, f"{type(exc).__name__}: {exc}"


def store_result(root: Path, row: dict, rev: str, result: dict) -> None:
    ident = [row["url"], rev, row["h"]]
    body = json.dumps(result, allow_nan=False, separators=(",", ":"), sort_keys=True)
    checksum = digest([*ident, body])
    with store.db(root) as c:
        old = c.execute("select seal from results where url=? and policy=?", tuple(ident[:2])).fetchone()
        if old and old[0] != checksum:
            raise ValueError("Conflicting result at immutable policy")
        c.execute("insert or ignore into results values(?,?,?,?,?)", (*ident, body, checksum))
        c.execute("delete from issues where id=?", ("score/" + row["url"],))


def score(root: Path, phases: list[str], workers: int = 2) -> dict:
    rev = policy()
    key = compute.readers()
    with store.db(root) as c:
        known = {r[0] for r in c.execute("select url from results where policy=?", (rev,))}
    rows = [x for x in compute.jobs(root, phases) if x["url"] not in known and x["h"] and compute.checkpoint(root, x["h"], key).exists()]
    n = 0
    with ProcessPoolExecutor(workers) as pool:
        for i in range(0, len(rows), 100):
            store.guard(root, 10 * store.MIB)
            for row, result, error in pool.map(process, [(root, r) for r in rows[i : i + 100]]):
                if error:
                    store.issue(root, "score/" + row["url"], error)
                else:
                    store_result(root, row, rev, result)
                    n += 1
    return dict(scored=n, errors=len(rows) - n)


def records(root: Path, all_revisions: bool = False) -> Any:
    rev = policy()
    with store.db(root) as c:
        for x in c.execute(
            """select s.*,r.sha,r.result,r.seal,
        exists(select 1 from sources older where older.slot=s.slot and older.product=s.product
        and older.sat=s.sat and older.prior_sha is not null) as seen,
        exists(select 1 from sources newer where newer.sat=s.sat and newer.product=s.product
        and newer.start=s.start and newer.end=s.end
        and (newer.created>s.created or (newer.created=s.created and newer.url<s.url))) as superseded
        from results r join sources s on r.url=s.url where r.policy=? order by s.start,s.sat""",
            (rev,),
        ):
            row = dict(x)
            if row["superseded"] and not all_revisions:
                continue
            body = row.pop("result")
            if digest([row["url"], rev, row["sha"], body]) != row["seal"]:
                raise ValueError("Changed result")
            yield {**row, **json.loads(body)}
