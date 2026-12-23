# When the minimum disagrees with every reading

A GOES-19 satellite file reported one usable fire power measurement of 65.222672 megawatts. Its mean and maximum matched that reading. Its reported minimum was zero.

We tested whether rounding or clipping could reconcile the numbers. Our checker looks for any set of pixel values that would fit all the reported statistics at once.

On a separate day chosen before opening the data, December 21, 2026, 274 scans had usable fire power measurements. All 274 reported a zero minimum even though every eligible reading was positive. Removing the minimum resolved every contradiction. Thirteen scans had no eligible readings, and one expected scan was missing.

These results depend on which pixels qualify. They tell us about the published statistics. They cannot establish whether a fire occurred.

# Where did Osaka’s rain come from?

A published climate record gave Osaka 1,328 mm of rain in September 2026. Japan’s station observations added up to 244 mm, even when we shifted the reporting window.

On September 27, four positive values in Osaka’s record matched overlapping six-hour measurements from Kagoshima. The published total was 329 mm. The local station recorded 19 mm.

We traced nearly 9.8 million precipitation fields. In 52,253 cases, a difference from the local archive coincided with a pattern in the order of the measurements. Another 113,041 matched a pattern but lacked a usable local comparison. These counts describe leads for investigation. The records alone cannot identify the precise software fault or establish a worldwide bias.

[Methods, evidence and limitations](README.md)
