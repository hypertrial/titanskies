# TitanSkies product contract

TitanSkies continuously verifies satellite fire observation files for internal mathematical consistency. Its primary question is whether the summary statistics published in a file can agree with the measurements contained in that same file. It does not forecast smoke, classify real-world fires, issue alerts, or provide medical advice.

The hosted dashboard publishes a `fire/v2` index at ten minutes past the hour. Its first page contains up to 12 observations. Older scans are available by UTC day, up to 576 scans or 400 MiB of scan assets. A compact overview supplies the headline and both charts. A 90-minute gap from the latest scan triggers a stale warning. A budget pause keeps the last publication available.

The headline counts scans with the most frequent specific mismatch among scans that could be compared for that statistic. It covers the 48 hours ending at the latest observation. The paired plot opens on the newest two hours. Choosing an earlier interval leaves the headline unchanged. The history shows outcomes for fire power, temperature and area, including mixed hours and gaps. Each scan opens with its discrepancies first. Readers can expand the statistics, inspect pixel eligibility on a map or in a table, and retrieve the source and evidence.

The local `fire/v1` publication contract (`shared/fire-contract-v1.json`) uses immutable scan assets, evidence and manifests under `fire/`. The worker updates `fire/latest.json` atomically. The interpretation policy is versioned separately. Under `fire-interpretation-v2`, each scan compares reported and independently recomputed counts, minima, means and maxima for temperature, area and radiative power. The dashboard distinguishes unavailable statistics from numerical zero. It flags a publication that still uses a different interpretation.

The first verification layer tests properties of the minimum reducer, including a deliberately broken control that must produce counterexamples. The second checks whether the available statistics could come from the decoded pixels, allowing for rounding and clipping. SAT means the checked claims are compatible under the stated assumptions. UNSAT means they contradict those assumptions. UNKNOWN, TIMEOUT and ERROR are distinct inconclusive outcomes. A count mismatch leaves the arithmetic UNKNOWN.

Each validation failure and each non-SAT verification has a JSON evidence record with a SHA-256 digest. Arithmetic checks include replayable SMT-LIB. When no comparison was possible, replay verifies the digest and leaves the outcome inconclusive.

The canonical deployment is Docker Compose: a read-only web viewer and a polling `fire-ingest` worker sharing a persistent publication volume. The hosted viewer uses the same read-only Blob path as before, with ingestion remaining a separately configured writer. A failed ingest or corrupt input never replaces the last healthy publication; a successfully identified contradiction is a successful audit.

Legacy rollback: the former v8 smoke/AQI product (37-hour outlook, eight providers) remains in-tree as isolated ingest and contract code behind the Compose `legacy` profile. Its user interface was removed in the Phase 8 cutover; restoring it means reverting that change or redeploying the prior image. The v8 publication namespace and invariants are unchanged.
