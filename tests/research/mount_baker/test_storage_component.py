"""Synthetic checks for the separately built snow component driver."""

import os
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(os.environ.get("BAKER_PAIRED"), "set BAKER_PAIRED to the built component driver")
class StorageComponentTest(unittest.TestCase):
    def run_component(self, snowfall):
        driver = Path(os.environ["BAKER_PAIRED"]).resolve()
        commands = f"1\n5000 10 0 0 0 270\n2\n{snowfall} 0 270 100 3600\n"
        output = subprocess.check_output([str(driver)], input=commands, text=True)
        return [float(value) for value in output.split()]

    def test_zero_snowfall_preserves_capped_storage(self):
        swe, overflow, bottom, residual = self.run_component(0)
        self.assertAlmostEqual(swe, 5000, places=2)
        self.assertAlmostEqual(overflow, 0, places=4)
        self.assertAlmostEqual(bottom, 0, places=4)
        self.assertLess(abs(residual), 0.001)

    def test_snowfall_at_cap_overflows_with_closed_balance(self):
        swe, overflow, bottom, residual = self.run_component(0.001)
        self.assertAlmostEqual(swe, 5000, places=2)
        self.assertAlmostEqual(overflow, 3.6, places=2)
        self.assertAlmostEqual(bottom, 0, places=4)
        self.assertLess(abs(residual), 0.001)
