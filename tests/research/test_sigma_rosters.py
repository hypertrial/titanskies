import itertools

from research.station.sigma_rosters import candidates, feasible_primary_positions


def test_all_feasible_positions_match_permutations():
    for size in range(1, 8):
        for same in (False, True):
            target = 0
            donor = 0 if same else 1
            observed = set()
            if donor < size:
                for order in itertools.permutations(range(size)):
                    i = order.index(target) + 1
                    j = order.index(donor) + 1
                    if i == 2 * j - 1:
                        observed.add((i, j))
            assert set(feasible_primary_positions(size, same)) == observed


def test_candidates_keep_fields_occurrences_missing_and_time_separate():
    rows = [
        [1, "202612160000", 9, [[27325, 2, None, 10000], [None, None, None, None]]],
        [2, "202612160000", 9, [[27335, None, 90, 10000], [27325, 2, 90, None]]],
        [3, "202612160100", 9, [[27325, 2, 90, 10000]]],
    ]
    got = candidates(rows, "202612160000", (100, 200, 90000, 1000000))
    assert got["temperature"] == [[1, 1, 1, None], [2, 2, 2, 9]]
    assert got["wind_speed"] == [[1, 1, 1, None], [2, 2, 2, 9]]
    assert got["wind_direction"] == [[2, 2, 1, None], [2, 2, 2, 9]]
    assert got["pressure"] == [[1, 1, 1, None], [2, 2, 1, None]]
    assert candidates(rows, "202612160000", (None, None, None, None)) == {k: [] for k in got}
