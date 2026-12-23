# Historical Latvian BUFR and GHCNh Source 412

## What the archive establishes

Iowa State's [Meteorology Archive](https://mtarchive.geol.iastate.edu/) retains hourly IS containers. Inside them we recovered the original WMO heading and binary BUFR collective for Latvia (UMRR). This closes the time gap in the [initial investigation](sigma.md) for a limited historical sample. It does not establish that NOAA ingested these identical bytes.

We first sought December 18 at 01 UTC, April 1 at 16 UTC, December 19 at 19 UTC and December 20 at 01 UTC. The April request returned HTTP 403. The December 18 bulletin has no matching Source 412 fields in either release. December 20 falls after publication coverage. Its BUFR payload is byte-identical to a frame already recovered from WIS2. We then selected the last eligible hour for each of the three bulletin families in the December 18 edition using the historical roster, before decoding their original transmissions. This is retrospective, with deliberate selection for coverage. It is not a prospective test of the 728 later predictions.

| Original UTC container | UMRR heading | Earliest tested edition with matches |
|---|---|---|
| [December 16 06](https://mtarchive.geol.iastate.edu/2026/12/16/bufr/IS/IS_2026121606.bufr) | ISMD11 | December 18 |
| [December 16 15](https://mtarchive.geol.iastate.edu/2026/12/16/bufr/IS/IS_2026121615.bufr) | ISID11 | December 18 |
| [December 16 19](https://mtarchive.geol.iastate.edu/2026/12/16/bufr/IS/IS_2026121619.bufr) | ISND11 | December 18 |
| [December 19 19](https://mtarchive.geol.iastate.edu/2026/12/19/bufr/IS/IS_2026121919.bufr) | ISND11 | December 21 |

Across the four distinct hours all **100 available station triples** reproduce exactly. At position 2k−1 the 52 published triples equal the primary of subset k. At position 2k the 48 available triples equal the transformed code-9 block of subset k. None of the 48 equal any primary triple in that bulletin. In 44 cases only one station's statistic triple fits. In four cases two stations tie. Position 22 (26421) has no eligible published triple in any hour. There were 104 roster slots. We counted the December 16 observations once although both releases reproduce all 75 triples.

Lean accepted 156 identity and time checks across six messages, plus 91 primary and 84 statistic checks including repeated releases. The final replay used complete hourly containers and verified the extracted frames against their hashes. See the [frozen manifest](overlap-inputs.txt).

For a concrete example, at 19 UTC on December 19 the first subset, Rīga LU (26422), gives 3.9 °C, 3.9 m/s and 161°. After a −10 minute period and [WMO first-order statistics code 9](https://codes.wmo.int/bufr4/codeflag/_0-08-023), it gives 273.16 K, 0.5 m/s and 5°. The second subset, Ainaži (26229), has primary measurements of 3.4 °C, 5.0 m/s and 156°. GHCNh station LGM00026229 in the December 21 release, line 5164, reports **0.01 °C, 0.5 m/s and 5°**, all FM94_1, Source 412, WMO-26229. The full triple matches exactly one statistic subset and no primary subset in that message. The BUFR frame starts at byte 1,007,070 (zero based). Its SHA-256 is `62f7b77d14885d3b4d0ff3e2643d979b8af7f4cf7996bb556ae292c6e6125ce2`.

The numerical operation treats the temperature code as an absolute temperature and subtracts 273.15. A standard deviation is invariant under translation. The raw code and its statistical label are observable. The upstream offset convention and correctness of the underlying sample calculations remain unknown.

## Larger historical comparison

We requested [IEM processed WMO surface observations](https://mesonet.agron.iastate.edu/request/wmo_bufr_srf.php) for all 26 roster stations for April through December 23. Iowa's catalogue uses 0-643-0- followed by the last three digits here. We checked names and coordinates. Each calendar month owns its start, removing overlap at inclusive endpoints. Require unique station-minute values and convert Fahrenheit and knots to the original hundredth-degree and tenth-m/s grids with at most 0.001 grid step representation error. Compare exactly on all three values.

| December 21 edition, eligible even positions | Matched donor | Different | Unresolved |
|---|---:|---:|---:|
| Hours not divisible by three | 42,713 | 0 | 140 |
| Hours divisible by three | 9,543 | 5,654 | 42 |
| Total | 52,256 | 5,654 | 182 |

The three-hour split was discovered after examining discrepancies. On the 57,176 comparisons with both named and donor values available, the predicted donor matched 51,566 times and the named station matched 54 times. The December 18 edition gave 51,705 matches, 5,605 disagreements and 182 unresolved, largely overlapping. An IEM match does not establish an original code-9 label. For example, IEM disagrees on five of twelve even cases at 15 UTC December 16 and four at 06 UTC, despite exact agreement of the original statistical fields with GHCNh. The cause of the IEM differences is open. Do not treat the processed archive as a lossless original or an independent sensor network.

## Search and limits

The US/UK and Japan WIS2 public S3 object and version listings offered no UMRR overlap for the three families. The earliest recovered frame there was December 20. The DWD international synoptic directory and NOAA international binary feed exposed more recent rolling data. Public directory checks at the DWD, China, Korea and Saudi WIS2 services did not yield historical UMRR objects. The Latvian open-data catalogue returned no BUFR dataset for the literal BUFR search. NCEP's retained primary projection lacks this block. These checks do not prove absence elsewhere.

Iowa State advertised a storage outage during the search. April through September midmonth IS directory probes returned 403, while October through December probes returned listings. Registry access and retention can change. We limited follow-up downloads to a small sample with a two-minute interval. Thousands of remaining hours have no direct raw verification here. We did not contact data providers or schedule future collection.

## Replay

Use the original station archives, [sigma study directory](sigma.md) and Lean toolchain. Generated observations and certificates stay outside Git. Set S to the local sigma412 directory. For an existing hunt directory use the saved inputs and a fresh output directory. For a fresh replay first extract the 26 Latvian station files per edition using the following commands. The source collector reuses existing files. Compare the manifest against the frozen digests before treating new downloads as a replication.

```sh
set -eu
D=../titanskies-data
S=$D/sigma412
H=$S/hunt
O=$S/replay-overlap
P=.venv/bin/python
mkdir -p "$H/18" "$H/21"
tar -xzf "$D/observations-20261221/stations/ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz" -C "$H/18" './GHCNh_LG*_2026.psv'
tar -xzf "$D/verified/ghcnh-20261221.tar.gz" -C "$H/21" './GHCNh_LG*_2026.psv'
$P -m research.station.sigma_sources "$H" > "$S/replay-inputs.txt"
make lean-test
$P -m research.station.sigma_overlap "$H" "$O"
(cd lean && lake env lean "../$O/Proof.lean")
$P -m research.station.sigma_bridge "$S" "$O"
```

The [compiled Lean decoder](../../../lean/Sigma412.lean) checks fixed layout, roster, time, window and labels against ecCodes. The [kernel witnesses](../../../lean/SigmaOverlap.lean) check integer bit slices for IDs, times, parity, donor and values against supplied published thousandths. Each match has a file and line in pairs.csv. The certificate checks matching cases only. Python supplies the slices, file associations and published values, counts cases and enumerates competitors. Archive completeness, provenance, table semantics and NOAA production behavior are outside the proof.
