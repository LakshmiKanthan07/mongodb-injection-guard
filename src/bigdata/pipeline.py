"""Generate, validate, clean, score, export and aggregate request logs with PySpark or pandas."""
import json
import shutil
import time
from functools import partial
from pathlib import Path

import pandas as pd

from src.bigdata.logs import attack_pool, log_row, write_part
from src.detection.detector import Detector
from mongoguard.canonical import canonicalise
from src.features.extract import extract
from src.features.schemas import ENDPOINTS

RAW = ("request_id string, timestamp timestamp, endpoint string, method string, params string, "
       "label long, family_id string, split string, shape string")
FEATURES = tuple(extract({"endpoint": "/login", "method": "POST", "params": {}}, context=True))
SLIM = "endpoint string, hour long, label long, blocked boolean, operator_list string"
PARTITIONS = 16  # one Python task per logical core: on Windows every task starts a new interpreter
METHODS = sorted({m for s in ENDPOINTS.values() for m in s["methods"]})
_detector = None


def fresh(folder: Path) -> Path:
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    return folder


def score_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Features and verdicts for validated rows, using the same code as the middleware."""
    global _detector
    _detector = _detector or Detector()
    records = [canonicalise({"endpoint": e, "method": m, "params": json.loads(p)})
               for e, m, p in zip(frame.endpoint, frame.method, frame.params)]
    verdicts = _detector.decide_batch(records)
    features = pd.DataFrame([extract(r, context=True) for r in records], columns=list(FEATURES), dtype=float)
    out = frame.reset_index(drop=True).copy()
    out["blocked"] = [v["blocked"] for v in verdicts]
    out["score"] = [v["score"] for v in verdicts]
    out["rules"] = [",".join(v["rules"]) for v in verdicts]
    out["operator_list"] = [",".join(n[3:] for n in FEATURES if n.startswith("op_") and row[n])
                        for row in features.to_dict("records")]
    return pd.concat([out, features], axis=1)


def is_object(text) -> bool:
    try:
        return isinstance(json.loads(text), dict)
    except (ValueError, TypeError, RecursionError):
        return False


# ---------------------------------------------------------------- Spark

def _generate(batches, n, partitions, folder, pool):
    for batch in batches:
        for index in batch.id:
            frame = pd.DataFrame([log_row(i, pool) for i in range(index, n, partitions)])
            write_part(frame, folder)
            yield pd.DataFrame({"rows": [len(frame)]})


def spark_generate(spark, n: int, folder: Path, partitions: int = PARTITIONS) -> int:
    job = partial(_generate, n=n, partitions=partitions, folder=str(fresh(folder)), pool=attack_pool())
    rows = spark.range(partitions, numPartitions=partitions).mapInPandas(job, "rows long").collect()
    return sum(r.rows for r in rows)


def _read(batches, files):
    for batch in batches:
        for index in batch.id:
            yield pd.read_parquet(files[index])


def slim(scored: pd.DataFrame) -> pd.DataFrame:
    """The few columns the aggregates need; everything else is already in the exported Parquet."""
    return pd.DataFrame({"endpoint": scored.endpoint, "hour": scored.timestamp.dt.hour, "label": scored.label,
                         "blocked": scored.blocked, "operator_list": scored.operator_list})


def _score_export(batches, folder):
    for batch in batches:
        scored = score_frame(batch)
        write_part(scored, folder)
        yield slim(scored)


def spark_process(spark, source: Path, target: Path) -> dict:
    from pyspark.sql import functions as F
    from pyspark.storagelevel import StorageLevel

    seconds, started = {}, time.perf_counter()

    def lap(stage):
        nonlocal started
        seconds[stage], started = time.perf_counter() - started, time.perf_counter()

    files = sorted(map(str, source.glob("*.parquet")))
    raw = spark.range(len(files), numPartitions=len(files)).mapInPandas(partial(_read, files=files), RAW)
    raw = raw.persist(StorageLevel.MEMORY_AND_DISK)
    total = raw.count()
    lap("ingest")

    valid = raw.filter(F.col("endpoint").isin(list(ENDPOINTS)) & F.col("method").isin(METHODS)
                       & F.col("label").isin(0, 1)
                       & F.from_json("params", "map<string,string>").isNotNull()
                       & F.get_json_object("params", "$").isNotNull()
                       & F.col("params").endswith("}"))
    clean = valid.dropDuplicates(["request_id"]).persist(StorageLevel.MEMORY_AND_DISK)
    kept, well_formed = clean.count(), valid.count()
    lap("validate_clean")

    job = partial(_score_export, folder=str(fresh(target)))
    scored = clean.coalesce(PARTITIONS).mapInPandas(job, SLIM).persist(StorageLevel.MEMORY_AND_DISK)
    exported = scored.count()
    lap("features_detection_export")

    def table(frame):
        return [r.asDict() for r in frame.collect()]

    verdicts = table(scored.groupBy("label", "blocked").count().orderBy("label", "blocked"))
    aggregates = {
        "verdicts": verdicts,
        "by_endpoint": table(scored.groupBy("endpoint", "blocked").count().orderBy("endpoint", "blocked")),
        "by_hour": table(scored.groupBy("hour")
                         .agg(F.count("*").alias("requests"), F.sum(F.col("blocked").cast("int")).alias("blocked"))
                         .orderBy("hour")),
        "by_operator": table(scored.select(F.explode(F.split("operator_list", ",")).alias("operator"), "blocked")
                             .filter(F.col("operator") != "").groupBy("operator", "blocked").count()
                             .orderBy("operator", "blocked")),
    }
    lap("aggregate")
    spark.catalog.clearCache()
    return {"rows_read": total, "rows_invalid": total - well_formed, "rows_duplicate": well_formed - kept,
            "rows_processed": exported, "seconds": seconds, "aggregates": aggregates}


# ---------------------------------------------------------------- pandas, same work in one process

def pandas_process(source: Path, target: Path) -> dict:
    seconds, started = {}, time.perf_counter()

    def lap(stage):
        nonlocal started
        seconds[stage], started = time.perf_counter() - started, time.perf_counter()

    raw = pd.concat([pd.read_parquet(f) for f in sorted(source.glob("*.parquet"))], ignore_index=True)
    lap("ingest")
    valid = raw[raw.endpoint.isin(list(ENDPOINTS)) & raw.method.isin(METHODS) & raw.label.isin([0, 1])
                & raw.params.map(is_object)]
    clean = valid.drop_duplicates("request_id")
    lap("validate_clean")
    scored = score_frame(clean)
    write_part(scored, str(fresh(target)))
    lap("features_detection_export")
    scored.groupby(["label", "blocked"]).size()
    scored.groupby(["endpoint", "blocked"]).size()
    scored.groupby(scored.timestamp.dt.hour).blocked.agg(["size", "sum"])
    scored.assign(operator=scored.operator_list.str.split(",")).explode("operator").groupby(["operator", "blocked"]).size()
    lap("aggregate")
    return {"rows_read": len(raw), "rows_invalid": len(raw) - len(valid), "rows_duplicate": len(valid) - len(clean),
            "rows_processed": len(scored), "seconds": seconds}
