"""NOAA full-disk land and sea temperature fields."""

PRODUCTS = {
    "LSTF": ("LST", "lst", ("min_lst", "mean_lst", "max_lst")),
    "SSTF": ("SST", "sea_surface_temperature", ("minimum_sea_surface_temp", "mean_sea_surface_temp", "maximum_sea_surface_temp")),
}
