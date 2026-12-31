# Claim Review for the First Edition

Use `claim_review.review` after retaining the scientific review and its evidence
in private storage. Keep the review, artifact names, operational identifiers
and original observations outside the checkout. The checker has no network
or filesystem access of its own.

Supply the exact UTF-8 JSON bytes, a separately retained lowercase SHA-256
digest of those bytes, and a resolver that hashes named artifacts from one
stable, read-only snapshot. The resolver must confine names to its authorized
root, reject links and nonregular files, and read the current bytes. Never
return the expected digest from the register. A new call checks all required
names again. A caller that controls the expected digest or the resolver can
change what is checked.

The root object has schema `source412.review/1` and a `claims` array. Each
entry has an `id` and a nonempty `controls` array. Include M01 through M13,
then W01 through W07, exactly once and in order. Freeze the control roster
with the responsible reviewer before using it. Each control records a unique
ID within the claim, the precise calculation or proof scope, limitations,
a decision and four lists of evidence. A synthetic control follows.

```json
{
  "id": "coverage",
  "scope": "Count all eligible synthetic observations, including ties.",
  "limits": "The checker assumes the supplied station catalogue.",
  "decision": "withheld",
  "evidence": {
    "inputs": [{"name": "demo/source", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}],
    "exclusions": [{"name": "demo/omissions", "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}],
    "calculation": [{"name": "demo/computation", "sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"}],
    "independent": [{"name": "demo/repeat", "sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"}]
  }
}
```

Include the actual input roster or its verified manifest, exclusion and
missingness accounting, proof or computation records and a separate check.
For incomplete controls, retain the attempted comparison, the independent
diagnosis and the missing obligation in the limits. Use `withheld`. Two
different files alone cannot demonstrate independent reasoning. Review
source ownership, shared definitions, versions, claim coverage and proof
scope before recording `supported`.

The checker rejects malformed or unpinned registers. It permits at most
4 MiB, 64 controls per claim and 128 references per role. It reads each
distinct named artifact once per review. Missing or changed evidence yields
`blocked` with the affected control, role and name on every dependent claim.
Otherwise a withheld control keeps its claim withheld. A supported result
applies only to the stated scopes. No result grants study approval, certifies
historical inputs or authorizes publication.

From the repository root run the synthetic checks in the study environment.

```sh
"$ENV42/bin/python" -IB -m pytest -q -c /dev/null -p no:cacheprovider \
  --rootdir "$PWD" -o pythonpath="$PWD" research/source412/v42/checks_claim_review.py
```
