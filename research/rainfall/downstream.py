"""Evidence standards for operational rainfall use and local sensitivity."""

import json
from pathlib import Path

REFERENCES = {
    "legacy_retirement": "https://ospo.noaa.gov/data/messages/2026/10/MSG_20261030_1330.html",
    "enterprise": "https://www.star.nesdis.noaa.gov/smcd/emb/ff/SCaMPR.php",
    "mrms": "https://vlab.noaa.gov/web/wdtd/-/multi-sensor-qpe",
    "hydro_estimator": "https://www.star.nesdis.noaa.gov/portfolio/detail_HydroEst.php",
    "guidance": "https://mesonet.agron.iastate.edu/plotting/auto/?q=178",
    "nwm": "https://water.noaa.gov/about/nwm",
    "awips": "https://ospo.noaa.gov/data/messages/2025/04/MSG_20250403_1817.html",
    "forecast_guidance": "https://www.weather.gov/media/owp/operations/nwps_user_guide.pdf",
}


def run(root: Path) -> dict:
    """Report only supported operational connections and evaluated sensitivity."""
    p = root / "ground" / "summary.json"
    ground = json.loads(p.read_text()) if p.exists() else {}
    return {
        "status": "partial",
        "operational_use": "unknown",
        "forecast_degradation": "unknown",
        "evidence": [
            {
                "status": "delivered",
                "product": "Enterprise rainfall",
                "detail": "NOAA reports distribution through PDA.",
                "reference": REFERENCES["legacy_retirement"],
            },
            {
                "status": "different_product",
                "product": "Hydro-Estimator",
                "detail": "NOAA describes use by river forecasting and flash flood guidance. It is a distinct product.",
                "reference": REFERENCES["hydro_estimator"],
            },
            {
                "status": "documented_inputs",
                "product": "MRMS multi-sensor QPE",
                "detail": (
                    "The documented gap-fill inputs include radar, gauges and model precipitation. "
                    "This does not establish use of the affected legacy summary."
                ),
                "reference": REFERENCES["mrms"],
            },
        ],
        "pathways": [
            {
                "system": "AWIPS",
                "status": "distribution_documented",
                "detail": (
                    "NOAA lists an AWIPS-named Enterprise rainfall product among products promoted to PDA. "
                    "Use of legacy statistical fields remains unknown."
                ),
                "reference": REFERENCES["awips"],
            },
            {
                "system": "West Gulf River Forecast Center",
                "status": "different_product",
                "detail": (
                    "NOAA describes historical Hydro-Estimator input to West Gulf precipitation analysis. Legacy RRQPE use is unverified."
                ),
                "reference": REFERENCES["hydro_estimator"],
            },
            {
                "system": "National Water Model",
                "status": "input_families_documented",
                "detail": (
                    "NOAA identifies radar-gauge, model and Stage IV forcing sources. Use of the affected legacy summary is unestablished."
                ),
                "reference": REFERENCES["nwm"],
            },
            {
                "system": "River forecast guidance",
                "status": "possibility_documented",
                "detail": (
                    "NOAA says satellite precipitation can enter multisensor fields where radar coverage is limited. "
                    "The product and field used are unknown."
                ),
                "reference": REFERENCES["forecast_guidance"],
            },
        ],
        "sensitivity": ground.get("guidance", {"status": "not_run"}),
        "limitations": [
            "An affected-field receipt and final operational contribution have not been linked.",
            "Local guidance comparisons are sensitivity experiments and do not establish forecast impact.",
        ],
        "references": REFERENCES,
    }
