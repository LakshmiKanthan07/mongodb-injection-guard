"""Local Spark on Windows without winutils.exe.

Spark's own file reader and writer need Hadoop native binaries here, so workers read and write
Parquet with PyArrow and Spark only schedules, shuffles and aggregates.
"""
import os
import sys
from pathlib import Path

from src import config


def spark_session(cores: int | str = "*", app: str = "bd44"):
    if os.name == "nt":
        # Java's Unix-domain socket fails in some temp folders, so give it a short one.
        sock = Path(Path.home().anchor) / "bd44tmp"
        sock.mkdir(exist_ok=True)
        os.environ["JAVA_TOOL_OPTIONS"] = f"-Djdk.net.unixdomain.tmpdir={sock.as_posix()}"
    # Bare "python" plus PATH: Spark's launcher scripts break on spaces in the interpreter path.
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
    os.environ["PYSPARK_PYTHON"] = "python"
    os.environ["PYTHONPATH"] = str(config.ROOT)

    from pyspark.sql import SparkSession

    spark = (SparkSession.builder.master(f"local[{cores}]").appName(app)
             .config("spark.driver.memory", "4g")
             .config("spark.sql.shuffle.partitions", "16")
             .config("spark.sql.execution.arrow.maxRecordsPerBatch", "5000")
             .config("spark.ui.enabled", "false")
             .getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    return spark
