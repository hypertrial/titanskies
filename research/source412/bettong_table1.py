"""One December 18 raw decoding path joined to the retrospective Table 1 search.

Run under a supervisor with immutable inputs, a pinned installation, a shared
deadline, bounded private scratch and process-tree cleanup. This diagnostic
does not establish two independent raw decoders or authorize publication.
"""

import hashlib
import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path

import bettong_archive_replay as weather_reader
import bettong_candidate_audit as candidate_audit
import bettong_census_replay as census_reader
import bettong_evidence as historical
import bettong_weather_bridge as weather_bridge
from bettong.canonical import canonical_json_bytes, sync_directory

CENSUS_PIN = "61451a77812990b9920e5f62576da3cffb7d85964dd8e7ec80e8c7c8e41b381c"


def _need(condition):
    if not condition:
        raise ValueError("December 18 raw and projected evidence disagree")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def compare_fresh(reference, census, archive, bridge, candidates, targets):
    """Compare to already authenticated historical references. Bind all fields except run timing and worker count."""
    _need(set(reference) == {"census", "targets", "candidates", "archive", "bridge"})
    _need(_sha(canonical_json_bytes(census)) == CENSUS_PIN)
    _need(census["census"] == targets["pins"]["census"] and bridge["parquet_sha256"] == targets["pins"]["weather"])
    data = {"archive": dict(archive), "bridge": bridge, "candidates": candidates, "targets": targets}
    old = json.loads(reference["archive"])
    workers, elapsed = archive["workers"], archive["elapsed"]
    _need(type(workers) is int and 1 <= workers <= 4)
    _need(type(elapsed) in (float, int) and 0 < elapsed <= 3600 and math.isfinite(elapsed))
    for label, result in data.items():
        if label == "archive":
            result.update(workers=old["workers"], elapsed=old["elapsed"])
        _need((json.dumps(result, sort_keys=True, allow_nan=False) + "\n").encode() == reference[label])
    return canonical_json_bytes(
        dict(
            schema="source412.raw-comparison/1",
            census=census,
            references={k: _sha(v) for k, v in reference.items()},
            scope="one raw decoding path and retrospective projected population",
        )
    )


@dataclass(frozen=True)
class Inputs:
    projections: Path
    raw_station_archive: Path
    station_reader: Path
    members: Path
    daily_archives: Path
    alternate_roots: tuple[Path, ...]
    locations: Path
    weather: Path
    parquet: Path
    runtime: Path
    census: Path


def _check(deadline):
    if not 0 < deadline - time.monotonic() <= 3600:
        raise TimeoutError("outside the investigation clock")


def _read(paths):
    return {name: candidate_audit._read_bounded(path, 1_000_000)[0] for name, path in paths.items()}


def _write(path, raw):
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW, 0o600)) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(path.parent)


def investigate(inputs, receipts, output, *, operator, trusted, deadline, verification=None, replay=None):
    """Launch fresh checks before either an operator search or a separate verifier recount.

    Supply externally trusted pins, isolated processes and a fresh private output
    directory per role. The verifier tuple is (actor, original run, candidate head,
    lifecycle head). Its raw report must match the same approved manifest.
    For local replay supply the same tuple and (existing verification path,
    externally trusted verifier head). This reads the original verifier event.
    """
    import bettong_target_audit as target_audit
    from bettong.population import Projection, Search
    from bettong.population_bound import run_bound
    from bettong.population_recount import recheck_bound, replay_bound

    _check(deadline)
    if replay is not None:
        _need(verification is not None)
        ledger, verifier_head = replay
        _need(isinstance(ledger, Path) and ledger.resolve(strict=True) == ledger and ledger.is_file())
        _need(type(verifier_head) is str and len(verifier_head) == 64 and all(c in "0123456789abcdef" for c in verifier_head))
    p = inputs.projections
    paths = dict(receipts)
    _need("projection" not in paths)
    paths["projection"] = p / "full3-receipt.json"
    reference = _read(paths)
    report = historical.linked_report(reference)
    provenance = paths.pop("projection")
    outputs = json.loads(reference["projection"])["outputs"]
    spec = Search(
        _sha(reference["projection"]),
        Projection(**outputs["target-a"]),
        Projection(**outputs["candidate-a"]),
        3,
        (-1440, 0, 1440),
        512_000_000,
    )
    candidates = (p / "full3-audit-candidate-a.tsv", p / "full3-candidate-b.tsv")
    targets = (p / "full2-target-a.tsv", p / "full3-target-b.tsv")
    _need(output.absolute() == output.resolve() and not output.parent.stat().st_mode & 0o077)
    output.mkdir(mode=0o700)
    scratch = output / "scratch"
    scratch.mkdir(mode=0o700)
    stages = {}

    def stage(name, function, *args, **kwargs):
        _check(deadline)
        start = time.monotonic()
        result = function(*args, **kwargs)
        _check(deadline)
        stages[name] = time.monotonic() - start
        return result

    census = stage("census", census_reader.replay, inputs.raw_station_archive, inputs.station_reader, inputs.members, deadline=deadline)
    archive = stage(
        "archives",
        weather_reader.replay,
        paths["inventory"],
        paths["locations"],
        inputs.locations,
        inputs.daily_archives,
        inputs.weather,
        inputs.runtime,
        scratch,
        4,
        False,
        inputs.alternate_roots,
        deadline=deadline,
    )
    bridge = stage("bridge", weather_bridge.audit, paths["archive"], inputs.parquet, inputs.weather)
    candidate_report = stage(
        "candidate_audit",
        candidate_audit.audit,
        paths["locations"],
        report["archive_reference_sha256"],
        inputs.weather,
        *candidates,
        report["candidate_sha256"],
    )
    target_report = stage("target_audit", target_audit.audit, inputs.census, inputs.parquet, targets[0], scratch)
    audited = {name: reference[name] for name in ("archive", "bridge", "candidates", "targets", "census")}
    raw = compare_fresh(audited, census, archive, bridge, candidate_report, target_report)
    _need(_read({**paths, "projection": provenance}) == reference and not any(scratch.iterdir()))
    paths["raw"] = output / "raw.json"
    _write(paths["raw"], raw)
    bindings = dict(provenance_path=provenance, evidence=paths, trusted=trusted)
    study = "source412-table1"
    if verification is None:
        head = stage("search", run_bound, spec, study, operator, output / "run", targets, candidates, **bindings)
        result = {"lifecycle_head": head}
    else:
        actor, root, candidate, lifecycle = verification
        args = (spec, root, targets, candidates, study, candidate, actor)
        bindings.update(operator=operator, lifecycle_head=lifecycle)
        if replay is None:
            event = stage("recount", recheck_bound, *args, output / "verification.jsonl", **bindings)
            result = {"verification_head": event["hash"]}
        else:
            event = stage("local_replay", replay_bound, *args, ledger, scratch=scratch, verifier_head=verifier_head, **bindings)
            _need(event["hash"] == verifier_head and not any(scratch.iterdir()))
            result = {"replayed_verification_head": event["hash"], "portable": False}
    _need(_read({**paths, "projection": provenance}) == {**reference, "raw": raw})
    _check(deadline)
    return dict(**result, qualified=False, stages=stages, raw_sha256=_sha(raw), manifest=trusted)
