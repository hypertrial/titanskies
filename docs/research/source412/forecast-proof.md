# Replaying the Forecast and Downstream Checks

[Forecast results](forecast-verification.md) · [Downstream evidence](downstream-evidence.md) · [Monthly Osaka proof](osaka-proof.md)

The first Lean block runs by itself. It checks the reported arithmetic with no downloads. The second block checks the daily calculations after you supply the eight ordered series. The repository keeps raw observations, local run outputs and generated certificates out of Git.

## What the Four Local Certificates Establish

| Local check | Lean verifies | External to the proof |
|---|---|---|
| [Osaka](osaka-proof.md) | Monthly totals, ranks, boundaries, four-term substitution and December comparison | Source selection, clock interpretation and file identity |
| Forecast | Eight lengths, absolute loss sums, rankings, every single-day deletion, squared error order, processed forecast signs, limited substitutions and event counts | Forecast issue time, GRIB decoding, pairing and station coordinates |
| Impact | September 6 list lengths, sums and classifications, two sets of prepared amounts and six wider loss comparisons | Which entries qualified, membership of the subset, station identity and aggregation of wider losses |
| Thresholds | Three contingency totals and differences at 50 mm | Inclusion, flags and signature classification |

All four ran with Lean 4.35.0. An independent replay checked the 30 Osaka dates, wider matched rows and September 6 subset against source material. Duplicate keys, negative reference values and unknown stations were rejected in each forecast panel. None of these checks proves historical reliance, physical rainfall or the correctness of a production decoder.

## Check the Published Arithmetic

Save the block as `Summary.lean` outside the checkout and run
`lean +leanprover/lean4:v4.35.0 Summary.lean`. This compact proof uses supplied aggregates. Absolute losses are in thousandths of a millimetre. A common positive denominator preserves their order. The event pairs encode (forecast reaches 50 mm, reference reaches 50 mm). The two sums on September 27 cover overlapping periods.

```lean
import Lean

namespace RainfallSummary

theorem september :
    (1255562 : Nat) < 1291380 ∧ (299562 : Nat) > 274190 ∧
    1255562 - 299562 = 956000 ∧ 1291380 - 274190 = 1017190 := by
  decide +kernel

def event (f r : Nat) : Bool × Bool := (decide (f ≥ 50000), decide (r ≥ 50000))

theorem septemberSix :
    (39500 : Nat) + 75500 = 115000 ∧
    ([66250, 76653].all fun f =>
      event f 115000 == (true, true) &&
      event f 39500 == (true, false) &&
      event f 0 == (true, false)) = true := by
  decide +kernel

theorem prepared :
    (1000 : Nat) + 500 + 2000 + 5000 = 8500 ∧
    (101500 : Nat) + 101500 + 78500 + 47500 = 329000 := by
  decide +kernel

-- GFS vs IFS, in order SSOD, hourly 01–24, hourly 00–23.
theorem wider :
    (107771569 : Nat) < 110604115 ∧ (45718611 : Nat) < 46469891 ∧
    (45435327 : Nat) < 46385071 := by decide +kernel

theorem signature :
    (40939008 : Nat) > 40611160 ∧ (3840364 : Nat) < 4080640 ∧
    (3874264 : Nat) < 4104234 := by decide +kernel

-- SSOD only + hourly only + both + neither.
theorem crossings :
    (343 : Nat) + 63 + 13 + 21210 = 21629 ∧ 343 - 63 = 280 ∧
    343 + 13 = 356 ∧ 63 + 13 = 76 ∧
    338 + 63 + 11 + 20970 = 21382 ∧ 338 - 63 = 275 ∧
    101 + 61 + 11 + 19891 = 20064 ∧ 101 - 61 = 40 := by
  decide +kernel

end RainfallSummary
```

## Study Order

The local pilot record dated December 24, 2026 at 09:27:59 UTC selected all September Osaka dates, complete paired December Osaka dates, Shizuoka June 2 and Tokyo September 3. It fixed the primary absolute error change, two models, nearest cell, cycle, time windows, rounding and secondary metrics. The 09:31:38 UTC amendment extended the comparison to complete archived pairs before wider extraction. The two local SHA-256 digests were `60693de2af9b3e575d5e097540b91437657753b89aaabb2db0e3c694892d1fa9` and `b1f12e1a8aa1c73f9670da72a5ab253ac58185d11d5eee49913a68069c0607f2` respectively. These identify local documents only. They cannot independently establish timing or blinding. The study did not establish 30 independent storm blocks across five regions with validated gauges.

## Prepare the Daily Series

Use one ordered entry per September date in 2026. All eight definitions have the form `def gfs : List Nat := [...]`. Use integer **thousandths** of a millimetre here. Multiply tenths from the Osaka proof by 100. Reject gaps and duplicate station-date keys before making lists. A length check alone cannot detect a wrong order.

1. Prepare `ssod`, `ref` and `alt` via the [Osaka inputs](osaka-proof.md#prepare-the-inputs). Use SSODv2, JMA 01–24 UTC and JMA 00–23 UTC respectively. For `matched6h`, replace every strictly matched contribution by the named Osaka six-hour amount using the [station rule](forecast-verification.md#how-much-is-traceable-to-station-assignment). Sum on the original printed dates. Keep overlapping endpoints and replace qualifying zeros too. Check that all 560 original contributions reproduce the 30 SSOD totals before substitution.
2. For `gfs` and `ifs`, use the previous day's 00 UTC initialization D in YYYYMMDD and leads H of 24 and 48. The NOAA object is `https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.D/00/atmos/gfs.t00z.pgrb2.0p25.f0H`. In its `.idx`, select the surface APCP accumulation from zero to one or two days. Read until the next message offset. For ECMWF use `https://storage.googleapis.com/ecmwf-open-data/D/00z/ifs/0p25/oper/D000000-Hh-oper-fc.grib2` and the companion `.index` replacing `.grib2`. Select the unique `tp` offset and length. Replace the D and H placeholders only. Preserve original response dates and message hashes.
3. Decode a single message per endpoint. Check the centre, cycle, zero start, lead, accumulation type, no missing values, 1440 by 721 regular grid, 0.25° spacing and archive modification before the target UTC date. Extract 34.75° N, 135.50° E using the file's longitude origin. Difference +48 minus +24 in mm using the [specified conversions](forecast-verification.md#design-and-sources). Round once to 0.001 mm, ties to even. Exclude negative differences from both models together. The combined extraction used 732 messages across 183 target dates.
4. For `api_gfs` and `api_ifs`, request the [Open-Meteo Single Runs API](https://open-meteo.com/en/docs/single-runs-api) at 34.6833, 135.5167 with the same initialization, nearest cell, UTC, hourly precipitation and models `gfs_global,ecmwf_ifs025`. Verify cell coordinates and sum target hour endings 01 through the following 00 inclusive. Keep these processed estimates separate from the raw forecast fields.

Derived comparisons use NOAA GFS, [ECMWF open data](https://www.ecmwf.int/en/forecasts/datasets/open-data) and [Open-Meteo](https://open-meteo.com/) with the transformations above. Retain [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) attribution for ECMWF and Open-Meteo. Archive contents can change.

## Check the Daily Calculations

Insert the eight definitions at the comment. Save as `Forecast.lean` and run
`lean +leanprover/lean4:v4.35.0 Forecast.lean`. Index 26 is September 27. Contingencies list hits, false alarms, misses and correct negatives. The squared loss comparison establishes RMSE order because both models have the same sample size and square root is increasing.

```lean
import Lean
-- Inputs in thousandths of a millimetre. Only the arithmetic is certified.
namespace September
set_option maxRecDepth 8192
set_option maxHeartbeats 4000000
-- Insert eight definitions here.

def distance (a b : Nat) := (a-b)+(b-a)
def err (a b : List Nat) := (a.zipWith distance b).sum
def sq (a b : List Nat) := (a.zipWith (fun x y => (distance x y)^2) b).sum
def wins (a b obs : List Nat) := decide (err a obs < err b obs)
def leaveOut (a b obs : List Nat) := (List.range 30).all fun i =>
  wins (a.eraseIdx i) (b.eraseIdx i) (obs.eraseIdx i)
def contingency (f o : List Nat) :=
  let pairs := f.zip o
  let n := fun (a b : Bool) => (pairs.filter fun (x,y) => (decide (x ≥ 50000) == a) && (decide (y ≥ 50000) == b)).length
  (n true true, n true false, n false true, n false false)
theorem coverage : ([ssod,ref,alt,gfs,ifs,api_gfs,api_ifs,matched6h].all fun x => x.length == 30) = true := by decide +kernel
theorem totals :
  err gfs ssod = 1255562 ∧ err ifs ssod = 1291380 ∧
  err gfs ref = 299562 ∧ err ifs ref = 274190 ∧
  wins gfs ifs ssod = true ∧ wins ifs gfs ref = true ∧ wins ifs gfs alt = true := by decide +kernel
theorem deleteOne :
  leaveOut gfs ifs ssod = true ∧ leaveOut ifs gfs ref = true ∧ leaveOut ifs gfs alt = false := by decide +kernel
theorem metric :
  sq ifs ssod < sq gfs ssod ∧ sq gfs ref < sq ifs ref := by decide +kernel
theorem archive :
  wins api_gfs api_ifs ssod = true ∧ wins api_ifs api_gfs ref = true := by decide +kernel
theorem limitedInterventions :
  wins gfs ifs (ssod.set 26 8500) = true ∧ wins gfs ifs matched6h = true := by decide +kernel
theorem events :
  contingency gfs ssod = (1,0,7,22) ∧ contingency gfs ref = (0,1,1,28) ∧
  contingency ifs ssod = (1,1,7,21) ∧ contingency ifs ref = (0,2,1,27) := by decide +kernel
#print axioms totals
#print axioms deleteOne
#print axioms metric
#print axioms events
end September

```
