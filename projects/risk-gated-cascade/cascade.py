"""Offline selective inference experiment for handwritten inventory digits."""
import argparse
import json
import numpy as np
from scipy.stats import beta
from sklearn.datasets import load_digits
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC

GRID = (0.50, 0.65, 0.80, 0.90, 0.95, 0.98)
ALPHA = 0.05
RISK = 0.05


def pool(images):
    return images.reshape(-1, 4, 2, 4, 2).mean(axis=(2, 4)).reshape(-1, 16) / 16


def full(images):
    return images.reshape(-1, 64) / 16


def upper_bound(errors, count, alpha):
    """One-sided exact binomial upper confidence limit."""
    if not 0 <= errors <= count or not 0 < alpha < 1:
        raise ValueError('invalid binomial inputs')
    if count == 0 or errors == count:
        return 1.0
    return float(beta.ppf(1 - alpha, errors + 1, count - errors))


def calibrate(score, correct, conservative=True):
    if len(score) != len(correct):
        raise ValueError('score/label size mismatch')
    candidates = []
    for threshold in GRID:
        accepted = score >= threshold
        n = int(accepted.sum())
        k = int((~correct[accepted]).sum())
        bound = upper_bound(k, n, ALPHA / len(GRID))
        candidates.append(dict(threshold=threshold, n=n, errors=k, upper=bound))
    eligible = [c for c in candidates if c['n'] and (c['upper'] if conservative else c['errors'] / c['n']) <= RISK]
    choice = max(eligible, key=lambda c: (c['n'], -c['threshold'])) if eligible else None
    return choice, candidates


def edge_predict(model, images):
    p = model.predict_proba(pool(images))
    return model.classes_[np.argmax(p, axis=1)], p.max(axis=1)


def route(edge, fallback, images, threshold):
    pred, score = edge_predict(edge, images)
    accepted = score >= threshold if threshold is not None else np.zeros(len(images), dtype=bool)
    if (~accepted).any():
        pred[~accepted] = fallback.predict(full(images[~accepted]))
    return pred, accepted


def evaluate(edge, fallback, images, labels, thresholds):
    predictions, _ = edge_predict(edge, images)
    rows = {}
    for name, threshold in thresholds.items():
        pred, accepted = route(edge, fallback, images, threshold)
        n = int(accepted.sum())
        k = int((pred[accepted] != labels[accepted]).sum())
        rows[name] = dict(n=int(len(labels)), edge=n, edge_errors=k, total_errors=int((pred != labels).sum()),
                          edge_error_rate=(k / n if n else None), accuracy=float(np.mean(pred == labels)),
                          fallback_calls=int(len(labels) - n))
    rows['edge_only'] = dict(n=len(labels), edge=len(labels), edge_errors=int((predictions != labels).sum()), total_errors=int((predictions != labels).sum()), edge_error_rate=float(np.mean(predictions != labels)), accuracy=float(np.mean(predictions == labels)), fallback_calls=0)
    return rows


def experiment(seed):
    digits = load_digits()
    X, y = digits.images, digits.target
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(y))
    train, cal, test = order[:900], order[900:1350], order[1350:]
    edge = LogisticRegression(C=4, max_iter=1000).fit(pool(X[train]), y[train])
    fallback = SVC(C=10, gamma='scale').fit(full(X[train]), y[train])
    p, score = edge_predict(edge, X[cal])
    certified, table = calibrate(score, p == y[cal])
    naive, _ = calibrate(score, p == y[cal], False)
    choices = dict(always_fallback=None, fixed_90=.9,
                   empirical=None if naive is None else naive['threshold'],
                   risk_gate=None if certified is None else certified['threshold'])
    # Two prespecified synthetic perturbations to the same held-out images.
    noise = rng.normal(0, 3, size=X[test].shape)
    down = np.clip(.65 * X[test] + noise, 0, 16)
    shifted = np.zeros_like(X[test]); shifted[:,:,1:] = X[test][:,:,:-1]
    return dict(seed=seed, calibration=certified, naive=naive, calibration_grid=table,
                clean=evaluate(edge, fallback, X[test], y[test], choices),
                dim_noise=evaluate(edge, fallback, down, y[test], choices),
                pixel_shift=evaluate(edge, fallback, shifted, y[test], choices))


def aggregate(runs):
    out = {}
    for domain in ('clean', 'dim_noise', 'pixel_shift'):
        out[domain] = {}
        for name in runs[0][domain]:
            rows = [r[domain][name] for r in runs]
            n = sum(r['n'] for r in rows); accepted = sum(r['edge'] for r in rows)
            errors = sum(r['edge_errors'] for r in rows); tot_errors = sum(r['total_errors'] for r in rows)
            out[domain][name] = dict(total=n, edge=accepted, edge_errors=errors, total_errors=tot_errors,
                                     edge_risk=errors/accepted if accepted else None,
                                     fallback_share=(n-accepted)/n, accuracy=1-tot_errors/n,
                                     splits_above_target=sum(r['edge_error_rate'] is not None and r['edge_error_rate']>RISK for r in rows))
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--runs', type=int, default=20)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error('--runs must be >= 1')
    runs = [experiment(1230+i) for i in range(args.runs)]
    print(json.dumps(dict(config=dict(grid=GRID, risk=RISK, alpha=ALPHA, runs=args.runs),
                          aggregate=aggregate(runs), first_split=runs[0],
                          gated_splits=sum(r['calibration'] is not None for r in runs),
                          split_summary=[dict(seed=r['seed'], calibration=r['calibration'], naive=r['naive'],
                                              outcomes={domain: {name: {k: row[k] for k in ('n', 'edge', 'edge_errors', 'total_errors')}
                                                                 for name, row in r[domain].items()}
                                                        for domain in ('clean', 'dim_noise', 'pixel_shift')})
                                         for r in runs]), indent=2))

if __name__ == '__main__':
    main()
