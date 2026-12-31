# Detector results (E1-E6), 2026-12-29

Run: `python -m src.evaluation.run_detectors`. Full numbers: `experiments/metrics/detectors.json`.
Mean over 5 seeds; each seed rebuilds context, benign traffic and family splits. Request context is synthetic.

These are the results after benign searches were widened (generator `benign_v2`). Earlier results are
kept locally, outside the repository. The change also regrouped families and splits (328 to
356 families), so old and new numbers are not a controlled comparison.

| Detector | F1 (all test) | FPR (all) | F1 (original rows) | FPR (original rows) |
|---|---|---|---|---|
| Flag everything (baseline) | 0.255 | 1.000 | 0.716 | 1.000 |
| E1 rules, payload | 0.467 | 0.377 | 0.815 | 0.521 |
| Rules, context | 0.798 | 0.088 | 0.798 | 0.634 |
| E2 RF, payload | 0.581 | 0.045 | 0.605 | 0.232 |
| E3 RF, context | 0.744 | 0.044 | 0.744 | 0.317 |
| E4 XGBoost, payload | 0.639 | 0.062 | 0.698 | 0.224 |
| E5 XGBoost, context | 0.754 | 0.053 | 0.755 | 0.375 |
| E6 hybrid | 0.810 | 0.053 | 0.810 | 0.385 |
| E9 n-grams, payload | 0.751 | 0.058 | 0.766 | 0.375 |
| E10 n-grams, context | 0.740 | 0.048 | 0.745 | 0.330 |
| E11 n-grams + structure, payload | 0.666 | 0.050 | 0.674 | 0.331 |
| E12 n-grams + structure, context | 0.773 | 0.059 | 0.783 | 0.403 |

## What this supports
- Context raised mean F1 for RF (+0.16), XGBoost (+0.12) and combined inputs (+0.11).
- It is **not consistent per seed**: 4 of 10 bootstrap intervals for RF and XGBoost exclude zero, and
  1 of 5 for combined inputs.
- The hybrid is the best model on F1, slightly above context rules (0.798) and plain n-grams (0.751).

## What it does not support
- Context does not help the n-gram model (0.751 without, 0.740 with).
- Good detection on original rows: FPR there is 22-63%, and context models raise it compared with
  payload-only RF and XGBoost.
- A stable effect size. In the previous version of the benign traffic, combined inputs scored **lower**
  with context (0.71 to 0.65). The sign changed with the synthetic data alone.

## Threats to validity
- The rules were written after the raw data had been read. Their 1.0 recall is optimistic.
- Synthetic benign rows follow the schema by construction.
- Some original labels contradict the schema.

## Feature findings
Top permutation importance: code tokens (0.138), disallowed operator (0.111), punctuation (0.094).
Ablation F1 drops are all small: operator permission 0.020, keys/params 0.019, type mismatch 0.018,
endpoint/method 0.007.
