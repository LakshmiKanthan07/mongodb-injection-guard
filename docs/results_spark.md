# Batch processing results (RQ4), 2026-12-29

Run: `python -m src.bigdata.benchmark`. Numbers: `experiments/metrics/spark.json`.
Machine: 16 logical cores, 23.4 GB RAM, Windows, PySpark 4.3.0. **Spark `local[*]` on one laptop, not a cluster.**

## Pipeline
Seeded synthetic logs (about 15% malicious, 0.5% malformed, 0.5% duplicate ids), then: ingest, validate
and deduplicate, decode, extract features, score with the deployed model, export Parquet, aggregate.
pandas runs the same functions in one process for comparison.

## Time and memory (median of 3 runs)
| Records | Spark | pandas | Spark records/s | pandas records/s | Spark peak MB | pandas peak MB |
|---|---|---|---|---|---|---|
| 10,000 | 40.6 s | 1.0 s | 247 | 10,152 | 3,162 | 2,290 |
| 50,000 | 41.4 s | 4.8 s | 1,207 | 10,397 | 2,762 | 2,389 |
| 100,000 | 42.6 s | 11.0 s | 2,348 | 9,081 | 3,162 | 2,930 |
| 250,000 | 46.1 s | 24.5 s | 5,424 | 10,216 | 4,085 | 4,176 |
| 500,000 | 45.5 s | 48.6 s | 10,984 | 10,290 | 5,086 | 5,897 |

## What this shows
- **Spark and pandas are about equal at 500,000 records; pandas is much faster below that.**
- Spark has a large fixed cost. On this platform every Python task starts a new interpreter.
- **Absolute times vary a lot between runs on this laptop.** Three full runs gave, at 500,000 records,
  Spark / pandas: 28 / 35 s, 28 / 28 s and 46 / 49 s. Do not quote a single run as a speed result.
- Speed-up over one core at 100,000 records: 1.6 with 2 cores, 1.9 with 4, no further gain to 16
  (84.1, 53.6, 43.4, 44.2, 45.5 s).

## Does more log data improve detection?
XGBoost trained on samples of a generated log, tested on held-out families (validation and test
shapes excluded):

| Training rows | Distinct feature vectors | F1 payload | F1 context |
|---|---|---|---|
| 1,000 | 402 | 0.75 | 0.74 |
| 5,000 | 1,043 | 0.70 | 0.82 |
| 20,000 | 2,059 | 0.68 | 0.72 |
| 100,000 | 3,622 | 0.63 | 0.71 |
| 300,000 | 4,551 | 0.63 | 0.74 |

**No.** The generator repeats a limited set of shapes, so more rows add few new examples. Volume here
tests processing speed, not learning. Do not claim that big data improved accuracy.

## Windows notes
- Spark's own file readers and writers need `winutils.exe`, which was not installed. Workers read and
  write Parquet with PyArrow instead.
- PySpark warns that it does not fully support pandas 3 (3.1.2 is installed). The check and benchmark ran.
