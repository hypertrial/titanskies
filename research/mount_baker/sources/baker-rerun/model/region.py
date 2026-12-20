from series import ids
from prepare import commands
import numpy as np
import pandas as pd
from diag import frame, times
from scipy.optimize import least_squares


def calibration(i):
    d = pd.read_csv("flows.csv")
    d = d[(d.feature_id == i) & (d.file.str.startswith("2025010618_channel_rt_f"))].sort_values("file")
    q = np.r_[frame("2025010618", "tm00").loc[i, "qBucket"], d.qBucket.values]
    flux = d.qBtmVertRunoff.values - q[:-1] * 3600

    def err(p):
        return (np.diff(np.log(q + p[0])) - flux * p[1] * 1e-6) * 1e5

    fit = least_squares(err, [0.08, 1.0], bounds=([0.001, 0.01], [2, 5]))
    return fit.x


def simulate(i, start, flux, params):
    c, s = params
    area = 1e6
    mx = 1000.0
    ex = s
    height = np.log1p(start / c) / s - 3600 * start / area
    if height > 0.98:
        mx = 10000.0
        ex = s * 10.0
    text = ""
    for v in flux:
        text += f"3\n3600 {area} {c} {ex} {mx} {height} {v}\n"
        height = height + v / area
        height -= 3600 * c * np.expm1(s * height) / area
    result = commands(text)
    assert abs(result[-1, 0] - height) < 0.00001
    return result[:, 1]


def main():
    rows = []
    for i in ids:
        params = calibration(i)
        before = frame("2025010619", "tm00").loc[i].qBucket
        block = [frame(t, "tm00").loc[i] for t in times[1:]] + [frame("2025010700", f"f{l:03}").loc[i] for l in range(1, 19)]
        flux = np.array([r.qBtmVertRunoff for r in block])
        orig = np.array([r.qBucket for r in block])
        alt = np.array([frame("2025010618", f"f{l:03}").loc[i].qBtmVertRunoff for l in range(2, 7)])
        baseline = simulate(i, before, flux, params)
        print(i, params, "max error", abs(baseline - orig).max())
        for correction in [0, 0.5, 1.0]:
            adjusted = flux.copy()
            adjusted[:5] += (alt - flux[:5]) * correction
            treatment = simulate(i, before, adjusted, params)
            for j, r in enumerate(block):
                rows.append(
                    [
                        i,
                        *params,
                        r.file,
                        r.valid,
                        j - 4,
                        flux[j],
                        adjusted[j],
                        orig[j],
                        baseline[j],
                        correction,
                        treatment[j],
                        baseline[j] - treatment[j],
                        r.streamflow,
                        r.nudge,
                    ]
                )
    df = pd.DataFrame(
        rows,
        columns="reach c_effective s_effective file valid lead input_m3 modified_m3 archived_bucket control_bucket fraction paired_bucket delta_m3s flow nudge".split(),
    )
    df.to_csv("pairs.csv", index=False)
    print(
        df[(df.fraction == 1) & df.lead.isin([0, 1, 18])][["reach", "lead", "control_bucket", "paired_bucket", "delta_m3s"]].to_string(
            index=False
        )
    )


if __name__ == "__main__":
    main()
