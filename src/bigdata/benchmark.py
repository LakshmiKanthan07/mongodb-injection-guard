"""Scalability of the batch pipeline, and detection quality against training-log size.

Run: python -m src.bigdata.benchmark
"""
import json
import os
import platform
import shutil
import threading
import time

import numpy as np
import pandas as pd
import psutil
import pyspark
from xgboost import XGBClassifier

from src import config
from src.bigdata.pipeline import FEATURES, pandas_process, spark_generate, spark_process
from src.bigdata.session import spark_session
from src.data.build import build, shape
from src.evaluation.run_detectors import pick_threshold, scores
from mongoguard.canonical import canonicalise
from src.features.extract import extract

SIZES = (10_000, 50_000, 100_000, 250_000, 500_000)
CORES = (1, 2, 4, 8, 16)
REPEATS = 3
SPEEDUP_SIZE = 100_000
TRAIN_SIZES = (1_000, 5_000, 20_000, 100_000, 300_000)
WORK = config.PROCESSED / "spark"
OUT = config.ROOT / "experiments/metrics/spark.json"


class PeakMemory:
    """Peak resident memory of this process and everything it started (JVM and workers), in MB."""

    def __enter__(self):
        self.peak, self.done = 0, threading.Event()
        self.thread = threading.Thread(target=self._watch, daemon=True)
        self.thread.start()
        return self

    def _watch(self):
        me = psutil.Process()
        while not self.done.wait(0.25):
            total = 0
            for process in [me, *me.children(recursive=True)]:
                try:
                    total += process.memory_info().rss
                except psutil.Error:
                    pass
            self.peak = max(self.peak, total / 2**20)

    def __exit__(self, *exc):
        self.done.set()
        self.thread.join()


def summary(runs: list[dict], n: int) -> dict:
    totals = [sum(r["seconds"].values()) for r in runs]
    return {"total_seconds": [round(float(np.median(totals)), 2), round(min(totals), 2), round(max(totals), 2)],
            "records_per_second": round(n / float(np.median(totals))),
            "stage_seconds": {k: round(float(np.median([r["seconds"][k] for r in runs])), 2)
                              for k in runs[0]["seconds"]},
            "peak_memory_mb": round(max(r["peak_mb"] for r in runs)),
            **{k: runs[0][k] for k in ("rows_read", "rows_invalid", "rows_duplicate", "rows_processed")}}


def measured(job) -> dict:
    with PeakMemory() as memory:
        result = job()
    return {**result, "peak_mb": memory.peak}


def quality_by_size(features: pd.DataFrame) -> list[dict]:
    """Train on growing samples of the exported log features; test on the fixed family-held-out set."""
    records = [canonicalise(r) for r in build()]
    held = {json.dumps(shape(r["params"]), sort_keys=True) for r in build() if r["split"] != "train"}
    # No training row may share a family or a request shape with validation or test.
    pool = features[features.split.isin(["train", "generated"]) & ~features["shape"].isin(held)]
    sets = {s: [r for r in records if r["split"] == s] for s in ("validation", "test")}
    out = []
    for n in TRAIN_SIZES:
        if n > len(pool):
            break
        sample = pool.sample(n, random_state=config.SEED)
        row = {"training_rows": n, "distinct_feature_vectors": int(len(sample[list(FEATURES)].drop_duplicates()))}
        for mode, context in (("payload", False), ("context", True)):
            names = [f for f in FEATURES if context or not f.startswith("ctx_")]
            y = sample.label.to_numpy()
            model = XGBClassifier(n_estimators=200, max_depth=4, learning_rate=0.1, random_state=config.SEED,
                                  scale_pos_weight=(y == 0).sum() / (y == 1).sum()).fit(sample[names].to_numpy(), y)
            prob, truth = {}, {}
            for split, rows in sets.items():
                x = np.array([[extract(r, context)[f] for f in names] for r in rows])
                prob[split], truth[split] = model.predict_proba(x)[:, 1], np.array([r["label"] for r in rows])
            result = scores(truth["test"], prob["test"] >= pick_threshold(truth["validation"], prob["validation"]))
            row[mode] = {k: round(result[k], 4) for k in ("precision", "recall", "f1", "fpr")}
        out.append(row)
    return out


def save(report):
    OUT.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    report = {"machine": {"processor": platform.processor(), "logical_cores": os.cpu_count(),
                          "ram_gb": round(psutil.virtual_memory().total / 2**30, 1), "python": platform.python_version(),
                          "pyspark": pyspark.__version__, "mode": "Spark local[*] on one Windows laptop, not a cluster; every Python task starts a new interpreter"},
              "repeats": REPEATS, "values": "total_seconds is [median, min, max]", "sizes": {}, "speedup": {}}
    spark = spark_session("*")
    spark_generate(spark, 10_000, WORK / "warmup")
    spark_process(spark, WORK / "warmup", WORK / "warmup_out")  # warm-up, not recorded
    for n in SIZES:
        raw = WORK / f"raw_{n}"
        started = time.perf_counter()
        assert spark_generate(spark, n, raw) == n
        generation = time.perf_counter() - started
        runs = [measured(lambda: spark_process(spark, raw, WORK / f"features_{n}")) for _ in range(REPEATS)]
        entry = {"generation_seconds": round(generation, 2), "spark": summary(runs, n),
                 "aggregates": runs[-1]["aggregates"]}
        baseline = [measured(lambda: pandas_process(raw, WORK / f"pandas_{n}")) for _ in range(REPEATS)]
        entry["pandas"] = summary(baseline, n)
        assert entry["pandas"]["rows_processed"] == entry["spark"]["rows_processed"]
        report["sizes"][n] = entry
        save(report)
        print(n, "spark", entry["spark"]["total_seconds"], "pandas", entry["pandas"]["total_seconds"], flush=True)
        shutil.rmtree(WORK / f"pandas_{n}", ignore_errors=True)
    spark.stop()

    for cores in CORES:
        spark = spark_session(cores)
        raw = WORK / f"raw_{SPEEDUP_SIZE}"
        spark_process(spark, WORK / "warmup", WORK / "warmup_out")
        runs = [measured(lambda: spark_process(spark, raw, WORK / "speedup_out")) for _ in range(REPEATS)]
        report["speedup"][cores] = summary(runs, SPEEDUP_SIZE)
        save(report)
        print("cores", cores, report["speedup"][cores]["total_seconds"], flush=True)
        spark.stop()

    features = pd.concat([pd.read_parquet(f) for f in (WORK / f"features_{SIZES[-1]}").glob("*.parquet")],
                         ignore_index=True).sort_values("request_id")
    report["quality_by_training_size"] = quality_by_size(features)
    save(report)
    for row in report["quality_by_training_size"]:
        print(row, flush=True)
    for name in ("warmup", "warmup_out", "speedup_out"):
        shutil.rmtree(WORK / name, ignore_errors=True)
    print("done")
