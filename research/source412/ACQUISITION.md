# Reacquire the Source 412 Inputs

Use this private diagnostic for a **fresh** reconstruction of the December study.
Keep the [published replay](REPORT.md) and its historical environments unchanged.
Acquisition identifies bytes. It does not certify the completeness of a population,
the origin of a historical transfer or the cause of an observed discrepancy.

## Prepare a Private Root

Use Python 3.12 and the [research environment](STUDY.md#install-and-check-bettong).
Reserve disk, memory and elapsed time under the study supervisor first. Allow for
retained attempts, decompression, temporary data, spill and independent workspaces.
Start with a new canonical absolute directory owned by the operator with mode 0700,
outside all checkouts. Never use an existing investigation or its evidence as output.
Keep the root on a single volume and exclude other writers.

Set ROOT to that directory, LEDGER to the absolute path of the original
`Source412-v1/retrieval.csv` and ENV to the interpreter environment. From this directory run

```sh
umask 077
"$ENV/bin/python" -B acquire_sources.py --root "$ROOT" --ledger "$LEDGER" --workers 2
```

Use repeated `--source` filters to diagnose individual providers before the full run.
A successful filtered run covers just those rows. The ledger pin in bettong_inventory.py
identifies 492 inputs totaling 13,262,829,953 bytes. It covers the paper inventory.
Additional controls and historical comparisons need their own pinned sources.

Keep successful bytes private. The study layout uses `titanskies-data` and
`output/source412-impact/raw` under ROOT. Preserve the retrieval ledger, attempt records
and all discrepancies. Never edit expected hashes, rename a changed response into an
original or infer that missing weather coverage means no match. For GDAS, retain the
missing September 1 cycle and distinguish new collection times from the original history.

## Review a Changed Edition

An annual station file may grow after capture. Compare the September Osaka records
against the exact dated global archive and the independently recorded digest for that
month. Verify occurrence counts, order, station, dates, flags and exact values.
A successful month comparison leaves the whole file mismatch intact. Require separate
independent evidence and an explicit scope decision before using a replacement.
The existing 4.1 inventory validator still requires all original files byte for byte.

### Latvian Observation Weeks

Keep the fresh root and the historical comparison material separate. Set HISTORICAL
to the directory containing the original `lv-*.json` files or to the original
`Station-evidence.zip` produced by the station study. The comparator reads only
the required historical weeks, using `evidence/lv-*.json` inside the ZIP.
It writes no files there. Keep its JSON output private.

```sh
"$ENV/bin/python" -B latvia_equivalence.py "$HISTORICAL" "$ROOT" "$LEDGER"
```

Check all 39 weeks. For each changed response require a historical reference
matching the ledger's byte length and digest. Compare the echoed SQL, response
schema, ordered station, UTC clock label, parameter, exact value and missingness.
Only the provider's row ID and full-text index can be ignored in a record.
A field-level match leaves the whole-file discrepancy intact. A missing reference,
an unexplained difference or a malformed input blocks the check. Neither a repeat
download of today's data nor agreement of published flags establishes historical
equivalence. Require a separate independent check before accepting a substitution.

## Research Provider Register

These hosts apply only to the private research command. They do not extend the fire
ingest allowlist. Use the fixed HTTPS locators and exact byte ranges from the approved
ledger. No credentials are needed. Retain the component notices in the
[Source 412 supplement](https://doi.org/10.5281/zenodo.25607764), including provider
credits, changes and disclaimers. The repository license does not relicense upstream data.

| Host | Material and attribution |
| --- | --- |
| noaa-ghcnh-pds.s3.amazonaws.com | NOAA GHCNh v1.1.0, hourly archive and station catalogue. Preserve the edition and NOAA CC0 notice. |
| www.ncei.noaa.gov | NOAA SSODv2, global archive and annual Osaka CSV. Preserve the NOAA CC0 notice. |
| data.gdex.ucar.edu | NCEP ADP Global Surface Observational Weather Data via NSF NCAR GDEX d461000. Retain the dataset credit, CC BY 4.0, DOI and description of changes. |
| data.gov.lv | Latvian Environment, Geology and Meteorology Centre catalogue and observations. Preserve the CC0 source record and exact query windows. |
| www.data.jma.go.jp | Japan Meteorological Agency hourly observations. Preserve the source and Public Data License 1.0 terms and exceptions. |
| noaa-gfs-bdp-pds.s3.amazonaws.com | NOAA GFS forecast messages. Credit NOAA and identify transformations without implying endorsement. |
| storage.googleapis.com | ECMWF open data IFS forecast messages only. Retain the ECMWF copyright notice, CC BY 4.0 attribution, changes and disclaimer. |

## Resume and Check the Limits

The command accepts one through four workers. A single root limits payloads to
18,000,000,000 bytes cumulatively and reserves at least 25,000,000,000 bytes
free before a request. The supervisor must also bound all roots together, including
unsuccessful downloads, receipts and scratch space. A failed transfer can use the
entire remaining allowance. Recheck outstanding reservations before resuming.
Never reset the budget file to make a run pass.

The GHCNh hourly archive uses 64 MiB ranges with a shorter final range. Each
response must report HTTP 206 with the exact endpoints and full object length.
On restart, the command rechecks each completed part and its receipt. It charges
unfinished reservations in full and requests missing parts. A part without its
receipt blocks reuse. Only the complete assembly with the ledger digest can
become a verified archive. Keep the parts and their receipts. Budget disk for both
the parts and a second copy of the archive during assembly, plus failed attempts.
Each transfer reserves its maximum payload plus one byte for the oversize probe
before making a request. The transfer limit charges all payload bytes read, including
the probe and bytes lost to a failed write. Receipts describe the bytes retained.
If a read fails without reporting its consumed bytes, the full requested chunk is
charged conservatively. This includes nested chunked-read errors whose partial
response omits the last chunk. A standalone partial is charged exactly.
An interrupted reservation is charged in full on restart. The limit excludes local
assembly. An interrupted older whole-file transfer has no validated part receipts.

Use a trusted current CA bundle when the interpreter lacks an issuer. For example,
set SSL_CERT_FILE to the absolute path printed by the locked root project's
`.venv/bin/python -m certifi`. Keep certificate verification enabled.

Each completed attempt writes a private JSON receipt under `attempts`. A changed
response stays there as a separate partial file. A nonzero exit means at least one
selected file lacks a verified acquisition. Inspect individual statuses. A restart
rechecks existing bytes and their matching acquisition receipt. An interrupted
reservation is charged conservatively. If a final file lacks a committed receipt,
preserve the orphan and its journal and reacquire into a new authorized root within
the remaining budget. Never generate a receipt for the unverified copy.

To check the Osaka exception, use the verified global archive, the quarantined
annual CSV named by its receipt and the published evidence file
`osaka/reported.csv` in that order.

```sh
"$ENV/bin/python" -B osaka_equivalence.py "$GLOBAL" "$ANNUAL" "$REPORTED"
```

This checks all 30 ordered records. It leaves independent review pending.
