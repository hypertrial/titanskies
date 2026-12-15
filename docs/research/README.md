# Local Satellite Research

Run from the public checkout with Python 3.12 and `uv sync --frozen --all-extras`. Use `uv run --extra research python scripts/research.py doctor` to inspect local capacity. No hosted configuration or credentials are required. Keep the research cache, reports, and all live evidence out of Git.

## Protocol

Freeze the protocol before looking at new outcomes. The replication study imports the four original local survey manifests from `.cache/fire/local-survey`. The manifests identify prior observations even when a revision has changed. The input files and generated data remain local. The general archive tools can be used independently of the pilot.

May 21, 2025 is a hypothesis selected from discovery files. Use the [corrected rollout announcement](https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1515.html) and [outage notice](https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1818.html). Compare the rate of impossible reported zero power minima, among nonempty count-reconciled eligible observations with independent checks, before and after each satellite's scheduled cutoff. Keep discovery observations and unresolved counts separate. Test for strict positivity across every valid power pixel allowing for rounding and clipping. Report both observed acquisition brackets and any gaps. The schedule cannot establish a root cause. Internal agreement cannot confirm fires.

## Sources

Use only NOAA's [public archive](https://registry.opendata.aws/noaa-goes/) and the [ABI Level 2 product guide](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf). The research source registry in `research/protocol.py` permits noaa-goes16, noaa-goes17, noaa-goes18 and noaa-goes19 on s3.amazonaws.com, over HTTPS, with no credentials. Reviewed December 15, 2026. Attribute NOAA, U.S. government work, no endorsement implied. Store unchanged source bytes. All derived comparisons, classification decisions and figures are TitanSkies research. Operational dates conservatively exclude handover days. Use [NOAA platform status](https://www.ospo.noaa.gov/operations/goes/status.html) and notices when updating them.
