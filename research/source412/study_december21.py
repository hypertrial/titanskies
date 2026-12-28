"""December 21 projection diagnostic; receipts are opaque, not domain validation."""

import hashlib
import os
import time
from dataclasses import asdict
from pathlib import Path

from research.source412.study import _regular
from research.source412.study_december18 import _actor, _check_verification, _digest, _roles

PROVENANCE = "c186fb7c46d221da5c2be2a5978e1f3530866f8c320eac34aa611ed19dd77bb5"
CONTRACT = "0424e11bd3e9fa8b80b6e6d96d455298e53d88c7f73d0e156ff64d659cc4b43a"
RESULT = "3e5907f7c844d1309e36ffc783aa63abb3e62de795aa8b3f008e3e821d656672"
INVESTIGATION = "source412-table1-dec21"


def run(data, evidence, output, plan, *, deadline):
    """Run, recount or replay a receipt-bound projection; caller supervises resources.

    Receipt content is opaque here: domain evidence must be verified separately.
    Weather coverage ends December 20. This does not qualify the edition.
    """
    from bettong.canonical import digest_of
    from bettong.ledger import Ledger
    from bettong.population import Projection, Search
    from bettong.population_bound import run_bound
    from bettong.population_recount import recheck_bound, replay_bound

    required = {"operator", "trusted", "targets", "receipts"}
    if not isinstance(plan, dict) or set(plan) not in (required, required | {"handoff"}):
        raise ValueError("invalid plan keys")
    operator = _actor(plan["operator"], "operator")
    trusted = _digest(plan["trusted"])
    if "handoff" in plan:
        h = plan["handoff"]
        base = {"run", "candidate", "lifecycle_head", "verifier"}
        if not isinstance(h, dict) or set(h) not in (base, base | {"ledger", "verification_head"}):
            raise ValueError("invalid handoff keys")
    receipts = plan["receipts"]
    if not isinstance(receipts, dict) or set(receipts) != {"census", "revisions", "selection", "weather"}:
        raise ValueError("invalid receipt keys")
    data, evidence, output = map(Path, (data, evidence, output))
    root = Path(__file__).resolve().parents[3]
    if data != root / "titanskies-data" or evidence != root / "output/bettong-412-02":
        raise ValueError("unexpected roots")
    parent = output.parent
    if (
        not output.is_absolute()
        or evidence not in output.parents
        or output.exists()
        or output.is_symlink()
        or parent.resolve(strict=True) != parent
        or not parent.is_dir()
        or parent.stat().st_uid != os.geteuid()
        or parent.stat().st_mode & 0o077
    ):
        raise ValueError("expected fresh output under canonical private parent")
    folder = Path(plan["targets"])
    if not folder.is_absolute() or folder.resolve(strict=True) != folder or not folder.is_dir():
        raise ValueError("invalid targets directory")
    receipts = {name: Path(path) for name, path in receipts.items()}
    for path in receipts.values():
        if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_file():
            raise ValueError("invalid receipt path")
    provenance = evidence / "dec21/edition21-receipt.json"
    targets = tuple(folder / f"edition21-target-{side}.tsv" for side in "ab")
    candidates = (evidence / "projections/full3-audit-candidate-a.tsv", evidence / "projections/full3-candidate-b.tsv")
    spec = Search(
        PROVENANCE,
        Projection("8c5b631b2e91dbe1e7752fda7e2eb48a025b8619cfbb8b8fb6c25a8ef4c2fd2c", 30564924, 716724),
        Projection("e29163d87c231eee09d0e26d58f62f2c4c3231837237c39c6ad91b127238a137", 1721308884, 36727646),
        3,
        (-1440, 0, 1440),
        512_000_000,
    )
    if digest_of({"schema": "bettong.population/1", **asdict(spec)}) != CONTRACT:
        raise ValueError("unexpected contract")
    if time.monotonic() >= deadline:
        raise TimeoutError("December 21 deadline")
    hashes = {}
    for label, path in receipts.items():
        with _regular(path) as stream:
            raw = stream.read(1_048_577)
        if not 0 < len(raw) <= 1_048_576:
            raise ValueError(f"invalid {label} receipt size")
        hashes[label] = hashlib.sha256(raw).hexdigest()
    manifest = dict(
        schema="bettong.population-evidence/1", investigation=INVESTIGATION, operator=operator.to_dict(), contract=CONTRACT, evidence=hashes
    )
    if digest_of(manifest) != trusted:
        raise ValueError("unexpected December 21 manifest")
    verification, replay = _roles(plan, operator)
    output.mkdir(mode=0o700)
    common = dict(operator=operator, lifecycle_head=None, trusted=trusted, evidence=receipts, provenance_path=provenance)
    if verification is None:
        lifecycle = run_bound(
            spec,
            INVESTIGATION,
            operator,
            output / "run",
            targets,
            candidates,
            provenance_path=provenance,
            evidence=receipts,
            trusted=trusted,
        )
        trial = output / "run"
        candidate = Ledger(trial / "projection/history.jsonl").head()["hash"]
        stage, extra = "operator", {}
    else:
        verifier, trial, candidate, lifecycle = verification
        common["lifecycle_head"] = lifecycle
        args = (spec, trial, targets, candidates, INVESTIGATION, candidate, verifier)
        if replay is None:
            event = recheck_bound(*args, output / "verification.jsonl", **common)
            head = event["hash"]
            _check_verification(output / "verification.jsonl", head, verifier, candidate, lifecycle, trusted)
            stage, extra = "verification", {"verification_head": head}
        else:
            event = replay_bound(*args, replay[0], **common, scratch=output, verifier_head=replay[1])
            if event["hash"] != replay[1]:
                raise ValueError("replayed verification mismatch")
            _check_verification(replay[0], replay[1], verifier, candidate, lifecycle, trusted)
            stage, extra = "local_replay", {"replayed_verification_head": replay[1]}
    with (trial / "projection/results.jsonl").open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != RESULT:
            raise ValueError("projection result mismatch")
    if time.monotonic() >= deadline:
        raise TimeoutError("December 21 deadline")
    return dict(
        stage=stage,
        candidate=candidate,
        lifecycle_head=lifecycle,
        manifest=trusted,
        diagnostic=True,
        qualified=False,
        scope="projection only; receipt contents opaque; weather ends December 20",
        **extra,
    )
