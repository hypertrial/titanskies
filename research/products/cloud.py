"""NOAA full-disk cloud height and temperature fields."""

PRODUCTS = {
    "ACHAF": ("HT", "cloud_top_height", ("minimum_cloud_top_height", "mean_cloud_top_height", "maximum_cloud_top_height")),
    "ACHTF": (
        "TEMP",
        "cloud_top_temperature",
        ("minimum_cloud_top_temperature", "mean_cloud_top_temperature", "maximum_cloud_top_temperature"),
    ),
}
