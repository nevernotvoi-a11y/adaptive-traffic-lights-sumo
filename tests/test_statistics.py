"""Verify summary statistics for repeated simulation runs."""

import unittest

from experiment import describe


class SummaryStatistics(unittest.TestCase):
    def test_sample_standard_deviation(self):
        rows = [{"wait": 2}, {"wait": 4}, {"wait": 6}]
        self.assertEqual(describe(rows, "wait"), (4, 2))

    def test_missing_metric(self):
        self.assertEqual(describe([{}, {"wait": None}], "wait"), (None, None))

    def test_single_value(self):
        self.assertEqual(describe([{"wait": 3}], "wait"), (3, None))


if __name__ == "__main__":
    unittest.main()
