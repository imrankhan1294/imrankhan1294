import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from cohort_benchmark import fit_and_verify, paired_latency, read_data


class CohortTests(unittest.TestCase):
    def test_fingerprint_rejects_changed_input(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "optdigits.tra"
            p.write_text("0,0\n")
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                read_data(p)

    def test_paired_paths_use_identical_batch_and_alternate(self):
        calls = []
        class Direct:
            def predict(self, x):
                calls.append(("direct", x.copy()))
                return np.zeros(len(x), dtype=int)
        def gated(_edge, _fallback, images, threshold):
            self.assertEqual(threshold, .65)
            calls.append(("gate", images.reshape(-1, 64) / 16))
            return np.zeros(len(images), dtype=int), np.ones(len(images), dtype=bool)
        X = np.arange(16 * 64).reshape(16, 8, 8).astype(float) / 100
        with patch("cohort_benchmark.route", side_effect=gated):
            r = paired_latency(None, Direct(), .65, X, batch_size=4, repetitions=5)
        timed = calls[10:]  # 5 paired warmups precede timed trials
        self.assertEqual(len(timed), 10)
        for i in range(5):
            a, b = timed[2*i:2*i+2]
            self.assertEqual((a[0], b[0]), ("direct","gate") if i % 2 == 0 else ("gate","direct"))
            np.testing.assert_array_equal(a[1], b[1])
        self.assertEqual(r["accepted"], 20)
        self.assertEqual(r["total"], 20)
        self.assertEqual(r["paired_trials"], 5)


if __name__ == "__main__":
    unittest.main()
