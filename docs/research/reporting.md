# Local Research Reports

`research.reporting.report` queries one selected study and produces an offline HTML table and CSV. Counts describe individual checks and include inconclusive outcomes. The table displays up to 200 matching rows, and the CSV contains the complete selection. The report is descriptive and does not infer fire occurrence.

The temporal helpers count outcomes by UTC day and detect gaps on an explicitly supplied time grid. A timestamp can only establish a missing slot when it has been aligned to the supplied cadence beforehand. Transition brackets are exploratory, and cannot identify a cause or establish the first occurrence outside the provided sample.

Spatial matching uses good-quality pixel centres and a greedy distance-first one-to-one pairing. It does not calculate pixel footprints or common coverage, so unmatched points and numeric differences are exploratory, not contradictions. Inputs must be from comparable observations with geographic coordinates and timezone-aware times.

Run `python scripts/research.py finalize may-2025` after making a snapshot to recheck archived evidence, generate the full analysis and render the report. The May headline excludes discovery cases, separates sectors, and describes only nonempty power minima with a conclusive comparison. The comparison uses half-open scan-start intervals. Its denominator excludes all other outcomes. The before and after totals retain the cutoff day. Day-block bootstrap intervals omit that split UTC day, report the exclusion and are exploratory. Nearby acquisitions may be dependent even across days. A gap around a deployment prevents inferring an exact onset.

The search preview shows up to 200 matches from the first 10,000 checks. Linked pages contain the complete set in groups of 2,000. Counts, residuals and daily figures use the full selection. The centre map uses up to 10,000 points for context. Separate [paired comparisons](pairing.md) screen quality and viewing geometry on original grids. The May report selects up to 20 pairs per sector per side from the adjacent day, a descriptive sample. Raw files, reports and evidence remain local.
