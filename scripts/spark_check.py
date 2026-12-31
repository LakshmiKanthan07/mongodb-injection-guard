"""Checks that local Spark starts and can run the whole pipeline on 2,000 rows."""
import tempfile
from pathlib import Path

from src.bigdata.pipeline import spark_generate, spark_process
from src.bigdata.session import spark_session

if __name__ == "__main__":
    spark = spark_session(2)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        assert spark_generate(spark, 2000, Path(tmp) / "raw", partitions=4) == 2000
        print("generate ok")
        result = spark_process(spark, Path(tmp) / "raw", Path(tmp) / "features")
        assert result["rows_processed"] == 2000 - result["rows_invalid"] - result["rows_duplicate"]
        print("process ok", {k: v for k, v in result.items() if k.startswith("rows")})
    spark.stop()
