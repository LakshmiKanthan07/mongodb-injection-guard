# Reproducing the experiments

Needs the dataset in `data/raw/` (not included; see the README) and JDK 17 for Spark.

Run from the project folder, in this order. Each command writes to `experiments/metrics/`.

| Step | Command (prefix `.\.venv\Scripts\python.exe`) | Time on a 16-core laptop |
|---|---|---|
| Dataset | `-m src.data.build` | seconds |
| Detectors E1-E6 | `-m src.evaluation.run_detectors` | about 2 min |
| Robustness E7-E8 | `-m src.evaluation.run_adversarial` | about 2 min |
| Text baseline E9-E10 | `-m src.evaluation.run_text_baseline` | about 1 min |
| Combined baseline E11-E12 | `-m src.evaluation.run_combined` | under 1 min |
| Deployed model | `-m src.detection.train` | about 1 min |
| Latency | `-m scripts.measure_latency` | about 3 min |
| Spark check | `-m scripts.spark_check` | about 1 min |
| Spark benchmark | `-m src.bigdata.benchmark` | about 30 min |
| Figures | `-m scripts.make_figures` | seconds |

