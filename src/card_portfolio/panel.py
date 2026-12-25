"""Raw file to a clean card-month panel with one usage state per month."""
from pyspark.sql import functions as F
from pyspark.sql import types as T

from .common import run_sql, save_json

RAW_COLUMNS = [
    "SK_ID_PREV", "SK_ID_CURR", "MONTHS_BALANCE", "AMT_BALANCE", "AMT_CREDIT_LIMIT_ACTUAL",
    "AMT_DRAWINGS_ATM_CURRENT", "AMT_DRAWINGS_CURRENT", "AMT_DRAWINGS_OTHER_CURRENT",
    "AMT_DRAWINGS_POS_CURRENT", "AMT_INST_MIN_REGULARITY", "AMT_PAYMENT_CURRENT",
    "AMT_PAYMENT_TOTAL_CURRENT", "AMT_RECEIVABLE_PRINCIPAL", "AMT_RECIVABLE",
    "AMT_TOTAL_RECEIVABLE", "CNT_DRAWINGS_ATM_CURRENT", "CNT_DRAWINGS_CURRENT",
    "CNT_DRAWINGS_OTHER_CURRENT", "CNT_DRAWINGS_POS_CURRENT", "CNT_INSTALMENT_MATURE_CUM",
    "NAME_CONTRACT_STATUS", "SK_DPD", "SK_DPD_DEF",
]
INTEGERS = {"SK_ID_PREV", "SK_ID_CURR", "MONTHS_BALANCE", "SK_DPD", "SK_DPD_DEF"}
# Rows in these statuses describe an application, not an open card.
PRE_OPENING = ["Sent proposal", "Refused", "Approved"]


def raw_schema():
    def kind(c):
        if c == "NAME_CONTRACT_STATUS":
            return T.StringType()
        return T.IntegerType() if c in INTEGERS else T.DoubleType()
    return T.StructType([T.StructField(c, kind(c)) for c in RAW_COLUMNS])


def read_raw(spark, path):
    # FAILFAST: a value that does not fit its type stops the run instead of becoming null.
    # enforceSchema=false makes Spark compare the header with the expected column names.
    return (spark.read.option("header", True).option("mode", "FAILFAST")
            .option("enforceSchema", False).schema(raw_schema()).csv(path))


def clean(raw):
    """Rename, fill and filter. Returns the clean rows and a ledger that adds up to the raw count."""
    flagged = raw.withColumn(
        "drop_reason",
        F.when(F.col("NAME_CONTRACT_STATUS").isin(PRE_OPENING), "card not opened yet")
        .when((F.col("AMT_DRAWINGS_CURRENT") < 0) | (F.col("AMT_DRAWINGS_ATM_CURRENT") < 0),
              "negative drawing amount")
        .otherwise("kept"),
    ).cache()
    ledger = {r["drop_reason"]: r["count"] for r in flagged.groupBy("drop_reason").count().collect()}

    checks = flagged.agg(
        F.count("*").alias("rows"),
        F.countDistinct("SK_ID_PREV", "MONTHS_BALANCE").alias("distinct_card_months"),
        F.countDistinct("SK_ID_PREV").alias("cards"),
        F.countDistinct("SK_ID_CURR").alias("customers"),
        F.min("MONTHS_BALANCE").alias("first_month"),
        F.max("MONTHS_BALANCE").alias("last_month"),
        F.sum((F.col("AMT_DRAWINGS_ATM_CURRENT").isNull()
               & (F.col("AMT_DRAWINGS_CURRENT") != 0)).cast("int")).alias("split_missing_but_drawn"),
    ).first().asDict()
    if checks["rows"] != checks["distinct_card_months"]:
        raise ValueError("card and month do not identify a row")
    if sum(ledger.values()) != checks["rows"]:
        raise ValueError("exclusion ledger does not add up to the raw row count")
    # The ATM/POS split is null only where nothing was drawn, so zero is the true value.
    if checks["split_missing_but_drawn"]:
        raise ValueError("drawing split is missing on months with drawings")

    zero = lambda c: F.coalesce(F.col(c), F.lit(0.0))
    kept = flagged.filter("drop_reason = 'kept'").select(
        F.col("SK_ID_PREV").alias("card_id"),
        F.col("SK_ID_CURR").alias("customer_id"),
        F.col("MONTHS_BALANCE").alias("month"),
        F.col("NAME_CONTRACT_STATUS").alias("status"),
        F.col("AMT_BALANCE").alias("balance"),
        F.col("AMT_CREDIT_LIMIT_ACTUAL").alias("credit_limit"),
        F.col("AMT_DRAWINGS_CURRENT").alias("drawn"),
        zero("AMT_DRAWINGS_ATM_CURRENT").alias("drawn_atm"),
        zero("AMT_DRAWINGS_POS_CURRENT").alias("drawn_pos"),
        zero("AMT_DRAWINGS_OTHER_CURRENT").alias("drawn_other"),
        F.col("CNT_DRAWINGS_CURRENT").alias("drawings"),
        # The two payment columns disagree. AMT_PAYMENT_CURRENT is the one that makes balances
        # add up month to month, see the implied charge section of the README.
        zero("AMT_PAYMENT_CURRENT").alias("paid"),
        F.col("AMT_PAYMENT_TOTAL_CURRENT").alias("paid_alt"),
        zero("AMT_INST_MIN_REGULARITY").alias("min_due"),
        F.col("SK_DPD").alias("dpd"),
    )
    return kept, {"checks": checks, "ledger": ledger}


def build_states(spark, clean_df, cfg):
    clean_df.createOrReplaceTempView("card_month_clean")
    return run_sql(spark, "card_month", oldest_month=cfg["windows"]["oldest_month"])


def run(spark, cfg):
    kept, report = clean(read_raw(spark, cfg["paths"]["raw"]))
    panel = build_states(spark, kept, cfg)
    panel.write.mode("overwrite").parquet(cfg["paths"]["silver"])
    written = spark.read.parquet(cfg["paths"]["silver"]).count()
    if written != report["ledger"]["kept"]:
        raise ValueError(f"panel has {written} rows, expected {report['ledger']['kept']}")
    report["panel_rows"] = written
    save_json(report, cfg, "data_checks")
    return report
