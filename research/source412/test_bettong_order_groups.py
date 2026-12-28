"""Check Table 3's four predictions against full positional comparisons."""

import random

import pytest
from bettong.correspondence import compare_positions, prepare_positions
from bettong.errors import ValidationError
from bettong_order import evaluate


def test_all_named_slots_against_complete_frame():
    rng = random.Random(412)
    for count in (1, 2, 3, 4, 5, 16, 63, 128):
        rows = []
        for i in range(count):
            values = rng.choice(((1, 2, 3), (1, None, 3), (1, 2, 4), (1, 2, 3)))
            rows.append((f"occ-{i}", str(i % 7), tuple("-1" if v is None else str(v) for v in values), values))
        prepared = prepare_positions(rows, rows)
        for slot, (_, subject, _, _) in enumerate(rows, 1):
            target = ("target", subject, ("1", "2", "3"), (1, 2, 3))
            frame = (target, *rows)
            result = compare_positions(tuple(r[:2] for r in frame), frame, frame, fields=3)
            hits = (0, 0, 0, 0)
            if slot > 1 and slot % 2:
                mid = slot // 2
                hits = tuple(int(result[i].hit) for i in (mid, mid - 1, mid + 1, slot - 2))
            expected = (slot, count, *hits)
            assert evaluate(prepared, slot, subject, target[3]) == expected
            assert evaluate(list(zip(rows, rows, strict=True)), slot, subject, target[3]) == expected


@pytest.mark.parametrize("slot", [True, 1.0, 0, -1, 2])
def test_bad_named_slot(slot):
    row = ("occ", "sid", ("1", "2", "3"), (1, 2, 3))
    with pytest.raises(ValueError, match="Wrong named position"):
        evaluate([(row, row)], slot, "sid", row[3])


def test_unsampled_disagreement_and_incomplete_ineligible_target():
    row = ("occ", "sid", ("1", "2", "3"), (1, 2, 3))
    extra = ("other", *row[1:])
    with pytest.raises(ValidationError):
        evaluate([(row, row), (extra, ("other", "sid", (" 1", "2", "3"), row[3]))], 1, "sid", row[3])
    with pytest.raises(ValidationError):
        evaluate([(row, row)], 1, "sid", (1, None, 3))
