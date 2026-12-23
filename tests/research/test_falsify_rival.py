from research.station.falsify_rival import normalized


def test_normalized_units_and_missing_values():
    assert normalized({"t": 30065, "w": 5, "wd": 147, "p": 10086}) == [27500, 500, 147000, 1008600]
    assert normalized({"t": -1, "w": None, "wd": -1, "p": 10000}) == [None, None, None, 1000000]
