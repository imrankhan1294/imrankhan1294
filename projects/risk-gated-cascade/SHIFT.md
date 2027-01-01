# What actually failed under a one-column feature shift?

This follow-up to [the fixed-cohort benchmark](COHORT.md) uses the **same** UCI Optical Recognition of Handwritten Digits files, split, models and 0.65 threshold. The original training file contains 3,823 images and the original test file contains 1,797; the latter was already used in the previous benchmark. This is a descriptive paired diagnosis, not new independent validation or a threshold search.

Each 8 × 8 cell summarizes a 4 × 4 block of a normalized 32 × 32 bitmap ([UCI source](https://doi.org/10.24432/C50P49)). The previous "pixel_shift" stress writes a zero left column, shifts the grid one column right, and discards the last column. It is not a one-raw-pixel translation.

## Fixed controls

- Original.
- Clip only: set original last column to zero.
- Shift right one feature-grid column with zero padding.
- Inverse: shift the third arm left with zero padding. By construction, it is identical to clip only, not necessarily the original.

The inverse matched the clipped input exactly on **all 1,797** images, and both models and routing produced identical correctness and acceptance on those two arms. Of the original images, **221** had a nonzero last column; **1,576** lost no feature intensity under the shift.

| Arm | Edge accepted | Edge errors (among accepted) | Cheap correct | Direct SVM correct | Cascade correct |
|---|---:|---:|---:|---:|---:|
| Original | 1,405 | 79 | 1,570 | 1,757 | 1,698 |
| Clip only | 1,400 | 80 | 1,573 | 1,757 | 1,697 |
| Shift | 1,159 | 283 | 1,119 | 1,059 | 1,198 |
| Inverse | 1,400 | 80 | 1,573 | 1,757 | 1,697 |

All accuracy counts are out of 1,797. Border clipping alone cost the cascade one net correct image: two correct-to-wrong reversals and one wrong-to-correct. Position change with the same remaining content cost 499 net correct images (535 correct-to-wrong, 36 wrong-to-correct). On the *lossless-border* subset alone, the cascade fell from 1,495/1,576 (94.86%) to 1,053/1,576 (66.81%); 475 previously correct examples became wrong and 33 previously wrong examples became correct. The direct SVM fell from 1,548/1,576 to 929/1,576. This identifies position sensitivity under this fixed grid transformation, rather than border loss alone, as the dominant observed failure in this test. It does not establish that real acquisition failures have the same distribution or that inverse translation is a reliable preprocessing remedy.

The JSON includes paired correctness matrices for cheap-only, direct SVM and the cascade, along with accepted counts and errors for the entire cohort and both border subsets. We do not retune the gate or claim its error target holds. A later writer-disjoint study should freeze alignment/preprocessing before assessment. NIST SD19's writer-organized segmented character archive is a candidate; source overlap and feature compatibility have not been established.

## Reproduce

With the existing pinned requirements and hash-verified source files (see [download instructions](COHORT.md#reproduce)):

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m unittest discover -v
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python shift_diagnostic.py --data-dir data > reproduced-shift.json
```

Source: Alpaydin, E. & Kaynak, C. (1998), Optical Recognition of Handwritten Digits (UCI), CC BY 4.0, DOI 10.24432/C50P49. No new data collection, training-set modification, timing claim or production deployment.
