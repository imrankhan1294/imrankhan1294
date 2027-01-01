import unittest
import numpy as np
from shift_diagnostic import controls, paired


class TestShift(unittest.TestCase):
    def test_all_binary_rows(self):
        rows = ((np.arange(256)[:, None] >> np.arange(8)) & 1)
        images = np.repeat(rows[:, None, :], 8, axis=1)
        clipped, shifted, inverse = controls(images)
        np.testing.assert_array_equal(shifted[:, :, 1:], images[:, :, :-1])
        np.testing.assert_array_equal(inverse, clipped)
        np.testing.assert_array_equal(shifted[:, :, 0], np.zeros((256, 8)))
        self.assertEqual(int(np.all(inverse == images, axis=(1, 2)).sum()), 128)

    def test_full_range(self):
        images = np.arange(17 * 64).reshape(17, 8, 8) % 17
        clipped, shifted, restored = controls(images)
        np.testing.assert_array_equal(restored[:, :, :-1], images[:, :, :-1])
        np.testing.assert_array_equal(restored[:, :, -1], np.zeros((17, 8)))

    def test_paired(self):
        self.assertEqual(paired(np.array([True, True, False, False]),
                                np.array([True, False, True, False])),
                         dict(both_correct=1, left_only_correct=1, right_only_correct=1, both_wrong=1))
