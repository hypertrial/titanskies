"""Check a pinned, private v1 claim review against a stable evidence snapshot.

The host supplies the independently retained plan digest and a resolver for
actual artifact digests. This checks review bindings, not scientific validity.
"""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass

CLAIMS = tuple(f"M{i:02d}" for i in range(1, 14)) + tuple(f"W{i:02d}" for i in range(1, 8))
ROLES = ("inputs", "exclusions", "calculation", "independent")


@dataclass(frozen=True)
class Result:
    claim: str
    status: str
    problems: tuple[str, ...]


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs), "duplicate key")
    return obj


def _fields(obj, *keys):
    _require(isinstance(obj, dict) and obj.keys() == set(keys), "unexpected fields")


def _text(value, limit):
    _require(isinstance(value, str) and 0 < len(value) <= limit and value.strip() and value.isprintable(), "invalid text")
    return value


def _control(control, pins):
    _fields(control, "id", "scope", "limits", "decision", "evidence")
    label = _text(control["id"], 80)
    _require(re.fullmatch(r"[a-zA-Z0-9_-]+", label), "control id")
    for field in ("scope", "limits"):
        _text(control[field], 4096)
    _require(control["decision"] in ("supported", "withheld"), "decision")
    evidence = control["evidence"]
    _fields(evidence, *ROLES)
    calculation = set()
    for role in ROLES:
        refs = evidence[role]
        _require(isinstance(refs, list) and 1 <= len(refs) <= 128, "evidence count")
        seen = set()
        for ref in refs:
            _fields(ref, "name", "sha256")
            name = _text(ref["name"], 512)
            _require(
                re.fullmatch(r"[a-zA-Z0-9_./-]+", name) and all(part not in ("", ".", "..") for part in name.split("/")),
                "evidence name",
            )
            pin = _text(ref["sha256"], 64)
            _require(re.fullmatch("[0-9a-f]{64}", pin), "evidence digest")
            _require(name not in seen and pins.setdefault(name, pin) == pin, "duplicate or conflicting reference")
            seen.add(name)
            if role == "calculation":
                calculation.add(pin)
            if role == "independent":
                _require(pin not in calculation, "reused calculation")
    return label


def _validate(data):
    try:
        plan = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("excessive nesting") from exc
    _fields(plan, "schema", "claims")
    _require(plan["schema"] == "source412.review/1", "review schema")
    claims = plan["claims"]
    _require(isinstance(claims, list) and len(claims) == len(CLAIMS), "claim count")
    pins = {}
    for claim, expected in zip(claims, CLAIMS, strict=True):
        _fields(claim, "id", "controls")
        _require(claim["id"] == expected, "claim order")
        controls = claim["controls"]
        _require(isinstance(controls, list) and 1 <= len(controls) <= 64, "control count")
        labels = {_control(control, pins) for control in controls}
        _require(len(labels) == len(controls), "duplicate control")
    return claims, pins


def review(data: bytes, *, expected_sha256: str, digest: Callable[[str], str | None]) -> tuple[Result, ...]:
    """Return the weakest control status per claim, without conferring approval."""
    _require(type(data) is bytes and len(data) <= 4 * 1024**2, "review size")
    _require(type(expected_sha256) is str and hashlib.sha256(data).hexdigest() == expected_sha256, "review pin")
    claims, pins = _validate(data)
    failed = set()
    for name, pin in pins.items():
        try:
            actual = digest(name)
        except OSError:
            actual = None
        if type(actual) is not str or actual != pin:
            failed.add(name)
    results = []
    for claim in claims:
        problems = []
        withheld = False
        for control in claim["controls"]:
            withheld |= control["decision"] == "withheld"
            for role in ROLES:
                for ref in control["evidence"][role]:
                    if ref["name"] in failed:
                        problems.append(f"{control['id']} {role} {ref['name']}")
        status = "blocked" if problems else "withheld" if withheld else "supported"
        results.append(Result(claim["id"], status, tuple(problems)))
    return tuple(results)
