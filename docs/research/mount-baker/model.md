# Component Model and Storage Replay

These scripts reconstruct selected public NWM v3.0 components, not the historical operational executable. State reconstruction, empirical spatial attribution, imposed saturation, channel boundary inputs, and missing assimilation and reservoir operations constrain the results. Storage caps are counterfactual rules; zero snowfall is a bounding sensitivity, not a measured correction. The component water balance does not establish a downstream forecast impact or the fate of snow through melt.

Run in the separate writable study directory created by the research runner, never in the source checkout. The paths below are relative to that directory. The scripts need Python with numpy, pandas, scipy, matplotlib, netCDF4, h5py and requests; Git and gfortran are required for the component build. Model downloads are large. `build.sh` checks out NCAR's public [NWM v3.0 source](https://github.com/NCAR/wrf_hydro_nwm_public/tree/e7185cbd318e43bfb7796aaa87fc169a3eecaffb) at the pinned commit, extracts the channel routine, makes SNOWWATER public, and builds the drivers. This uses a stub for unused spatial mapping and is not a full Noah-MP run. With a normal gfortran installation:

```sh
cd baker-rerun/model
./build.sh
```

Set `FC` to select a compiler. For conda installations, prepend the compiler environment’s bin directory to PATH so the assembler can find its tools. If a macOS conda compiler cannot link itself, set `FC_LIB_DIR` to its runtime library directory and optionally `CC` to clang; the build then links with clang and libgfortran. Export the same variables when running the storage scripts. The source checkout, objects and executables remain in the data directory.

Acquire inputs before analysis. `acquire.py`, `prior.py`, and `more.py` download the NWM cycles; `trace.py` uses the forcing cell table and the USGS NLDI service to obtain flow paths; `geom.py` uses HTTP range requests against [RouteLink S01](https://zenodo.org/records/23520462). Its modified cross sections are a scenario, not confirmed operational geometry. `gauges.py` queries USGS discharge; it accepts an optional `USGS_API_KEY` environment variable. See the parent acquisition instructions for the adjacent historical forcing, seasonal forcing, and land files. Check acquisition failures and archive availability before interpreting results.

From `baker-rerun/model`, after all inputs and the build are available, run the following with the same Python environment:

```sh
python acquire.py
python prior.py
python more.py
python trace.py
python series.py
python geom.py
python gauges.py
python gauges_eval.py
python footprint.py
python region.py
python integration.py
python seasonal.py
python inflows.py
python connected.py
python score.py
python figures.py
python checks.py
```

`series.py` reuses existing `flows.csv`; remove it in a fresh data copy to rebuild it. `integration.py` creates `ground.csv`; `seasonal.py` creates `seasonal_ground.csv`; `inflows.py` produces topology and upstream boundary tables needed by the connected and forecast calculations. Geometry is fetched as cached byte ranges and does not require the original partial file. Live NLDI paths and source archives can change; compare acquired inputs and resulting values with the sealed study evidence rather than assuming byte identity.

From the study root, run `python baker-full/storage/run.py`, `python baker-full/storage/extended.py`, and `python baker-full/storage/snapshots.py`. These generate local CSVs and cap-specific binaries. They require the compiled objects, January land and forcing, seasonal March and December files, and forcing cell areas. The latter two experiments use one-hour March and December snapshots; January spans six hours. Snapshot coverage is sparse and cannot establish the timing or persistence of melt.
