# Context-aware detection of MongoDB injection (BD-44, Team 19)

All numbers come from runs saved in `experiments/metrics/` on 2026-12-29. Request context and most
benign traffic are synthetic. See [methodology.md](methodology.md) and [architecture.md](architecture.md).

## Summary
| Question | Answer from this study |
|---|---|
| RQ1: does context help? | Usually on average, not reliably. XGBoost F1 0.64 to 0.75; 4 of 10 bootstrap comparisons clear. No gain for a text-only n-gram model. |
| RQ2: robust to variants? | Augmentation helps on variant families seen in training, not reliably on unseen ones. |
| RQ3: cost in the middleware? | About 1 ms median added per request. All 44 held-out original attacks are stopped, and 19 of 32 original benign rows are refused. |
| RQ4: scalability? | No clear gain up to 500,000 records on one laptop; pandas is faster below that and about equal there. |

**The central claim has weak and unstable support.** Widening the synthetic benign searches changed the
combined-input result from context lowering F1 (0.71 to 0.65) to raising it (0.67 to 0.77). The
conclusion depends on traffic the authors invented, which is the main limitation of this study.

## RQ1: context
Mean over 5 seeds; "original" is the 400-row dataset only.

| Detector | F1 all | FPR all | F1 original | FPR original |
|---|---|---|---|---|
| Flag everything | 0.26 | 1.00 | 0.72 | 1.00 |
| Rules, payload | 0.47 | 0.38 | 0.81 | 0.52 |
| Rules, context | 0.80 | 0.09 | 0.80 | 0.63 |
| Random Forest, payload | 0.58 | 0.05 | 0.61 | 0.23 |
| Random Forest, context | 0.74 | 0.04 | 0.74 | 0.32 |
| XGBoost, payload | 0.64 | 0.06 | 0.70 | 0.22 |
| XGBoost, context | 0.75 | 0.05 | 0.76 | 0.38 |
| Hybrid | 0.81 | 0.05 | 0.81 | 0.38 |
| Character n-grams, payload | 0.75 | 0.06 | 0.77 | 0.38 |
| Character n-grams, context | 0.74 | 0.05 | 0.74 | 0.33 |
| n-grams + structure, payload | 0.67 | 0.05 | 0.67 | 0.33 |
| n-grams + structure, context | 0.77 | 0.06 | 0.78 | 0.40 |

![F1](figures/detectors_f1.png)
![False-positive rate](figures/detectors_fpr.png)

- The hybrid scores highest, a little above context rules and the plain n-gram model.
- Context rules were written after reading the raw data. Treat them as optimistic.
- A text-only n-gram model (0.75) gains nothing from context.
- Every ablation drop is small (at most 0.02 F1). ![Ablation](figures/ablation.png)

## RQ2: adversarial variants
XGBoost with context, recall:

| Family | Unmutated | No augmentation | Family seen | Family held out |
|---|---|---|---|---|
| Operator swapping | 0.87 | 0.79 | 0.94 | 0.51 |
| `$or`/`$and` wrapping | 0.86 | 0.85 | 0.91 | 0.90 |
| Extra nesting | 0.86 | 0.86 | 0.98 | 0.98 |
| Encoding | 0.81 | 0.67 | 0.85 | 0.40 |
| Script rewriting | 0.87 | 0.76 | 0.77 | 0.71 |
| Schema-conforming | n/a | 0.70 | 0.70 | 0.70 |

![Robustness](figures/robustness.png)

- Decoding before inspection does more for encoding than augmentation (rules recall 0.63 to 1.00).
- Filters that match everything (`{"age": {"$gte": 0}}`) and regex denial of service are not detected.
  They need limits on values, which no model here learns.

## RQ3: middleware
The application blocks anything a rule flags, and the model may block more. On the test data the model
blocks nothing extra. Median time added is about 1 ms per request.

Held-out test rows (seed 42): 44 of 44 original attacks stopped, 19 of 32 original benign rows refused,
225 of 225 synthetic benign requests passed. Over 5 seeds the false-positive rate is 0.088, and 0.63 on
original benign rows. The detector table above describes the models in the study, not this policy.
Details: [results_middleware.md](results_middleware.md).

## RQ4: scale
![Time](figures/spark_time.png)
![Speed-up](figures/spark_speedup.png)

pandas is faster up to 250,000 records and the two are about equal at 500,000. Absolute times varied
by more than half between runs on this laptop. Speed-up stops at about 2 with 4 cores at 100,000
records. More generated log rows did not improve detection. Details:
[results_spark.md](results_spark.md).

## Limitations
1. Context is our own invention. On original rows, breaking the schema says little about the label.
2. Original rows are mostly database commands, not web requests.
3. The same author wrote the rules, the variants, the decoder and the benign generator.
4. Results are sensitive to the benign generator. The augmented model also refuses an ordinary age
   filter that its validation score does not reveal.
5. Small test sets; one machine; development server; one client; MongoDB without authentication.
6. Some survey references are unverified: [literature_check.md](literature_check.md).

## Conclusion
A working prototype with a reproducible pipeline: MongoDB structural features, schema context, a
hybrid model, middleware, batch analysis and dashboard. Context often improves models built on
structural features, but the size and even the sign of the effect depend on the synthetic traffic.
A stronger study needs real web request logs with real context, and benign traffic from a source
other than the authors.

## Future work
Value limits in schemas; broader benign traffic; real request logs; combined-operator attacks in training; a real Spark cluster on Linux.
