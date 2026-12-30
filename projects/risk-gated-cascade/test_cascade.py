import unittest
import numpy as np
from scipy.stats import binom
from cascade import GRID, ALPHA, RISK, upper_bound, calibrate, route, pool, experiment, aggregate


class EdgeStub:
    classes_ = np.array([0, 1])
    def predict_proba(self, X):
        return np.tile([.95, .05], (len(X), 1))


class SpyFallback:
    def __init__(self): self.calls = []
    def predict(self, X):
        self.calls.append(len(X))
        return np.ones(len(X), dtype=int)


class CascadeTests(unittest.TestCase):
    def test_pool_shape_and_value(self):
        self.assertEqual(pool(np.full((3,8,8), 16)).shape, (3,16))
        self.assertTrue(np.all(pool(np.full((3,8,8), 16)) == 1))

    def test_exact_bound_independent_binomial_identity(self):
        for n, k in [(20, 0), (250, 3), (100, 9)]:
            a = ALPHA/len(GRID)
            p = upper_bound(k, n, a)
            self.assertAlmostEqual(binom.cdf(k, n, p), a, places=10)
        self.assertEqual(upper_bound(0, 0, .01), 1)
        self.assertEqual(upper_bound(2, 2, .01), 1)
        with self.assertRaises(ValueError): upper_bound(3,2,.01)

    def test_no_false_certificate_from_tiny_perfect_sample(self):
        choice, _ = calibrate(np.ones(10), np.ones(10, dtype=bool))
        self.assertIsNone(choice)
        naive, _ = calibrate(np.ones(10), np.ones(10, dtype=bool), conservative=False)
        self.assertIsNotNone(naive)

    def test_all_wrong_and_empty_acceptance(self):
        choice, _ = calibrate(np.ones(450), np.zeros(450, dtype=bool))
        self.assertIsNone(choice)
        choice, _ = calibrate(np.zeros(450), np.ones(450, dtype=bool))
        self.assertIsNone(choice)

    def test_max_coverage_certified(self):
        scores = np.r_[np.full(200, .97), np.full(200, .6)]
        correct = np.r_[np.ones(200,dtype=bool), np.zeros(200,dtype=bool)]
        c, rows = calibrate(scores, correct)
        self.assertEqual(c['n'], 200)
        self.assertLessEqual(c['upper'], RISK)
        self.assertTrue(all(row['n'] <= c['n'] for row in rows if row['upper'] <= RISK))

    def test_fallback_executed_only_for_rejected_rows(self):
        images = np.zeros((3,8,8)); stub=SpyFallback()
        predictions, accepted = route(EdgeStub(), stub, images, .9)
        self.assertEqual(stub.calls, [])
        self.assertEqual(accepted.sum(), 3)
        self.assertEqual(predictions.tolist(), [0,0,0])
        predictions, accepted = route(EdgeStub(), stub, images, None)
        self.assertEqual(stub.calls, [3])
        self.assertEqual(accepted.sum(), 0)
        self.assertEqual(predictions.tolist(), [1,1,1])

    def test_mixed_routing(self):
        class Mixed(EdgeStub):
            def predict_proba(self, X): return np.array([[.95,.05],[.6,.4],[.1,.9]])
        stub=SpyFallback()
        pred, accepted=route(Mixed(), stub, np.zeros((3,8,8)), .9)
        self.assertEqual(stub.calls, [1])
        self.assertEqual(pred.tolist(), [0,1,1])
        self.assertEqual(accepted.tolist(), [True,False,True])

    def test_end_to_end_and_count_identities(self):
        run=experiment(1230)
        self.assertEqual(run['clean']['risk_gate']['n'],447)
        self.assertEqual(run['calibration']['threshold'],.8)
        for domain in aggregate([run]).values():
            for row in domain.values():
                self.assertEqual(row['total'],447)
                self.assertLessEqual(row['edge_errors'], row['edge'])
                self.assertLessEqual(row['edge_errors'], row['total_errors'])
                self.assertAlmostEqual(row['fallback_share'],1-row['edge']/447)

if __name__=='__main__': unittest.main()
