"""Private December 18 Table 1 diagnostic; no qualification claim."""

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

_RESULT_SHA256 = "c3e5ec8026ed86557749f51cf502ecad64bcfcfcf0164206fdb0e4dd5acca69e"
_SOURCES_SHA256 = "ef7b2b6d7966bca378cf2567da48a4b6f40ad38531a63805f67a8a203badfa10"
_CONTRACT = "34ea666d7992698efab11c90ea6a992f78cb182cd44f73624438b642f2134e53"
_PAPER = "349462a789f451e2f15ffa6f8935842b7e849e769fb530225f28c0d04efa5d6b"


def _check_manifest(plan, receipts, include_paper=False):
    """Confirm the frozen December 18 contract and session before reading raw archives."""
    from bettong.canonical import digest_of
    from bettong_table1 import _read

    hashes = {k: hashlib.sha256(v).hexdigest() for k, v in _read(receipts).items()}
    hashes["raw"] = plan["raw_sha256"]
    if include_paper:
        hashes["paper"] = _PAPER
    manifest = dict(
        schema="bettong.population-evidence/1",
        investigation="source412-table1",
        operator=plan["operator"],
        contract=_CONTRACT,
        evidence=hashes,
    )
    if digest_of(manifest) != plan["trusted"]:
        raise ValueError("study manifest does not bind this operator and evidence")


def _inventory(data, evidence, deadline, *, authenticate):
    from bettong_inventory import LEDGER
    from bettong_sources import sources

    files, manifest = sources(data, evidence.parent / "source412-impact/raw", LEDGER)
    if len(files) != 492 or hashlib.sha256(manifest).hexdigest() != _SOURCES_SHA256:
        raise ValueError("unexpected December 18 inventory")
    identities = {}
    for digest, path in files.items():
        if time.monotonic() >= deadline:
            raise TimeoutError("December 18 inventory deadline")
        stat = path.lstat()
        identities[digest] = (path, stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if authenticate:
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"source differs from retrieval ledger: {path.name}")
    return identities


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("invalid study digest")
    return value


def _actor(value, role):
    from bettong.ledger import Actor

    if (
        not isinstance(value, dict)
        or set(value) != {"role", "agent_id", "session_id"}
        or value["role"] != role
        or not all(isinstance(s, str) and s.strip() for s in value.values())
    ):
        raise ValueError(f"invalid {role} identity")
    return Actor(**value)


def _validate(plan):
    required = {"assets", "reader", "trusted", "raw_sha256", "weather_sha256", "operator"}
    if not isinstance(plan, dict) or not required <= set(plan) <= required | {"handoff", "workers", "parallel_readers", "scratch_root"}:
        raise ValueError("invalid study plan keys")
    if type(plan.get("parallel_readers", False)) is not bool:
        raise ValueError("invalid reader schedule")
    if "scratch_root" in plan:
        if not plan.get("parallel_readers") or not isinstance(plan["scratch_root"], str) or not Path(plan["scratch_root"]).is_absolute():
            raise ValueError("expected absolute parallel scratch root")
    if type(plan.get("workers", 4)) is not int or plan.get("workers", 4) not in (4, 5, 6):
        raise ValueError("invalid weather worker count")
    for key in ("trusted", "raw_sha256", "weather_sha256"):
        _digest(plan[key])
    assets = plan["assets"]
    if not isinstance(assets, dict) or set(assets) != {"source", "reader", "feeder"}:
        raise ValueError("incomplete station reader assets")
    for item in assets.values():
        if (
            not isinstance(item, dict)
            or set(item) != {"bytes", "sha256"}
            or type(item["bytes"]) is not int
            or not 0 < item["bytes"] <= 1_000_000
        ):
            raise ValueError("invalid reader asset")
        _digest(item["sha256"])
    return _actor(plan["operator"], "operator")


def _ledger(path):
    from bettong.ledger import Ledger

    if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("invalid handoff ledger")
    info = path.lstat()
    if info.st_nlink != 1 or not 0 < info.st_size <= 65536:
        raise ValueError("unsafe ledger size or link count")
    return Ledger(path)


def _check_verification(path, head, actor, candidate, lifecycle, trusted):
    log = _ledger(path)
    if log.head() != {"hash": head, "seq": 1}:
        raise ValueError("unconfirmed verifier head")
    (event,) = log.events()
    if (
        event["hash"] != head
        or event["actor"] != actor.to_dict()
        or event["inputs"]["candidate_head"] != candidate
        or event["inputs"]["lifecycle_head"] != lifecycle
        or event["inputs"]["manifest"] != trusted
        or event["action"] != "bound_recount"
        or event["status"] != "ok"
    ):
        raise ValueError("verifier event mismatch")


def _roles(plan, operator):
    if "handoff" not in plan:
        return None, None
    handoff = plan["handoff"]
    required = {"run", "candidate", "lifecycle_head", "verifier"}
    replay_keys = required | {"ledger", "verification_head"}
    if not isinstance(handoff, dict) or set(handoff) not in (required, replay_keys, replay_keys | {"review", "review_sha256"}):
        raise ValueError("incomplete handoff")
    actor = _actor(handoff["verifier"], "verifier")
    if actor.agent_id == operator.agent_id or actor.session_id == operator.session_id:
        raise ValueError("verifier must use an independent identity and session")
    trial = Path(handoff["run"])
    candidate, lifecycle = _digest(handoff["candidate"]), _digest(handoff["lifecycle_head"])
    if not trial.is_absolute() or trial.resolve(strict=True) != trial:
        raise ValueError("expected canonical operator run")
    outer = _ledger(trial / "lifecycle.jsonl")
    if _ledger(trial / "projection/history.jsonl").head() != {"hash": candidate, "seq": 3} or outer.head() != {"hash": lifecycle, "seq": 3}:
        raise ValueError("unconfirmed operator heads")
    event = outer.events()[-1]
    if (
        event["hash"] != lifecycle
        or event["actor"] != operator.to_dict()
        or event["inputs"]["manifest"] != plan["trusted"]
        or event["outputs"] != {"head": candidate}
        or event["action"] != "candidate"
        or event["status"] != "ok"
    ):
        raise ValueError("operator event mismatch")
    replay = None
    if "ledger" in handoff:
        path, pin = Path(handoff["ledger"]), _digest(handoff["verification_head"])
        _check_verification(path, pin, actor, candidate, lifecycle, plan["trusted"])
        replay = path, pin
    return (actor, trial, candidate, lifecycle), replay


def _review(plan, verification, replay):
    """Load an independently supplied, bounded review for the installed replay checker."""
    handoff = plan.get("handoff", {})
    if "review" not in handoff:
        return None
    from bettong.canonical import canonical_json_bytes
    from bettong.population import Projection, Search
    from bettong.population_review import check_review
    from bettong_candidate_audit import _read_bounded
    from bettong_table1 import Review

    verifier, trial, candidate, lifecycle = verification
    path = Path(handoff["review"])
    pin = _digest(handoff["review_sha256"])
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("invalid review path")
    raw, _ = _read_bounded(path, 65536)
    if hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError("review digest mismatch")
    record = json.loads(raw)
    if not isinstance(record, dict) or not isinstance(record.get("review"), dict):
        raise ValueError("expected bound review")
    judgment = record["review"]
    if raw != canonical_json_bytes(
        dict(
            schema="bettong.population.review/2",
            review=judgment,
            operator=plan["operator"],
            verifier=verifier.to_dict(),
            lifecycle_head=lifecycle,
            verifier_head=replay[1],
            manifest=plan["trusted"],
        )
    ):
        raise ValueError("unrelated review")
    reviewer = _actor(judgment.get("reviewer"), "falsifier")
    folder = path.parent / "evidence"
    if folder.resolve(strict=True) != folder:
        raise ValueError("invalid review evidence directory")
    data = {
        key: _read_bounded(folder / key, 8_388_608)[0]
        for key in ("inventory", "coverage", "coordinates", "decoding", "controls", "findings")
    }
    contract, _ = _read_bounded(trial / "projection/contract.json", 8192)
    if hashlib.sha256(contract).hexdigest() != _CONTRACT:
        raise ValueError("unexpected review contract")
    spec = json.loads(contract)
    search = Search(
        spec["provenance"],
        Projection(**spec["targets"]),
        Projection(**spec["candidates"]),
        spec["fields"],
        tuple(spec["shifts"]),
        spec["output_bytes"],
    )
    inner = canonical_json_bytes(judgment)
    check_review(
        inner,
        hashlib.sha256(inner).hexdigest(),
        spec=search,
        investigation="source412-table1",
        candidate_head=candidate,
        operator=_actor(plan["operator"], "operator"),
        verifier=verifier,
        reviewer=reviewer,
        evidence=data,
    )
    return Review(reviewer, raw, pin, data)


def _paper_cases(data, evidence, output, deadline, *, cancel=None):
    from concurrent.futures import CancelledError

    from bettong.canonical import canonical_json_bytes
    from research.source412 import study, study_paper

    if data != study_paper.ROOT / "titanskies-data" or evidence != study_paper.PRIVATE or evidence not in output.parents:
        raise ValueError("unexpected study roots")
    study_paper._private_dir(output.parent)

    def active():
        if cancel is not None and cancel.is_set():
            raise CancelledError
        if time.monotonic() >= deadline:
            raise TimeoutError("December 18 paper deadline")

    active()
    if cancel is not None:
        study_paper._private_dir(output)
    else:
        output.mkdir(mode=0o700)
    witness, order = output / "witness.json", output / "order.jsonl"
    study._case("witness", data / "station-audit", witness)
    witness_hash = study_paper._digest(witness)
    if witness_hash != "1e0e923dba5f5dc6c9c62ac94098b4102c8bc4401b33bad881e83b566136fefc":
        raise ValueError("unexpected Daugavpils witness")
    active()
    study._case(
        "order", data / "source412-v2", order, cohort=study_paper.WORK / "reference.parquet", reference_path=evidence / "order03.jsonl"
    )
    active()
    paper = study_paper.run(data, evidence, output / "paper", order, deadline=deadline)
    # Keep raw timing and RSS in the role's original file, outside the invariant scientific digest.
    results = dict(paper["result_sha256"])
    latvia = study_paper._json(output / "paper/latvia.json")
    del latvia["elapsed_seconds"], latvia["self_peak_rss_bytes"]
    results["latvia.json"] = hashlib.sha256(json.dumps(latvia, sort_keys=True, allow_nan=False).encode()).hexdigest()
    receipt = canonical_json_bytes(
        dict(schema="source412.paper-diagnostic/1", witness=witness_hash, order=study.REFERENCE, rows=708786, results=results)
    )
    if hashlib.sha256(receipt).hexdigest() != _PAPER:
        raise ValueError("unexpected paper evidence")
    active()
    with (output / "cases.json").open("xb") as f:
        f.write(receipt)
    return {"witness": witness_hash, "order": study.REFERENCE, "rows": 708786, "paper": paper, "receipt": _PAPER}


def run(data, evidence, output, plan, *, deadline, include_paper=False):
    """Run a fresh dual read in the operator, verification or local replay session."""
    operator = _validate(plan)
    parallel = plan.get("parallel_readers", False)
    if parallel and not include_paper:
        raise ValueError("parallel readers require the integrated study")
    data, evidence, output = map(Path, (data, evidence, output))
    reader = Path(plan["reader"])
    if not all(path.is_absolute() for path in (data, evidence, output, reader)):
        raise ValueError("paths must be absolute")
    if output.exists() or output.is_symlink():
        raise ValueError("output must be new")
    if reader != evidence / "second03/reader" or plan["assets"]["reader"]["sha256"] != (
        "02a0ffdfa60a4111d4193adab78a009395227daef0c192df68b2fcf1627b6bde"
    ):
        raise ValueError("unapproved station reader")

    # The caller loads installed Bettong before making source modules importable.
    from bettong.ledger import Ledger

    verification, replay = _roles(plan, operator)
    scratch_options = {}
    if "scratch_root" in plan:
        from research.source412 import study_paper

        scratch_root = Path(plan["scratch_root"])
        study_paper._private_dir(scratch_root)
        # On case-insensitive volumes resolve() may preserve an alias's spelling.
        # The evidence parent also contains the separate raw and reference trees.
        if any(path.samefile(protected) for path in (scratch_root, *scratch_root.parents) for protected in (data, evidence.parent)):
            raise ValueError("scratch must be separate from source inputs and retained evidence")
        role = "operator" if verification is None else "verification" if replay is None else "local_replay"
        scratch_options["workspace"] = scratch_root / role
    parent = output.parent.stat()
    if output.parent.resolve(strict=True) != output.parent or parent.st_uid != os.geteuid() or parent.st_mode & 0o077:
        raise ValueError("expected private canonical output parent")
    source = str(Path(__file__).resolve().parent)
    if source not in sys.path:
        sys.path.append(source)
    from bettong_census_replay import ARCHIVE_NAME
    from bettong_table1 import DualReaders, Inputs, investigate

    station = data / "observations-20261221/stations" / ARCHIVE_NAME
    src = data / "source412-v2"
    inputs = Inputs(
        evidence / "projections",
        station,
        evidence / "member02/reader",
        evidence / "member03/members.tsv",
        data / "radius/raw",
        (data / "world-412/raw", data / "precip-trace/raw"),
        data / "rainfall-verification-v1/decode/locations.parquet",
        src / "weather",
        src / "weather.parquet",
        evidence / "decoder14",
        src / "18.psv",
    )
    receipts = {
        key: evidence / path
        for key, path in {
            "archive": "archive04/output.log",
            "candidates": "candidate-audit01/result.json",
            "targets": "target-audit02/result.json",
            "census": "census07/results.jsonl",
            "locations": "rawlocations/full.jsonl",
            "inventory": "inventory/receipt02.json",
            "bridge": "bridge02/result.json",
        }.items()
    }
    _check_manifest(plan, receipts, include_paper)
    review = _review(plan, verification, replay)
    dual = DualReaders(reader, plan["assets"], data / "japan-20261221/messages/table.txt")
    start = time.monotonic()
    before = _inventory(data, evidence, deadline, authenticate=True)
    extra = {}
    if include_paper:
        parent = output
        if parallel:
            from research.source412 import study_paper

            if data != study_paper.ROOT / "titanskies-data" or evidence != study_paper.PRIVATE or evidence not in parent.parents:
                raise ValueError("unexpected study roots")
            study_paper._private_dir(parent.parent)
            parent.mkdir(mode=0o700)

            def prepare_paper(cancel):
                extra["cases"] = _paper_cases(data, evidence, parent, deadline, cancel=cancel)
                extra["cases_elapsed"] = time.monotonic() - start
        else:
            extra["cases"] = _paper_cases(data, evidence, parent, deadline)
            extra["cases_elapsed"] = time.monotonic() - start
        output = parent / "table1"
    result = investigate(
        inputs,
        receipts,
        output,
        operator=operator,
        verification=verification,
        replay=replay,
        trusted=plan["trusted"],
        deadline=deadline,
        dual=dual,
        overlap=True,
        overlap_audits=include_paper,
        paper_receipt=output.parent / "cases.json" if include_paper else None,
        workers=plan.get("workers", 4),
        record_days=True,
        review=review,
        **scratch_options,
        **({"prepare_paper": prepare_paper} if parallel else {}),
    )
    if review is not None and result.get("reviewed", {}).get("review") != review.digest:
        raise ValueError("reviewed replay did not confirm the requested review")
    if result["raw_sha256"] != plan["raw_sha256"]:
        raise ValueError("dual raw receipt digest mismatch")
    with (output / "raw.json").open("rb") as stream:
        raw = json.load(stream)
    if raw["dual_weather_sha256"] != plan["weather_sha256"]:
        raise ValueError("dual weather digest mismatch")
    trial = output / "run" if verification is None else verification[1]
    events = Ledger(trial / "lifecycle.jsonl").events()
    candidate = Ledger(trial / "projection/history.jsonl").head()["hash"]
    lifecycle = result["lifecycle_head"] if verification is None else verification[3]
    if not events or events[-1]["hash"] != lifecycle or events[-1]["outputs"] != {"head": candidate}:
        raise ValueError("operator head mismatch")
    if verification is not None:
        path = output / "verification.jsonl" if replay is None else replay[0]
        head = result["verification_head"] if replay is None else result["replayed_verification_head"]
        if candidate != verification[2] or (replay is not None and head != replay[1]):
            raise ValueError("verifier head mismatch")
        _check_verification(path, head, verification[0], candidate, lifecycle, plan["trusted"])
    with (trial / "projection/results.jsonl").open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != _RESULT_SHA256:
            raise ValueError("frozen result digest mismatch")
    if before != _inventory(data, evidence, deadline, authenticate=False):
        raise ValueError("source identities changed during study")
    if time.monotonic() >= deadline:
        raise TimeoutError("December 18 study deadline")
    stage = "operator" if verification is None else ("verification" if replay is None else "local_replay")
    return {
        **result,
        **extra,
        "candidate": candidate,
        "lifecycle_head": lifecycle,
        "stage": stage,
        "elapsed": time.monotonic() - start,
        "workers": plan.get("workers", 4),
        "dual_weather_sha256": raw["dual_weather_sha256"],
        "sources": len(before),
        "source_manifest": _SOURCES_SHA256,
    }
