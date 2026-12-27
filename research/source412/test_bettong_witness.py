"""Run with the separate Bettong 3 environment, without private inputs."""

import unittest
from pathlib import Path
from unittest.mock import patch

from bettong.errors import ValidationError

from . import bettong_witness as witness

ROWS = (
    ("published", ("-0.5", "1.2", "980.0", "1000.0"), (-5, 12, 9800, 10000)),
    ("57125", ("27265", "12", "98000", "99900"), (-5, 12, 9800, 9990)),
    ("57127", ("27315", "11", "98500", "100000"), (0, 11, 9850, 10000)),
)


def run(left, right):
    with (
        patch.object(witness, "snapshot", return_value=()),
        patch.object(witness, "primary", return_value=left),
        patch.object(witness.witness_reader, "read", return_value=right),
    ):
        return witness.investigate(Path("."))


class WitnessTest(unittest.TestCase):
    def test_control_remains_separate(self):
        result = run(ROWS, ROWS)
        self.assertEqual(result["triple_matches"], ("57125",))
        self.assertEqual(result["published_minus_report"]["57125"], (0, 0, 0, 10))

    def test_conversion_errors_even_when_both_readers_agree(self):
        for i, (name, raw, values) in enumerate(ROWS):
            for j, value in enumerate(values):
                changed = (*values[:j], value + 1, *values[j + 1 :])
                bad = (*ROWS[:i], (name, raw, changed), *ROWS[i + 1 :])
                for left, right in ((ROWS, bad), (bad, ROWS), (bad, bad)):
                    with self.subTest(row=i, field=j, left_bad=left is bad, right_bad=right is bad):
                        with self.assertRaises(ValidationError) as error:
                            run(left, right)
                        self.assertEqual(error.exception.code, "conversion_invalid")
