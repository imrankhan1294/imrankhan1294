"""Fixed original UCI train/test cohort, followed by paired CPU latency trials."""
import argparse
import hashlib
import json
import platform
import time
from pathlib import Path

import numpy as np
import scipy
import sklearn
from sklearn.datasets import load_digits
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC
from threadpoolctl import threadpool_limits
from cascade import GRID, ALPHA, RISK, pool, full, edge_predict, calibrate, route, evaluate

SEED = 1230
FIT_COUNT = 2700
CAL_COUNT = 1123
FILES = {
    "optdigits.tra": (3823, "e1b683cc211604fe8fd8c4417e6a69f31380e0c61d4af22e93cc21e9257ffedd"),
    "optdigits.tes": (1797, "6ebb3d2fee246a4e99363262ddf8a00a3c41bee6014c373ed9d9216ba7f651b8"),
}


def read_data(path):
    n, digest = FILES[path.name]
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected input fingerprint: {path.name}")
    a = np.loadtxt(path, delimiter=",", dtype=np.int64)
    if a.shape != (n, 65) or not np.all((a[:, :64] >= 0) & (a[:, :64] <= 16)) or not np.all((a[:, 64] >= 0) & (a[:, 64] <= 9)):
        raise ValueError("Invalid digit data")
    return a[:, :64].reshape(-1, 8, 8).astype(np.float64), a[:, 64]


def fit_and_verify(data_dir):
    X, y = read_data(data_dir / "optdigits.tra")
    test, labels = read_data(data_dir / "optdigits.tes")
    known = load_digits()
    if not (np.array_equal(known.images, test) and np.array_equal(known.target, labels)):
        raise ValueError("Test cohort differs from sklearn load_digits")
    rng = np.random.default_rng(SEED)
    order = rng.permutation(len(y))
    fit, cal = order[:FIT_COUNT], order[FIT_COUNT:]
    assert len(cal) == CAL_COUNT and not np.intersect1d(fit, cal).size
    edge = LogisticRegression(C=4, max_iter=1000).fit(pool(X[fit]), y[fit])
    fallback = SVC(C=10, gamma="scale").fit(full(X[fit]), y[fit])
    p, score = edge_predict(edge, X[cal])
    choice, table = calibrate(score, p == y[cal])
    naive, _ = calibrate(score, p == y[cal], False)
    threshold = None if choice is None else choice["threshold"]
    thresholds = dict(always_fallback=None, fixed_90=.9, empirical=None if naive is None else naive["threshold"], risk_gate=threshold)
    noise = rng.normal(0, 3, size=test.shape)
    dim = np.clip(.65 * test + noise, 0, 16)
    shifted = np.zeros_like(test); shifted[:, :, 1:] = test[:, :, :-1]
    domains = {"clean": test, "dim_noise": dim, "pixel_shift": shifted}
    for x in domains.values():
        np.testing.assert_array_equal(route(edge, fallback, x, None)[0], fallback.predict(full(x)))
    quality = {name: evaluate(edge, fallback, x, labels, thresholds) for name, x in domains.items()}
    return edge, fallback, threshold, domains, labels, dict(
        seed=SEED, fit=FIT_COUNT, calibration_count=CAL_COUNT, test_count=len(labels),
        data_sources={k: v[1] for k, v in FILES.items()},
        sklearn_test_exact_match=True, grid=GRID, alpha=ALPHA, risk=RISK,
        risk_gate=choice, empirical_gate=naive, calibration_grid=table, quality=quality)


def paired_latency(edge, fallback, threshold, images, *, batch_size, repetitions):
    """Both paths see identical inputs; input preparation is outside timing."""
    rng = np.random.default_rng(SEED + batch_size)
    # Exact same sequence used across conditions and for both inference paths.
    seq = [images[rng.choice(len(images), size=batch_size, replace=False)] for _ in range(repetitions)]
    direct = lambda x: fallback.predict(full(x))
    gated = lambda x: route(edge, fallback, x, threshold)
    # Warm inference paths, including NumPy and model call overhead.
    for x in seq[:32]:
        direct(x); gated(x)
    elapsed = {"direct_ms": [], "cascade_ms": []}
    accepted, total = 0, 0
    for i, x in enumerate(seq):
        methods = (("direct_ms",direct), ("cascade_ms",gated))
        if i % 2:
            methods = methods[::-1]
        for name, fn in methods:
            start = time.perf_counter_ns()
            result = fn(x)
            elapsed[name].append((time.perf_counter_ns() - start) / 1e6)
            if name == "cascade_ms":
                accepted += int(result[1].sum())
                total += len(x)
    def stats(v):
        return dict(mean=float(np.mean(v)), median=float(np.median(v)), p95=float(np.quantile(v, .95)),
                    images_per_second=float(1000 * batch_size / np.mean(v)))
    return dict(batch_size=batch_size, paired_trials=repetitions, accepted=accepted, total=total,
                direct=stats(elapsed["direct_ms"]), cascade=stats(elapsed["cascade_ms"]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--timing", action="store_true")
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        edge, fallback, threshold, domains, labels, report = fit_and_verify(args.data_dir)
        if args.timing:
            # Report warmed wall-clock observations, not deterministic timing.
            cpu = "unknown"
            try:
                cpu = next(x.split(":", 1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name"))
            except (OSError, StopIteration):
                pass
            report = dict(cpu=cpu, platform=platform.platform(), python=platform.python_version(),
                          package_versions=dict(numpy=np.__version__, scipy=scipy.__version__, sklearn=sklearn.__version__),
                          threads=1, threshold=threshold,
                          conditions={name: dict(single=paired_latency(edge, fallback, threshold, images, batch_size=1, repetitions=1024),
                                                 batch64=paired_latency(edge, fallback, threshold, images, batch_size=64, repetitions=128))
                                      for name, images in domains.items()})
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
