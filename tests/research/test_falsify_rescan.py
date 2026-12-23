"""Conservative identity and compressed-column boundaries."""

import pytest
from research.station import falsify_rescan as scan


class FakeCodes:
    def __init__(self, columns, n=2):
        self.columns = columns
        self.n = n
        self.iterator = iter(())

    def codes_new_from_message(self, _):
        return 1

    def codes_release(self, _):
        pass

    def codes_get(self, _, key):
        if key == "numberOfSubsets":
            return self.n
        if key.endswith("->code"):
            codes = {"airTemperature": 12001, "windSpeed": 11002, "windDirection": 11001, "nonCoordinatePressure": 10004}
            return codes[key.split("#")[-1].split("-")[0]]
        raise AssertionError(key)

    def codes_set(self, *_):
        pass

    def codes_bufr_keys_iterator_new(self, _):
        self.iterator = iter(self.columns)
        return 1

    def codes_bufr_keys_iterator_next(self, _):
        self.key = next(self.iterator, None)
        return self.key is not None

    def codes_bufr_keys_iterator_get_name(self, _):
        return self.key

    def codes_bufr_keys_iterator_delete(self, _):
        pass

    def codes_get_array(self, _, key):
        return self.columns[key]


def columns():
    return {
        f"#1#{name}": value
        for name, value in {
            "blockNumber": [86],
            "stationNumber": [695, 971],
            "year": [2026],
            "month": [12],
            "day": [19],
            "hour": [4],
            "minute": [0, 0],
            "airTemperature": [300, 301],
            "windSpeed": [1, 2],
            "windDirection": [40, 50],
            "nonCoordinatePressure": [95000, 95100],
        }.items()
    }


def test_compressed_subset_alignment_and_broadcast(monkeypatch):
    fake = FakeCodes(columns())
    monkeypatch.setattr(scan, "ec", fake)
    # number() uses the original ecCodes missing-value constants.
    rows, excluded, n = scan.compressed_rows(b"")
    assert n == 2 and not excluded
    assert [(r[1], r[2]) for r in rows] == [(86695, "202612190400"), (86971, "202612190400")]
    assert rows[0][3] == [30000, 10, 40, 9500]


def test_compressed_rejects_misaligned_column(monkeypatch):
    data = columns()
    data["#1#stationNumber"] = [1, 2, 3]
    monkeypatch.setattr(scan, "ec", FakeCodes(data))
    with pytest.raises(ValueError, match="cardinality"):
        scan.compressed_rows(b"")


def test_compressed_rejects_ambiguous_measurements(monkeypatch):
    data = columns()
    data["#2#windSpeed"] = [2]
    monkeypatch.setattr(scan, "ec", FakeCodes(data))
    with pytest.raises(ValueError, match="measurement multiplicity"):
        scan.compressed_rows(b"")


def test_uncompressed_retains_valid_subset_when_another_is_ambiguous(monkeypatch):
    data = columns()
    keys = list(data)

    class Uncompressed(FakeCodes):
        def codes_bufr_keys_iterator_new(self, _):
            sequence = ["subsetNumber", *keys, "subsetNumber", "#2#blockNumber", "#3#blockNumber"]
            self.iterator = iter(sequence)
            return 1

        def codes_get(self, h, key):
            if key in data:
                return data[key][0]
            return super().codes_get(h, key)

    monkeypatch.setattr(scan, "ec", Uncompressed(data))
    rows, excluded, n = scan.uncompressed_rows(b"")
    assert n == 2
    assert len(rows) == 1 and rows[0][1:3] == (86695, "202612190400")
    assert excluded == {"identity multiplicity": 1}


def test_invalid_timestamp_is_excluded_per_subset(monkeypatch):
    data = columns()
    data["#1#minute"] = [0, 60]
    monkeypatch.setattr(scan, "ec", FakeCodes(data))
    rows, excluded, n = scan.compressed_rows(b"")
    assert n == 2 and len(rows) == 1
    assert rows[0][1] == 86695
    assert excluded == {"invalid time": 1}
