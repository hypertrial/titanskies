"""Synthetic controls for the Source 412 claim-by-claim review."""

import copy
import hashlib
import json
from dataclasses import FrozenInstanceError

import pytest
from research.source412.v42.claim_review import review

CLAIMS = [*(f"M{i:02d}" for i in range(1, 14)), *(f"W{i:02d}" for i in range(1, 8))]
ROLES = ("inputs", "exclusions", "calculation", "independent")


def identity(value):
    return hashlib.sha256(value.encode()).hexdigest()


def sample():
    claims = []
    sources = {}
    for claim in CLAIMS:
        evidence = {}
        for role in ROLES:
            name = f"{claim}/{role}.json"
            sources[name] = identity(name)
            evidence[role] = [{"name": name, "sha256": sources[name]}]
        claims.append(
            {
                "id": claim,
                "controls": [
                    {
                        "id": "control",
                        "scope": "declared scope",
                        "limits": "declared limits",
                        "decision": "supported",
                        "evidence": evidence,
                    }
                ],
            }
        )
    return {"schema": "source412.review/1", "claims": claims}, sources


def encoded(data):
    return json.dumps(data, separators=(",", ":"), ensure_ascii=True).encode()


def run(data, sources):
    raw = encoded(data)
    return review(raw, expected_sha256=hashlib.sha256(raw).hexdigest(), digest=sources.get)


def test_valid_review_has_ordered_immutable_results():
    data, sources = sample()
    results = run(data, sources)
    assert isinstance(results, tuple)
    assert [r.claim for r in results] == CLAIMS
    assert all(r.status == "supported" and r.problems == () for r in results)
    with pytest.raises((FrozenInstanceError, AttributeError, TypeError)):
        results[0].status = "supported"


def test_wrong_manifest_digest_refuses_before_receipt_access():
    data, _ = sample()
    calls = []
    with pytest.raises(ValueError):
        review(encoded(data), expected_sha256="0" * 64, digest=lambda name: calls.append(name))
    assert calls == []


@pytest.mark.parametrize("mode", ["missing", "missing_exception", "changed", "swapped"])
@pytest.mark.parametrize("role", ROLES)
def test_receipt_errors_block_only_dependent_claim(mode, role):
    data, sources = sample()
    name = data["claims"][3]["controls"][0]["evidence"][role][0]["name"]
    if mode == "missing_exception":

        def lookup(key):
            if key == name:
                raise FileNotFoundError(key)
            return sources.get(key)
    else:
        if mode == "missing":
            del sources[name]
        elif mode == "changed":
            sources[name] = identity("changed")
        else:
            sources[name] = sources[data["claims"][4]["controls"][0]["evidence"][role][0]["name"]]
        lookup = sources.get
    raw = encoded(data)
    results = review(raw, expected_sha256=hashlib.sha256(raw).hexdigest(), digest=lookup)
    assert results[3].claim == CLAIMS[3]
    assert results[3].status == "blocked" and results[3].problems
    assert all(r.status == "supported" and not r.problems for i, r in enumerate(results) if i != 3)


def test_control_decisions_combine_with_missing_evidence():
    data, sources = sample()
    first = data["claims"][0]["controls"][0]
    second = copy.deepcopy(first)
    second["id"] = "another"
    second["decision"] = "withheld"
    data["claims"][0]["controls"].append(second)
    assert run(data, sources)[0].status == "withheld"
    del sources[first["evidence"]["inputs"][0]["name"]]
    result = run(data, sources)[0]
    assert result.status == "blocked" and result.problems


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(schema="other"),
        lambda d: d.update(extra=True),
        lambda d: d.pop("schema"),
        lambda d: d["claims"].pop(),
        lambda d: d["claims"].append(copy.deepcopy(d["claims"][-1])),
        lambda d: d["claims"].reverse(),
        lambda d: d["claims"][0].update(id="W01"),
        lambda d: d["claims"][0].update(extra=True),
        lambda d: d["claims"][0].update(controls=[]),
        lambda d: d["claims"][0]["controls"].append(copy.deepcopy(d["claims"][0]["controls"][0])),
        lambda d: d["claims"][0]["controls"][0].update(id=""),
        lambda d: d["claims"][0]["controls"][0].update(scope=""),
        lambda d: d["claims"][0]["controls"][0].update(limits=""),
        lambda d: d["claims"][0]["controls"][0].update(decision="accepted"),
        lambda d: d["claims"][0]["controls"][0].pop("scope"),
        lambda d: d["claims"][0]["controls"][0].update(extra=True),
        lambda d: d["claims"][0]["controls"][0]["evidence"].pop("inputs"),
        lambda d: d["claims"][0]["controls"][0]["evidence"].update(exclusions=[]),
        lambda d: d["claims"][0]["controls"][0]["evidence"].update(extra=[]),
        lambda d: d["claims"][0]["controls"][0]["evidence"]["inputs"].append(
            copy.deepcopy(d["claims"][0]["controls"][0]["evidence"]["inputs"][0])
        ),
    ],
)
def test_malformed_structure_is_rejected(change):
    data, sources = sample()
    change(data)
    with pytest.raises(ValueError):
        run(data, sources)


@pytest.mark.parametrize("name", ["", "/absolute", "../escape", "a/../b", "a//b", "./x", "a\\b", "a/./b"])
def test_unsafe_evidence_names_are_rejected(name):
    data, sources = sample()
    data["claims"][0]["controls"][0]["evidence"]["inputs"][0]["name"] = name
    with pytest.raises(ValueError):
        run(data, sources)


@pytest.mark.parametrize("bad", ["", "A" * 64, "0" * 63, "g" * 64, None])
def test_invalid_evidence_digest_is_rejected(bad):
    data, sources = sample()
    data["claims"][0]["controls"][0]["evidence"]["inputs"][0]["sha256"] = bad
    with pytest.raises(ValueError):
        run(data, sources)


@pytest.mark.parametrize("shared", ["name", "digest"])
def test_shared_calculation_and_independent_evidence_is_rejected(shared):
    data, sources = sample()
    evidence = data["claims"][0]["controls"][0]["evidence"]
    evidence["independent"][0]["name" if shared == "name" else "sha256"] = evidence["calculation"][0][
        "name" if shared == "name" else "sha256"
    ]
    with pytest.raises(ValueError):
        run(data, sources)


def test_duplicate_json_keys_are_rejected():
    data, sources = sample()
    raw = encoded(data).replace(b'"schema":"source412.review/1"', b'"schema":"source412.review/1","schema":"source412.review/1"', 1)
    with pytest.raises(ValueError):
        review(raw, expected_sha256=hashlib.sha256(raw).hexdigest(), digest=sources.get)


def test_duplicate_nested_keys_are_rejected():
    data, sources = sample()
    raw = encoded(data).replace(b'"decision":"supported"', b'"decision":"withheld","decision":"supported"', 1)
    with pytest.raises(ValueError):
        review(raw, expected_sha256=hashlib.sha256(raw).hexdigest(), digest=sources.get)


@pytest.mark.parametrize("raw", [b"", b"[]", b"null", b"\xff", b"{} trailing"])
def test_invalid_payload_is_rejected(raw):
    with pytest.raises(ValueError):
        review(raw, expected_sha256=hashlib.sha256(raw).hexdigest(), digest=lambda name: None)
