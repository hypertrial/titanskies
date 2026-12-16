import numpy as np
from research.wind_trace.experiment import advect, analyze, run, score


def background():
    return dict(lat=np.arange(3.0), lon=np.arange(3.0), u=np.zeros((3, 3)), v=np.zeros((3, 3)))


def test_future_observations_are_never_used():
    a = dict(lat=1, lon=1, u=10, v=0, available=101, actual=99, midpoint=100)
    u, v, n = analyze(background(), [a], 100, "midpoint")
    assert n == 0 and not u.any() and not v.any()
    a["available"] = 100
    u, _, n = analyze(background(), [a], 100, "midpoint")
    assert n == 1 and u[1, 1] == 5


def test_time_selection_and_zero_advection_are_deterministic():
    row = dict(lat=1, lon=1, u=10, v=0, available=100, actual=-1801, midpoint=100)
    b = background()
    u, v, n = analyze(b, [row], 100, "midpoint")
    assert n == 1
    assert analyze(b, [row], 100, "actual")[2] == 0
    du, dv = advect(b, (u, v), 6)
    np.testing.assert_allclose(du, u)
    np.testing.assert_allclose(dv, v)
    verification = [dict(time=100 + 21600, lat=1, lon=1, u=5, v=0)]
    assert score(b, (du, dv), verification, 100 + 21600)["vector_rmse"] == 0
    assert score(b, (du, dv), verification, 100)["vector_rmse"] is None


def test_missing_data_never_claims_forecast_effect(tmp_path):
    result = run(tmp_path, [], [])
    assert result["status"] == "unavailable"
    assert result["forecast_impact"] == "unresolved"


def test_integrated_hypothetical_experiment(tmp_path):
    import hashlib
    import json

    folder = tmp_path / "experiment"
    folder.mkdir()
    bg = background()
    np.savez(folder / "background.npz", **bg, **{f"{k}{h}": bg[k] for k in ("u", "v") for h in (1, 3, 6)})
    observations = [dict(lat=1, lon=1, u=10, v=0, available=100, actual=100, midpoint=100, placebo=-3600, disputed=False)]
    verification = [dict(time=21700, lat=1, lon=1, u=5, v=0)]
    (folder / "observations.json").write_text(json.dumps(observations))
    (folder / "verification.json").write_text(json.dumps(verification))

    def source(name):
        data = (folder / name).read_bytes()
        return {"path": f"experiment/{name}", "sha256": hashlib.sha256(data).hexdigest()}

    manifest = dict(
        background=source("background.npz"),
        observations=source("observations.json"),
        verification=source("verification.json"),
        cycle_unix=100,
        background_init_unix=100 - 6 * 3600,
        verification_independent=True,
        classification="hypothetical",
    )
    (folder / "input-manifest.json").write_text(json.dumps(manifest))
    result = run(tmp_path, [], [])
    assert result["status"] == "complete"
    assert result["results"]["B"]["forecast"]["6"]["vector_rmse"] == 0
    assert result["results"]["A"]["forecast"]["6"]["vector_rmse"] == 5
    assert result["results"]["F"]["selected"] == 0


def test_candidate_window_keeps_observation_whose_midpoint_is_eligible(tmp_path):
    import datetime as dt

    import netCDF4
    from research.wind_trace.experiment_inputs import wind_rows

    cycle = dt.datetime(2026, 12, 6, 6, tzinfo=dt.UTC).timestamp()
    # 05:29 at scan start, 05:30 at midpoint. The source was created by 05:49.
    path = tmp_path / "OR_ABI-L2-DMWF-M6C14_G18_s20263400529000_e20263400531000_c20263400549000.nc"
    with netCDF4.Dataset(path, "w") as ds:
        ds.createDimension("n", 1)
        ds.createDimension("bounds", 2)

        def put(name, dimension, values):
            ds.createVariable(name, "f8", (dimension,))[:] = values

        put("time_bounds", "bounds", [cycle - 1860 - 946728000, cycle - 1740 - 946728000])
        put("time", "n", [cycle - 1860 - 946728000])
        for name, value in [("lat", 35), ("lon", -110), ("pressure", 700), ("DQF", 0), ("wind_speed", 10), ("wind_direction", 270)]:
            put(name, "n", [value])
    rows = wind_rows([{"name": path.name, "path": str(path)}], cycle, (25, 50, -130, -100), 700)
    assert len(rows) == 1
    bg = background()
    bg.update(lat=np.array([34.0, 35.0, 36.0]), lon=np.array([-111.0, -110.0, -109.0]))
    assert analyze(bg, rows, cycle, "actual")[2] == 0
    assert analyze(bg, rows, cycle, "midpoint")[2] == 1


def test_paired_uncertainty_resamples_stations():
    from research.wind_trace.experiment import paired_rmse_difference

    bg = background()
    rows = [dict(time=0, lat=1, lon=1, u=1, v=0, station=station) for station in ("a", "a", "b", "c")]
    base = (np.zeros((3, 3)), np.zeros((3, 3)))
    changed = (np.ones((3, 3)), np.zeros((3, 3)))
    result = paired_rmse_difference(bg, base, changed, rows, 0)
    assert result["stations"] == 3
    assert result["rmse_difference"] == -1
    assert result["station_bootstrap_95"] == [-1, -1]
    assert paired_rmse_difference(bg, base, changed, rows[:2], 0)["station_bootstrap_95"] is None
