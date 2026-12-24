# Source 412 Rainfall Study

[Forecast scores and the September 6 event](../../docs/research/source412/forecast-verification.md) · [Downstream evidence](../../docs/research/source412/downstream-evidence.md) · [Lean checks](../../docs/research/source412/forecast-proof.md)

[Published rainfall impacts and downstream tests](../../docs/research/source412/rainfall-impact.md) · [Osaka Lean proof and replay](../../docs/research/source412/osaka-proof.md)

The [report](REPORT.md) compares NOAA’s Synoptic Summary of the Day with hourly amounts decoded for the same station and UTC date. Source 412 is a source identifier in the Global Historical Climatology Network hourly archive. In the selected sample, the daily product exceeded or reached 50 mm on 280 more station-days than the comparison series. Only 2.68% of candidate station-days qualified. The [scientific appendix](APPENDIX.md) explains why this cannot establish worldwide bias or identify a production defect.

## Offline Checks

From this directory, use Python 3.10 or later with assertions enabled, Lean 4 and Z3.

```sh
python3 -B verify.py
python3 -B proof/enumerate.py
lean proof/Witness.lean
lean proof/Contrasts.lean
z3 proof/witness.smt2
z3 proof/contrasts.smt2
```

The first command checks denominators, counts and rounded rates. Enumeration tests integer strides 1–20, offsets −100 to 100 and widths 1–50. The Lean and SMT files test the equations and arithmetic bounds. For each witness group the model is satisfiable and excluding the proposed solution makes it unsatisfiable. These checks assume the supplied observations.

## Analysis Sources and Input Requirements

This is a source snapshot. It excludes observations, databases, archive manifests, intermediate tables and test bulletins. References to those records in the appendix describe the original study. Full independent regeneration requires matching source versions. Run data-processing scripts only in a disposable copy outside the checkout. They write intermediate files and some historical retrieval scripts download large archives.

* The Python reader in `pilot-b` and compiled decoder in `decode` use the matching BUFR dictionary, archived daily messages and reference projections. Replay expects synthetic test inputs under `fixtures`. The field scanner and ledger in `fields` separate precipitation periods.
* The DuckDB scripts in `analysis` expect sibling databases `../radius/radius.db` and `../japan-20261221/global/scan.db`. With those inputs and the referenced extracts, create a local `tmp` directory, run `bash analysis/run.sh`, then apply extend, trace, union and robustness SQL in that order to `analysis/data.db`. Run `python3 -B analysis/stats.py` with NumPy for weighting and resampling. The separate reconstruction is in `replication`.
* With the original derived table, run `python3 -B verify.py /path/to/extended.csv`. This retallies the complete station-days using station, dy, complete, pub10 and ref_all. Amounts are integer tenths of a millimetre. This checks the published table conditional on eligibility.
* Controls, satellite comparisons and the Norfolk case use separate reference files. The history and vintage scripts compare archived releases from the [GHCNh archive](https://noaa-ghcnh-pds.s3.amazonaws.com/?list-type=2&prefix=hourly/archive/). The study covers available 2026 records through the December 18 hourly release.
