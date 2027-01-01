# Cross-writer cohort audit: when confidence doesn't transfer

A second evaluation uses the original UCI train/test partition rather than repeatedly splitting scikit-learn's digits. The question is practical: does a gate calibrated on one sample population continue to save work without unacceptable quality loss when an inventory scanner sees other writers?

## Protocol

Alpaydin, E. & Kaynak, C. (1998), [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49), UCI Machine Learning Repository, CC BY 4.0. The original training partition contains 3,823 images contributed by 30 writers; the separate test partition has 1,797 images from 13 different writers. The data files do not carry individual writer IDs, so we cannot perform writer-level calibration, bootstrap writers, or assert sample independence. The code checks each file's SHA-256 fingerprint, shape and valid ranges, then confirms the test image and label arrays exactly match sklearn's digits. **The test cohort was previously used in this lab's random-split experiment: this is not a never-seen holdout or a new independent evaluation of the research idea.** It is held out from fitting and threshold selection in this particular run.

Use a pre-fixed seed of 1230, partition only the original training file into 2,700 fit and 1,123 calibration rows, and retain the previous models, six thresholds, 5% conditional-error target, Bonferroni-adjusted exact binomial bound, and synthetic perturbations. Do not choose thresholds using the test results. No writer-level independence assumption is justified by this experiment.

## Results: failed transfer, despite fewer fallback calls

Calibration selected threshold 0.65: 26 errors in 930 accepted rows, with a 4.37% adjusted upper bound under the previous independent-sampling assumption.

| Test domain | Accepted edge errors | Cascade accuracy | Direct SVM accuracy | Fallback calls avoided |
| --- | ---: | ---: | ---: | ---: |
| Clean | **79 / 1,405 (5.62%)** | 94.49% | 97.77% | 78.19% |
| Dim + noise | **233 / 898 (25.95%)** | 76.07% | 83.03% | 49.97% |
| One-column feature-grid shift | **283 / 1,159 (24.42%)** | 66.67% | 58.93% | 64.50% |

Even clean scans now exceed the 5% target, despite a passing calibration bound. This is a failure of transfer, not a refutation of the mathematical bound under its assumptions. The previous random-split result mixed writers; the new fit/calibration population is from a different set of writers than the test. We cannot attribute the entire difference to writer shift or claim a writer-level guarantee. The 0.90 fixed-confidence comparison on clean images gets 14 / 935 edge errors (1.50%) and 97.38% overall accuracy, but choosing it after examining this test would not establish a new valid guarantee. The perturbed tests also invalidate automatic acceptance; the fallback is itself poor under the feature-grid shift. A real deployment should block unvalidated auto-acceptance, collect labeled examples from the target setting and evaluate on a separately reserved set.

The shift moves one column of the 8×8 block-count feature grid, not one original bitmap pixel; it also clips border content. See the [paired shift diagnostic](SHIFT.md) for controlled comparisons.

## Measured CPU cost, not just avoided calls

Both paths see identical raw inputs using pre-fit models. The direct baseline calls only the SVM (including feature conversion), not the cascade with a forced fallback. The latter still incurs the cheap model. Predictions from forced fallback and direct SVM are checked for exact equality. After 32 paired warmups we alternate AB/BA ordering for 1,024 single-image trials and 128 fixed 64-image batch trials per domain. Timing uses monotonic wall-clock nanoseconds, with BLAS/OMP and threadpool limits set to 1. Input selection and preparation are outside timing; conversion and prediction are inside. Test batches sample from the same 1,797 images, and reuse images across trials; these are not additional independent test examples.

Two full timing runs on the same shared AMD EPYC 9V74 cloud CPU, Python 3.12.16, show the variability:

| Domain | Single median direct / cascade, run 1 (ms) | Run 2 (ms) | Batch64 throughput ratio, run 1 / 2 |
| --- | ---: | ---: | ---: |
| Clean | 0.116 / 0.107 | 0.096 / 0.082 | 2.36× / 2.64× |
| Dim + noise | 0.090 / 0.124 | 0.096 / 0.157 | 1.44× / 1.46× |
| Feature-grid shift | 0.109 / 0.124 | 0.104 / 0.147 | 1.90× / 1.83× |

On clean input, single-image p95 was 0.863 / 0.784 ms in run 1 and 0.263 / 0.318 ms in run 2 (direct / cascade). A median improvement is not a consistent tail latency win. Clean batch throughput improved, but the edge error target failed; speed is not permission to deploy. Batch throughput is computed from completed images divided by elapsed batch time, not an individual request latency. Shared host scheduling, cache and hardware differ across runs and environments. No claims about production throughput, real scanners, cloud bills, networks, GPU performance or superiority to the literature.

## Reproduce

From this project folder, with the existing pinned requirements installed (Python 3.12):

```bash
mkdir -p data
curl -fL https://archive.ics.uci.edu/ml/machine-learning-databases/optdigits/optdigits.tra -o data/optdigits.tra
curl -fL https://archive.ics.uci.edu/ml/machine-learning-databases/optdigits/optdigits.tes -o data/optdigits.tes
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m unittest -v test_cascade.py test_cohort_benchmark.py
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python cohort_benchmark.py --data-dir data > reproduced-cohort.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python cohort_benchmark.py --data-dir data --timing > local-timing.json
```

The dataset is downloaded from its original publisher, not included in this repository. Two independent quality runs produced byte-identical JSON on this environment (SHA-256 `e6c60a95c48bd535e931cb25627bfdc6679c062870ef3ca53817de61545e24e0`). Timing is intentionally separate because it is nondeterministic. [Quality counts and calibration trace](cohort.json), [timing run 1](timing.json), and [timing run 2](timing-repeat.json) preserve the observed values. Ten tests passed; the two new tests check source fingerprint rejection and paired/alternating timing with identical input batches. The full cohort run checks original split sizes, image/label matches, disjoint fit/calibration and direct prediction equivalence.

Research context: [Learn then Test](https://arxiv.org/abs/2110.01052) motivates the fixed-grid risk testing, and [Reliable Inference in Edge-Cloud Model Cascades via Conformal Alignment](https://arxiv.org/abs/2510.17543v3), revised August 2026, examines prediction-set coverage in edge-cloud systems. This experiment addresses class-label error conditional on acceptance with two local classifiers, not the paper's conformal alignment algorithm.
