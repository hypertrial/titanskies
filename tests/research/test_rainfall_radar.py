from datetime import UTC, datetime, timedelta

import pytest
from research.rainfall import ground


def test_radar_identity_and_time_are_required(monkeypatch):
    when = datetime(2026, 5, 23, 18, tzinfo=UTC)
    values = dict(discipline=209, parameterCategory=6, parameterNumber=2, validityDate=20260523, validityTime=1800)
    monkeypatch.setattr(ground.eccodes, "codes_get", lambda h, key: values[key])
    ground._validate_radar(None, "RadarOnly_QPE_01H", when)
    with pytest.raises(ValueError, match="product"):
        ground._validate_radar(None, "RadarAccumulationQualityIndex_01H", when)
    with pytest.raises(ValueError, match="time"):
        ground._validate_radar(None, "RadarOnly_QPE_01H", when + timedelta(hours=1))
