"""Citable release and specification context, versioned separately from observations."""

from datetime import UTC, datetime
from pathlib import Path

from research.archive import write_once
from research.protocol import sha

from .store import GIB, fetch, load, seal

REFS = {
    "release.html": (
        "https://prod-east-goes.woc.noaa.gov/data/messages/2024/09/MSG_20240925_1830.html",
        "PR.13.10.00, DMW postprocessing. Scheduled date only.",
    ),
    "pug.pdf": (
        "https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf",
        "PUG v3.0 vol. 5 §5.18 and Appendix E. Later guide, conditional interpretation for 2024.",
    ),
    "winds-v3.3.pdf": (
        "https://www.ospo.noaa.gov/resources/documents/ATBD/ATBD_Enterprise_Winds_v3.3_Dec2019.pdf",
        "Historical algorithm context. Applicability to 2024 uncertain.",
    ),
    "winds-v4.3.pdf": (
        "https://scijinks.gov/s3/2025-12/ATBD_Enterprise_Derived_Motion_Winds_v4.3_2024_12_11.pdf",
        "December 2024 algorithm context, after deployment.",
    ),
    "winds-v4.4.pdf": (
        "https://www.star.nesdis.noaa.gov/goesr/documents/ATBDs/Enterprise/ATBD_Enterprise_Derived_Motion_Winds_v4.4_2025_11_01.pdf",
        "§3.4.3, §4.5. Later validation methodology.",
    ),
    "handover.html": ("https://www.ospo.noaa.gov/data/messages/2025/04/MSG_20250407_1510.html", "GOES East handover context."),
    "igra.txt": ("https://www.ncei.noaa.gov/pub/data/igra/data/igra2-data-format.txt", "Fixed-width sounding data specification."),
}


def references(root: Path) -> dict:
    folder = root / "references"
    receipt = folder / "receipt.json"
    if receipt.exists():
        return load(receipt)
    records = {}
    for name, (url, role) in REFS.items():
        target = folder / name
        item = dict(url=url, role=role, retrieved=datetime.now(UTC).isoformat())
        try:
            guide = root.parent / "noaa-guide.pdf"
            if not target.exists():
                data = guide.read_bytes() if name == "pug.pdf" and guide.is_file() else fetch(root, url, 24 * 2**20, 52 * GIB)
                if (name.endswith(".pdf") and not data.startswith(b"%PDF")) or (name == "release.html" and b"13.10.00" not in data):
                    raise ValueError("Unrecognized reference")
                write_once(target, data)
            item["sha256"] = sha(target)
        except (OSError, ValueError) as exc:
            item["unavailable"] = str(exc)
        records[name] = item
    seal(receipt, records)
    return records
