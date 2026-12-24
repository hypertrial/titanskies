# Replaying the Osaka Rainfall Calculations

The [impact study](rainfall-impact.md) reports five local Lean 4.35.0
kernel checks. The proof body below requires nine numerical inputs. The
repository excludes the observations and generated certificate. Live files
can change. A new download may produce different results.

## Prepare the Inputs

Use integer tenths of a millimetre throughout. Keep flags and timestamps
until after selection. Reject missing or duplicate required observations.
Record retrieval dates and hashes. Hashes identify bytes without establishing
who produced them.

- For `nominal : List (List Nat)`, use the [December 18 hourly archive](https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/archive/ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz).
  Select JAM00047772, September 2026, nominal precipitation, Source 412,
  `FM94_1`, WMO-47772. Group in printed date order with times ascending
  within each day. Keep the September 3 24:00 zero trace on its printed
  date for sums. Normalize it to midnight September 4 for time comparisons.
  Set `sepPositive` to the four positive amounts on September 27 in order
  and check their UTC hours are 16, 17, 19 and 20.
- Read `ssod` from [Osaka SSODv2](https://www.ncei.noaa.gov/oa/synoptic-summary-of-the-day/v2/access/by-year/2026/csv/SSOD_JAM00047772_2026.csv).
  Require 30 ordered dates and check each numeric measurement code against
  its report count. For `prior`, take populated September PRCP values
  before 2026 from the [monthly file](https://www.ncei.noaa.gov/data/global-summary-of-the-month/access/JAM00047772.csv).
  Check the September 2026 PRCP, EMXP, DYXP and DP1X against the study table.
- Build `jma : List (List Nat)` from the [Osaka hourly tables](https://www.data.jma.go.jp/stats/etrn/view/hourly_s1.php?prec_no=62&block_no=47772&year=2026&month=9&day=27&view=),
  September 1 through October 1 inclusive. Each list has hour-ending labels
  1–24 JST. Subtract nine hours to get UTC. Treat the no-rain symbol
  `--` as zero. Check local totals against the [daily table](https://www.data.jma.go.jp/stats/etrn/view/daily_s1.php?prec_no=62&block_no=47772&year=2026&month=9&day=&view=).
  Offsets 0, 8 and 9 give the civil day and the two UTC comparisons.
- Take `kagSep27` from [Kagoshima](https://www.data.jma.go.jp/stats/etrn/view/hourly_s1.php?prec_no=88&block_no=47827&year=2026&month=9&day=28&view=)
  for 00–23 UTC on September 27. Use both local dates. Similarly prepare
  `decKag` and `decOsaka` for December 7 UTC. Set `decReports` to Osaka's
  four nominal amounts at 05, 06, 16 and 19 UTC using the same hourly
  selection. Check SSODv2 and [daily PRCP](https://www.ncei.noaa.gov/pub/data/ghcn/daily/all/JAM00047772.dly)
  separately. All inputs except `nominal` and `jma` have type `List Nat`.

## Run the Checks

Save this block as `Osaka.lean` outside the checkout, replacing the indicated
comment with the nine definitions. Run `lean +leanprover/lean4:v4.35.0 Osaka.lean`.
The original run reported only `propext` for `localAndUTC` and `fourReports`
and no axioms for the other three theorems. Parsing, timestamp assignment,
station identity, quality flags and production lineage remain external.
The [paired study checks](../../../research_notes/source-412/README.md)
verify the larger sample separately.

```lean
import Lean
/- Osaka, Japan (JAM00047772), 2026. Every amount is an integer in tenths of mm.
   Hour labels are ending hours. Each of 31 JMA lists covers 01 through 24 JST
   from Sep 1 through Oct 1. December and Kagoshima slices use 00 to 23 UTC.
   Input extraction is external. Evidence provenance, station identity,
   meteorological interpretation, and external production processing are assumed. -/
namespace Osaka
set_option maxRecDepth 8192
set_option maxHeartbeats 4000000
-- Insert input definitions here.

def exceed (limit : Nat) (xs : List Nat) := (xs.filter (· ≥ limit)).length
def rank (amount : Nat) := 1 + (prior.filter (· > amount)).length
def peak (xs : List Nat) := xs.foldl max 0
def peakDates (xs : List Nat) :=
  (xs.zipIdx 1).filterMap fun (v,i) => if v = peak xs then some i else none

-- Rotate the day boundary by k hours, taking 30 successive 24-hour totals.
def days (k : Nat) : List Nat :=
  jma.zipWith (fun a b => (a.drop k).sum + (b.take k).sum) jma.tail

theorem published :
    nominal.map List.sum = ssod ∧ nominal.flatten.length = 560 ∧
    ssod.length = 30 ∧ ssod.sum = 13280 ∧ peak ssod = 3290 ∧ peakDates ssod = [27] ∧
    exceed 254 ssod = 9 ∧ exceed 500 ssod = 8 ∧ exceed 1000 ssod = 6 ∧
    prior.length = 33 ∧ rank ssod.sum = 1 ∧ rank 2440 = 5 := by decide +kernel

theorem localAndUTC :
    jma.length = 31 ∧ (jma.all fun x => x.length == 24) = true ∧
    (days 0).sum = 2440 ∧ (days 8).sum = 2440 ∧ (days 9).sum = 2440 ∧
    peak (days 0) = 590 ∧ peak (days 8) = 525 ∧ peak (days 9) = 520 ∧
    peakDates (days 8) = [8] ∧ peakDates (days 9) = [8] ∧
    (days 8)[26]? = some 190 ∧ (days 9)[26]? = some 190 ∧
    exceed 254 (days 0) = 3 ∧ exceed 254 (days 8) = 2 ∧ exceed 254 (days 9) = 2 := by decide +kernel

def offsets := List.range 25
theorem boundarySensitivity :
    (offsets.all fun k => (days k).length == 30 && (days k).sum == 2440) = true ∧
    peak (offsets.map fun k => peak (days k)) = 590 ∧
    peak (offsets.map fun k => exceed 254 (days k)) = 5 ∧
    peak (offsets.map fun k => exceed 500 (days k)) = 1 ∧
    peak (offsets.map fun k => exceed 1000 (days k)) = 0 := by decide +kernel

-- Preserve time slots, window lengths, overlaps, and the summation rule.
-- Change only four positive inputs. This is a sensitivity test.
def six (hours ends : List Nat) := ends.map fun h => ((hours.drop (h-5)).take 6).sum
def sepEnds := [16,17,19,20]
def localFour := six ((jma.flatten.drop (26*24+8)).take 24) sepEnds
def patched := ssod.set 26 localFour.sum

theorem fourReports :
    (nominal[26]?.map (fun xs => xs.filter (· > 0))) = some sepPositive ∧
    sepPositive = six kagSep27 sepEnds ∧ sepPositive.sum = 3290 ∧
    localFour = [10,5,20,50] ∧ localFour.sum = 85 ∧
    patched.sum = 10075 ∧ peak patched = 3055 ∧ peakDates patched = [4] ∧
    exceed 254 patched = 8 ∧ rank patched.sum = 1 := by decide +kernel

def decEnds := [5,6,16,19]
theorem december :
    decOsaka.length = 24 ∧ decKag.length = 24 ∧
    decReports = six decKag decEnds ∧ decReports.sum = 2000 ∧
    (six decOsaka decEnds).sum = 60 ∧ decOsaka.sum = 50 ∧
    (six decOsaka decEnds).sum < 500 ∧ decOsaka.sum < 500 ∧ 500 ≤ decReports.sum := by decide +kernel

#print axioms published
#print axioms localAndUTC
#print axioms boundarySensitivity
#print axioms fourReports
#print axioms december
end Osaka

```
