"""NOAA full-disk aerosol and precipitation fields."""

PRODUCTS = {
    "AODF": ("AOD", "aerosol_optical_depth", (None, None, None)),
    "RRQPEF": ("RRQPE", "rainfall_rate", ("minimum_rainfall_rate", "mean_rainfall_rate", "maximum_rainfall_rate")),
}
