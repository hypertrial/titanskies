"""December 18 raw decoding joined to the retrospective Table 1 search.

Run under a supervisor with immutable inputs, a pinned installation, a shared
deadline, bounded private scratch and process-tree cleanup. This diagnostic
does not establish independent target selection or authorize publication.
"""

import datetime
import hashlib
import json
import math
import os
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import bettong_archive_replay as weather_reader
import bettong_candidate_audit as candidate_audit
import bettong_census_replay as census_reader
import bettong_evidence as historical
import bettong_weather_bridge as weather_bridge
from bettong.canonical import canonical_json_bytes, sync_directory

DAILY_PIN = "412887aadf6c4e803e1831d5aad4d93e9099dc10cb07f358b66459b46d279319"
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
    _need(type(workers) is int and 1 <= workers <= 6)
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
class DualReaders:
    reader: Path
    assets: dict
    table: Path


@dataclass(frozen=True)
class Review:
    reviewer: object
    review: bytes
    digest: str
    evidence: dict


def compare_dual(reference, census, archive, bridge, candidates, targets, second, assets):
    """Bind the additional reader results without changing the historical comparison."""
    from bettong_adpsfc import TABLE_SHA

    fields = ("archive", "members", "files", "rows", "member_log", "census", "census_bytes", "counts")
    expected = {key: census[key] for key in fields}
    expected.update(schema="source412.second-census/1", assets=assets)
    _need(canonical_json_bytes(second) == canonical_json_bytes(expected))
    _need(set(assets) == {"reader", "source", "feeder"})
    _need(assets["reader"]["sha256"] != census["decoder"] and assets["source"]["sha256"] != census["source"])
    primary = dict(archive)
    _need(primary.get("complete") is True and len(primary["days"]) == 266)
    _need(primary.pop("second_table_sha256", None) == TABLE_SHA)
    _need(primary["scope"] == "two raw weather decoders and location comparison")
    primary["scope"] = "raw weather decoding and location comparison"
    primary["days"] = [dict(record) for record in archive["days"]]
    for index, record in enumerate(primary["days"]):
        day = (datetime.date(2026, 3, 30) + datetime.timedelta(days=index)).strftime("%Y%m%d")
        _need(record["day"] == day and record.pop("second_table_sha256", None) == TABLE_SHA)
        _need(set(record["cycles"]) == ({"00", "06", "12"} if day == "20260901" else {"00", "06", "12", "18"}))
    historical_raw = compare_fresh(reference, census, primary, bridge, candidates, targets)
    # The historical bytes already bind each day. Retain the dual receipt digest
    # separately so the additional checks cannot be dropped during replay.
    stable = {key: value for key, value in archive.items() if key not in ("elapsed", "workers")}
    return canonical_json_bytes(
        dict(
            schema="source412.raw-comparison/2",
            historical_sha256=_sha(historical_raw),
            second_census=second,
            dual_weather_sha256=_sha(canonical_json_bytes(stable)),
            second_table_sha256=TABLE_SHA,
            scope="two station and weather decoders with retrospective target selection",
        )
    )


@dataclass(frozen=True)
class CensusGzip:
    """Physical pin supplied by the independently trusted portable manifest."""

    size: int
    sha256: str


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
    census_gzip: CensusGzip | None = None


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


def _branches(stations, weather, deadline, *, audits=None):
    """Keep the original main-thread weather scheduling for ordinary runs."""
    tasks = (stations,) if audits is None else (stations, audits)
    archive, station, *checks = _joined(weather, deadline, *tasks)
    return station, archive, *checks


def _joined(foreground, deadline, *background):
    """Run independent branches, keeping foreground work on the calling thread.

    The caller must supervise all descendant groups and enforce the hard deadline.
    Cancellation stops further stages and lets in-flight work drain before return.
    """
    cancel = Event()

    def task(function):
        try:
            return function(cancel)
        except BaseException:
            cancel.set()
            raise

    _check(deadline)
    with ThreadPoolExecutor(max_workers=len(background)) as pool:
        futures = []
        try:
            for fn in background:
                futures.append(pool.submit(task, fn))
            main = foreground(cancel)
            results = [f.result(timeout=max(0, deadline - time.monotonic())) for f in futures]
        except CancelledError:
            cancel.set()
            # A sibling may have cancelled while the failing worker was unwinding.
            for f in futures:
                try:
                    f.result(timeout=max(0, deadline - time.monotonic()))
                except CancelledError:
                    continue
            raise
        finally:
            cancel.set()
    _check(deadline)
    return main, *results


def investigate(
    inputs,
    receipts,
    output,
    *,
    operator,
    trusted,
    deadline,
    verification=None,
    replay=None,
    dual=None,
    review=None,
    overlap=False,
    overlap_audits=False,
    paper_receipt=None,
    prepare_paper=None,
    workspace=None,
    workers=4,
    record_days=False,
):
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
    _need(review is None or (isinstance(review, Review) and replay is not None))
    _need(dual is None or isinstance(dual, DualReaders))
    _need(type(overlap) is bool and (not overlap or dual is not None))
    _need(type(workers) is int and 1 <= workers <= 6)
    _need(type(record_days) is bool)
    compressed = inputs.census_gzip
    _need(type(overlap_audits) is bool and (not overlap_audits or (overlap and compressed is None)))
    if prepare_paper is not None:
        _need(callable(prepare_paper) and overlap_audits and paper_receipt is not None)
    if compressed is not None:
        _need(
            isinstance(compressed, CensusGzip)
            and type(compressed.size) is int
            and 0 < compressed.size <= 5_000_000_000
            and type(compressed.sha256) is str
            and len(compressed.sha256) == 64
            and all(c in "0123456789abcdef" for c in compressed.sha256)
        )
    if dual is not None:
        assets = {k: dict(v) for k, v in dual.assets.items()}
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
    if paper_receipt is not None:
        _need("paper" not in paths)
        paths["paper"] = paper_receipt
        if prepare_paper is None:
            reference.update(_read({"paper": paper_receipt}))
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
    if workspace is not None:
        _need(prepare_paper is not None and record_days and workspace.is_absolute())
        parent = workspace.parent
        owner = parent.stat()
        _need(parent.resolve(strict=True) == parent and owner.st_uid == os.geteuid() and not owner.st_mode & 0o077)
        _need(workspace != output and output not in workspace.parents and workspace not in output.parents)
        workspace.mkdir(mode=0o700)
    output.mkdir(mode=0o700)
    work = output if workspace is None else workspace
    scratch = work / "scratch"
    scratch.mkdir(mode=0o700)
    stages = {}

    def stage(name, function, *args, **kwargs):
        _check(deadline)
        start = time.monotonic()
        result = function(*args, **kwargs)
        _check(deadline)
        stages[name] = time.monotonic() - start
        return result

    def station(cancel, *, second=False):
        fn = census_reader.second_census if second else census_reader.replay
        return stage(
            "second_census" if second else "census",
            fn,
            inputs.raw_station_archive,
            dual.reader if second else inputs.station_reader,
            inputs.members,
            deadline=deadline,
            **({"assets": assets} if second else {}),
            **({} if cancel is None else {"cancel": cancel}),
        )

    def stations(cancel):
        return station(cancel), station(cancel, second=True) if dual is not None else None

    def weather(cancel):
        return stage(
            "archives",
            weather_reader.replay,
            paths["inventory"],
            paths["locations"],
            inputs.locations,
            inputs.daily_archives,
            inputs.weather,
            inputs.runtime,
            scratch,
            workers,
            False,
            inputs.alternate_roots,
            **({"day_log": work / "weather-days.jsonl"} if record_days else {}),
            **({} if dual is None else {"second_table": dual.table}),
            **({} if cancel is None else {"cancel": cancel}),
            deadline=deadline,
        )

    def audits(cancel):
        # Compare pinned projections independently. No raw acceptance or ledger
        # write is possible until all reader and audit results have joined.
        def active():
            if cancel is not None and cancel.is_set():
                raise CancelledError
            _check(deadline)

        active()
        bridge = stage("bridge", weather_bridge.audit, paths["archive"], inputs.parquet, inputs.weather)
        active()
        candidate_report = stage(
            "candidate_audit",
            candidate_audit.audit,
            paths["locations"],
            report["archive_reference_sha256"],
            inputs.weather,
            *candidates,
            report["candidate_sha256"],
        )
        active()
        if compressed is None:
            target_report = stage(
                "target_audit",
                target_audit.audit,
                inputs.census,
                inputs.parquet,
                targets[0],
                scratch,
                **({"materialize": True} if prepare_paper is not None else {}),
            )
        else:
            target_report = stage(
                "target_audit",
                target_audit.audit_gzip,
                inputs.census,
                inputs.parquet,
                targets[0],
                scratch,
                size=compressed.size,
                sha256=compressed.sha256,
                deadline=deadline,
            )
        return bridge, candidate_report, target_report

    if prepare_paper is not None:
        # Paper controls own SIGALRM and stdout. Run them on the main thread
        # while independent readers process their own streams. Defer the
        # memory-heavy target audit until the paper controls have completed.
        def controls(cancel):
            if cancel.is_set():
                raise CancelledError
            prepare_paper(cancel)
            _check(deadline)
            reference.update(_read({"paper": paper_receipt}))
            return audits(cancel)

        checks, census, second, archive = stage(
            "readers_wall", _joined, controls, deadline, station, lambda cancel: station(cancel, second=True), weather
        )
    elif overlap_audits:
        (census, second), archive, checks = stage("readers_wall", _branches, stations, weather, deadline, audits=audits)
    elif overlap:
        (census, second), archive = stage("readers_wall", _branches, stations, weather, deadline)
    else:
        census, second = stations(None)
        archive = weather(None)
    bridge, candidate_report, target_report = checks if overlap_audits else audits(None)
    audited = {name: reference[name] for name in ("archive", "bridge", "candidates", "targets", "census")}
    comparison = (audited, census, archive, bridge, candidate_report, target_report)
    if dual is None:
        raw = compare_fresh(*comparison)
    else:
        _need(canonical_json_bytes(assets) == canonical_json_bytes(dual.assets))
        raw = compare_dual(*comparison, second, assets)
    _need(_read({**paths, "projection": provenance}) == reference and not any(scratch.iterdir()))
    if workspace is not None:
        # Keep high-churn intermediates off the evidence volume. Only publish
        # the ordered diagnostic after both readers and all audits agree.
        journal = workspace / "weather-days.jsonl"
        payload, _ = candidate_audit._read_bounded(journal, 4_000_000)
        _need(len(payload.splitlines()) == 266 and _sha(payload) == DAILY_PIN)
        _write(output / journal.name, payload)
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
        elif review is not None:
            from bettong.population_recount import replay_review_bound

            reviewed = stage(
                "reviewed_replay",
                replay_review_bound,
                *args,
                ledger,
                scratch=scratch,
                verifier_head=verifier_head,
                reviewer=review.reviewer,
                review=review.review,
                review_digest=review.digest,
                review_evidence=review.evidence,
                **bindings,
            )
            _need(reviewed["verifier_head"] == verifier_head and reviewed["review"] == review.digest and not any(scratch.iterdir()))
            result = {"replayed_verification_head": verifier_head, "portable": False, "reviewed": reviewed}
        else:
            event = stage("local_replay", replay_bound, *args, ledger, scratch=scratch, verifier_head=verifier_head, **bindings)
            _need(event["hash"] == verifier_head and not any(scratch.iterdir()))
            result = {"replayed_verification_head": event["hash"], "portable": False}
    _need(_read({**paths, "projection": provenance}) == {**reference, "raw": raw})
    _check(deadline)
    return dict(**result, qualified=False, stages=stages, raw_sha256=_sha(raw), manifest=trusted)
