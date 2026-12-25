# TitanSkies product contract

TitanSkies continuously verifies satellite fire observation files for internal mathematical consistency. Its primary question is whether the summary statistics published in a file can agree with the measurements contained in that same file. It does not forecast smoke, classify real-world fires, issue alerts, or provide medical advice.

The polling worker publishes a `fire/v2` index at ten minutes past the hour. Its first page contains up to 12 observations. Older scans are available by UTC day, up to 576 scans or 400 MiB of scan assets. A compact overview supplies the headline and both charts. A 90-minute gap from the latest scan makes the publication stale. A budget pause keeps the last publication available.

The publication overview highlights the newest example of the most frequent individual mismatch over the 48 hours ending at the latest observation, with its frequency among conclusive comparisons of that statistic and an accounting of excluded scans. When there is no such mismatch, the overview summarizes the available results and coverage. Each scan's evidence shows the calculation and usable readings for the example, then the measurement checks, verification records and source.

Scan history distinguishes numerical contradictions from statistics reported without eligible readings. Readers can inspect measurements, eligibility, geography and source records for the selected scan through the published assets.

The local `fire/v1` publication contract (`shared/fire-contract-v1.json`) uses immutable scan assets, evidence and manifests under `fire/`. The worker updates `fire/latest.json` atomically. The interpretation policy is versioned separately. Under `fire-interpretation-v2`, each scan compares reported and independently recomputed counts, minima, means and maxima for temperature, area and radiative power. Unavailable statistics are distinguished from numerical zero. A publication that still uses a different interpretation is flagged.

The first verification layer tests properties of the minimum reducer, including a deliberately broken control that must produce counterexamples. The second checks whether the available statistics could come from the decoded pixels, allowing for rounding and clipping. SAT means the checked claims are compatible under the stated assumptions. UNSAT means they contradict those assumptions. UNKNOWN, TIMEOUT and ERROR are distinct inconclusive outcomes. A count mismatch leaves the arithmetic UNKNOWN.

Each validation failure and each non-SAT verification has a JSON evidence record with a SHA-256 digest. Arithmetic checks include replayable SMT-LIB. When no comparison was possible, replay verifies the digest and leaves the outcome inconclusive.

The canonical deployment is the polling `fire-ingest` worker (Docker Compose service or the hourly Vercel cron handler in `api/fire.py`) publishing to a persistent publication volume or Blob store that readers mount read-only. A failed ingest or corrupt input never replaces the last healthy publication; a successfully identified contradiction is a successful audit.
