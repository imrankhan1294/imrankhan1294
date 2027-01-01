"""Decompose a previously reported feature-grid shift. No threshold selection on test."""
import argparse
import json
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from cascade import edge_predict, full, route
from cohort_benchmark import fit_and_verify


def controls(images):
    shifted = np.zeros_like(images)
    shifted[:, :, 1:] = images[:, :, :-1]
    clipped = images.copy()
    clipped[:, :, -1] = 0
    restored = np.zeros_like(images)
    restored[:, :, :-1] = shifted[:, :, 1:]
    np.testing.assert_array_equal(restored, clipped)
    return clipped, shifted, restored


def paired(left, right):
    return {
        "both_correct": int((left & right).sum()),
        "left_only_correct": int((left & ~right).sum()),
        "right_only_correct": int((~left & right).sum()),
        "both_wrong": int((~left & ~right).sum()),
    }


def diagnose(data_dir):
    edge, fallback, threshold, domains, labels, baseline = fit_and_verify(data_dir)
    if threshold != .65:
        raise ValueError("Published threshold was 0.65; refusing to change it.")
    original = domains["clean"]
    clipped, shifted, restored = controls(original)
    np.testing.assert_array_equal(shifted, domains["pixel_shift"])
    lossless = np.all(original[:, :, -1] == 0, axis=1)
    np.testing.assert_array_equal(original[lossless], restored[lossless])
    results = {}
    for name, images in {"original": original, "clip": clipped, "shift": shifted, "inverse": restored}.items():
        cheap, _ = edge_predict(edge, images)
        direct = fallback.predict(full(images))
        cascade, accept = route(edge, fallback, images, threshold)
        results[name] = {"cheap": cheap == labels, "direct": direct == labels,
                         "cascade": cascade == labels, "accepted": accept}
    for key in results["inverse"]:
        np.testing.assert_array_equal(results["inverse"][key], results["clip"][key])

    def report_subset(mask):
        def stats(r):
            accepted = r["accepted"][mask]
            return dict(rows=int(mask.sum()), accepted=int(accepted.sum()),
                        accepted_errors=int((accepted & ~r["cheap"][mask]).sum()),
                        **{k+"_correct": int(r[k][mask].sum()) for k in ("cheap", "direct", "cascade")})
        contrasts = {"original_to_clip": ("original", "clip"),
                     "clip_to_shift": ("clip", "shift"),
                     "original_to_shift": ("original", "shift")}
        return dict(arms={name: stats(r) for name, r in results.items()},
                    paired={name: {k: paired(results[a][k][mask], results[b][k][mask])
                              for k in ("cheap", "direct", "cascade")}
                            for name, (a, b) in contrasts.items()})

    return dict(threshold=threshold, rows=len(labels), border_nonzero=int((~lossless).sum()),
                border_zero=int(lossless.sum()), input_sha256=baseline["data_sources"],
                inverse_equals_clip=True, full=report_subset(np.ones(len(labels), dtype=bool)),
                border_zero_subset=report_subset(lossless),
                border_nonzero_subset=report_subset(~lossless))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    with threadpool_limits(limits=1):
        print(json.dumps(diagnose(parser.parse_args().data_dir), indent=2))
