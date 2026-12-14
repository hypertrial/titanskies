# GOES-19 FDCC cadence spot checks

Public S3 ListObjectsV2 metadata, fetched 13 December 2026, shows 12 objects in each of two selected UTC hours. Each listing reports `IsTruncated=false`. No NetCDF satellite data was downloaded. Object keys contain scan start (`s`), scan end (`e`), and creation (`c`) timestamps with tenths of a second.

| Hour and reproducible public listing | Count | Consecutive start intervals | Scan end minus start | Object LastModified minus scan end |
|---|---:|---:|---:|---:|
| [19 July 2025, 18 UTC](https://noaa-goes19.s3.amazonaws.com/?list-type=2&prefix=ABI-L2-FDCC%2F2025%2F200%2F18%2F) | 12 | 5 minutes | 2 minutes 37.3 seconds | 28.6–46.6 seconds |
| [30 May 2026, 18 UTC](https://noaa-goes19.s3.amazonaws.com/?list-type=2&prefix=ABI-L2-FDCC%2F2026%2F150%2F18%2F) | 12 | 5 minutes | 2 minutes 37.3 seconds | 30.2–51.2 seconds |

Concrete 2025 example: key `ABI-L2-FDCC/2025/200/18/OR_ABI-L2-FDCC-M6_G19_s20252001801181_e20252001803554_c20252001804160.nc` encodes scan start `2025-07-19T18:01:18.1Z`, end `18:03:55.4Z`, creation `18:04:16.0Z`, and S3 metadata reports LastModified `18:04:32Z`, a 36.6-second gap from scan end. The next scan starts at `18:06:18.1Z`. These spot checks support a five-minute GOES-19 FDCC scan cadence in the sampled hours, despite the Google Earth Engine catalog's ten-minute listing. They do not prove the Earth Engine collection's sampling behavior, the distribution of latency, service continuity, pixel observation time, or any SLA. LastModified is not a measurement of when a downstream user actually retrieved or published an object, and object replacement/reprocessing can alter historical metadata. Polling, network, ingest and publication add delays. Scan start and end bound a sector scan, and are not the exact time at which every pixel was viewed.
