"""Configuration, Spark session and small file helpers."""
import json
import os
import sys
from pathlib import Path

import yaml
from pyspark.sql import SparkSession

SQL_DIR = Path(__file__).parent / "sql"


def load_config(path="config/config.yaml"):
    with open(path) as f:
        return yaml.safe_load(f)


def get_spark(name="card-portfolio", partitions=16):
    # Workers must use this interpreter, not whichever python3 is first on PATH.
    os.environ["PYSPARK_PYTHON"] = os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable
    spark = (
        SparkSession.builder.appName(name)
        .master("local[6]")
        .config("spark.driver.memory", "4g")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.sql.shuffle.partitions", str(partitions))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def run_sql(spark, name, **params):
    """Run one of the .sql files, filling {placeholders} from params."""
    return spark.sql((SQL_DIR / f"{name}.sql").read_text().format(**params))


def save_table(df, cfg, name):
    out = Path(cfg["paths"]["tables"])
    out.mkdir(parents=True, exist_ok=True)
    pdf = df if hasattr(df, "to_csv") else df.toPandas()
    pdf.to_csv(out / f"{name}.csv", index=False, float_format="%.6g")
    return pdf


def save_json(obj, cfg, name):
    out = Path(cfg["paths"]["tables"])
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.json").write_text(json.dumps(obj, indent=2) + "\n")
