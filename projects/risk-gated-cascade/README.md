# Risk-gated edge inference

**Can a cheap classifier handle routine images while escalating uncertain reads to a stronger model?** This experiment models a handheld scanner reading inventory digits. It uses public handwritten digit images as a proxy, not actual warehouse images. Both classifiers run locally; there is no cloud endpoint or external inference service.

```text
8×8 digit → 4×4 pooled features → logistic classifier
                                     │
                           confidence ≥ calibrated gate?
                               yes │         │ no
                             accept       8×8 RBF SVM
                               └───── final label ─────┘
```

## Follow-up audit (December 31, 2026)

[Cross-writer cohort and measured CPU latency](COHORT.md): the original UCI distribution exposes a clean-test **5.62%** accepted edge error, above the intended 5% target. Clean batch throughput improved by 2.36–2.64× across two timed runs, yet quality failed; the gate is not cleared for deployment.

## Follow-up audit (January 1, 2027)

[Paired shift diagnosis](SHIFT.md): on the same frozen test cohort, clipping the rightmost column alone costs one net correct prediction. Shifting the remaining content costs 499. The effect persists on images with an empty right border. This is a diagnostic of the fixed synthetic stress, not a new validation or mitigation.

## Measured results

Twenty deterministic random splits of the [scikit-learn digits dataset](https://scikit-learn.org/stable/modules/generated/sklearn.datasets.load_digits.html), seeds 1230–1249, each with 900 training, 450 calibration and 447 held-out images. These are **8,940 repeated test observations, not 8,940 distinct images**. Each split fits both classifiers on the same training set. The gate sees only calibration labels; the test set is never used to choose it. The fixed threshold and empirical threshold baselines use the same models and splits.

| Clean held-out results | Edge decisions | Edge errors / accepted | End-to-end accuracy | Fallback invoked | Splits above 5% edge error |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always fallback | 0 | — | 98.81% | 100% | — |
| Fixed 0.90 confidence | 3,320 | 14 / 3,320 (0.42%) | 98.72% | 62.86% | 0/20 |
| Empirical 5% gate | 6,081 | 212 / 6,081 (3.49%) | 96.81% | 31.98% | 5/20 |
| **Risk gate** | **4,788** | **54 / 4,788 (1.13%)** | **98.36%** | **46.44%** | **0/20** |
| Always edge | 8,940 | 1,183 / 8,940 (13.23%) | 86.77% | 0% | 20/20 |

The risk gate avoids 53.56% of fallback invocations relative to always using the SVM, and incurs 41 additional incorrect labels (0.46 percentage points of accuracy). The empirical rule offloads less, but exceeds the edge error target on five clean test splits. The fallback rate is an invocation-count proxy, not measured latency, FLOPs, money or energy; the edge model still executes on every cascade call.

## What changes when scans drift?

The same held-out inputs are perturbed, with no retuning of the gate. A dim/noisy scan scales pixel intensity by 0.65 and adds Gaussian noise (standard deviation 3, clipped to 0–16); the shift moves the 8×8 feature grid one column right, fills the left column with zero, and discards the last column. Each grid cell summarizes a 4×4 block of the original normalized 32×32 bitmap ([UCI dataset](https://doi.org/10.24432/C50P49)); this is not a raw-pixel translation. These are deliberately synthetic stresses.

| Input | Risk gate edge error | Splits above 5% | Risk gate accuracy | Always-fallback accuracy | Fallback invoked |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 1.13% | 0/20 | 98.36% | 98.81% | 46.44% |
| Dim + noise | 4.70% | 5/20 | 86.16% | 86.53% | 82.39% |
| Shift right | **21.70%** | **20/20** | 61.43% | 53.36% | 58.56% |

A gate that works on clean samples is not proof of reliability after a scanner is moved. Shifting the image breaks both models, and escalating alone does not repair the inputs. The translated results are a failure, even though the cascade is more accurate than the fallback alone. In a real workflow, monitor input drift, review low-quality reads, and collect new labeled calibration samples before restoring automatic acceptance. No field or deployment result is claimed.

## Why the threshold is risk-aware

Freeze the fitted models and six candidate confidence thresholds (`0.50, 0.65, 0.80, 0.90, 0.95, 0.98`) before calibration. For threshold t, let n count the calibration examples accepted by the edge model and k count incorrect accepted labels. Compute the one-sided exact binomial upper limit `Beta.ppf(1 - 0.05/6, k + 1, n - k)` (1 when n=0 or k=n). Select the threshold with the largest acceptance count among bounds no larger than 0.05; otherwise use the fallback for all inputs. For example, seed 1230 selected 0.8: 3/251 calibration errors and a 4.04% adjusted upper bound. With independently sampled calibration examples from a stable distribution and fixed models/grid, a union bound controls the probability of erroneously certifying any candidate whose true conditional edge error exceeds 5% at 5%. This controls error among accepted edge predictions, not overall cascade risk or a particular class. Dataset sampling, writer dependence, distribution change, retuning and repeated overlapping splits limit interpretation; there is no universal finite-sample guarantee across those shifted tests. Zero accepted samples are not evidence of safety.

## Reproduce

Python 3.12.16, NumPy 2.3.5, SciPy 1.17.0 and scikit-learn 1.8.0 were used. The dataset is provided by scikit-learn; no private data or copied model weights are included.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m unittest -v test_cascade.py
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python cascade.py --runs 20 > reproduced.json
```

[`results.json`](results.json) includes aggregate counts, one complete calibration-grid trace and per-split counts. Eight tests check the exact binomial bound against the binomial CDF, tiny/empty calibration, maximum eligible coverage, mixed routing with a spy fallback and end-to-end count invariants. Two independent full CPU reruns produced identical JSON on the tested environment. Cross-platform floating-point determinism has not been established.

## Research context

- Angelopoulos et al., [Learn then Test](https://arxiv.org/abs/2110.01052), provides the multiple-testing risk-control perspective. This implementation uses a straightforward Bonferroni exact-binomial selector, not the authors' code.
- Huang et al., [Reliable Inference in Edge-Cloud Model Cascades via Conformal Alignment](https://arxiv.org/abs/2510.17543v3) (August 2026 revision), studies alignment of prediction sets to cloud distributions. This lab instead evaluates class-label error conditional on acceptance and does not reproduce their experiments or method.
- Chen et al., [FrugalGPT](https://arxiv.org/abs/2305.05176), motivates model cascades as a way to manage inference spend. This project tests image-classifier invocation counts, not LLM dollar costs.
