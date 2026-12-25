"""Which spending cards stop drawing over the next three months."""
import numpy as np
import pandas as pd
from pyspark.ml import Pipeline
from pyspark.ml.classification import GBTClassifier, LogisticRegression
from pyspark.ml.feature import StandardScaler, VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F

from .common import run_sql, save_json, save_table
from .metrics import auc, bootstrap, capture

SCORES = ["rule", "logistic", "gbt"]


def observations(spark, cfg, months):
    rows = run_sql(spark, "lapse_features", outcome=cfg["model"]["outcome_months"],
                   months=", ".join(str(m) for m in months))
    # Hash of the customer, so every card and month of one customer lands on the same side.
    return (rows.withColumn("bucket", F.pmod(F.xxhash64("customer_id", F.lit(cfg["model"]["seed"])), F.lit(100)))
            .withColumn("tiebreak", F.xxhash64("card_id"))
            # Benchmark an analyst would write in one line: longest since last drawing first,
            # then fewest drawing months in the last six.
            .withColumn("rule", F.col("f_months_since_draw") * 10 - F.col("f_draw_months_l6m")))


def feature_names(df):
    return [c for c in df.columns if c.startswith("f_")]


def fit(train, cfg):
    names = feature_names(train)
    raw = VectorAssembler(inputCols=names, outputCol="raw", handleInvalid="error")
    scaled = StandardScaler(inputCol="raw", outputCol="x", withMean=True)
    seed = cfg["model"]["seed"]
    return {
        "logistic": Pipeline(stages=[raw, scaled, LogisticRegression(
            featuresCol="x", labelCol="lapsed", regParam=0.001, maxIter=100)]).fit(train),
        "gbt": Pipeline(stages=[raw, GBTClassifier(
            featuresCol="raw", labelCol="lapsed", maxDepth=5, maxIter=60, stepSize=0.1,
            subsamplingRate=0.8, minInstancesPerNode=50, seed=seed)]).fit(train),
    }


def score(models, df):
    for name, model in models.items():
        df = (model.transform(df).withColumn(name, vector_to_array("probability")[1])
              .drop("raw", "x", "rawPrediction", "probability", "prediction"))
    return df


def evaluate(test, cfg):
    m = cfg["model"]
    draws = bootstrap(test, SCORES, m["target_depth"], m["bootstrap"], m["seed"])
    rows = []
    for s in SCORES:
        cap, rate = capture(test["lapsed"], test[s], m["target_depth"], test["tiebreak"])
        rows.append({"score": s, "auc": auc(test["lapsed"], test[s]),
                     "auc_low": draws[f"{s}_auc"].quantile(.025), "auc_high": draws[f"{s}_auc"].quantile(.975),
                     "capture_top20": cap, "capture_low": draws[f"{s}_capture"].quantile(.025),
                     "capture_high": draws[f"{s}_capture"].quantile(.975), "lapse_rate_top20": rate})
    gaps = []
    for a, b in [("logistic", "rule"), ("gbt", "rule"), ("gbt", "logistic")]:
        for metric in ["auc", "capture"]:
            d = draws[f"{a}_{metric}"] - draws[f"{b}_{metric}"]
            point = {r["score"]: r["auc" if metric == "auc" else "capture_top20"] for r in rows}
            gaps.append({"comparison": f"{a} minus {b}", "metric": metric,
                         "difference": point[a] - point[b], "low": d.quantile(.025), "high": d.quantile(.975)})
    return pd.DataFrame(rows), pd.DataFrame(gaps)


def calibration(test, column):
    bins = pd.qcut(test[column], 10, labels=False, duplicates="drop") + 1
    return (test.assign(decile=bins).groupby("decile")
            .agg(cards=("lapsed", "size"), predicted=(column, "mean"), actual=("lapsed", "mean")).reset_index())


def run(spark, cfg):
    m, w = cfg["model"], cfg["windows"]
    spark.read.parquet(cfg["paths"]["silver"]).createOrReplaceTempView("card_month")
    months = m["train_months"] + [m["test_month"], w["snapshot_month"]]
    obs = observations(spark, cfg, months).cache()
    full = F.col("months_ahead") == m["outcome_months"]
    train = obs.filter(full & F.col("month").isin(m["train_months"]) & (F.col("bucket") < m["train_share"])).cache()
    test_all = obs.filter((F.col("month") == m["test_month"]) & (F.col("bucket") >= m["train_share"]))
    if max(m["train_months"]) + m["outcome_months"] >= m["test_month"]:
        raise ValueError("a training outcome window reaches the test month")

    models = fit(train, cfg)
    test = score(models, test_all.filter(full)).select(
        "card_id", "customer_id", "state", "closes_ahead", "lapsed", "tiebreak", *SCORES).toPandas()
    results, gaps = evaluate(test, cfg)
    save_table(results, cfg, "model_results")
    save_table(gaps, cfg, "model_differences")

    # The simpler model is used unless the tree model is clearly better on the sizing metric.
    gap = gaps[(gaps.comparison == "gbt minus logistic") & (gaps.metric == "capture")].iloc[0]
    chosen = "gbt" if gap["low"] > 0 else "logistic"
    save_table(calibration(test, chosen), cfg, "model_calibration")

    names = feature_names(train)
    coef = models["logistic"].stages[-1].coefficients.toArray()
    imp = models["gbt"].stages[-1].featureImportances.toArray()
    save_table(pd.DataFrame({"feature": [n[2:] for n in names], "logistic_coef_per_sd": coef,
                             "gbt_importance": imp}).sort_values("gbt_importance", ascending=False),
               cfg, "model_features")

    stay = test[test.closes_ahead == 0]
    tr = train.agg(F.count("*").alias("n"), F.countDistinct("customer_id").alias("c"),
                   F.avg("lapsed").alias("r")).first()
    cap, rate = capture(test.lapsed, test[chosen], m["target_depth"], test.tiebreak)
    save_json({
        "chosen": chosen,
        "train_rows": tr["n"], "train_customers": tr["c"], "train_lapse_rate": round(tr["r"], 4),
        "test_rows": len(test), "test_lapse_rate": round(float(test.lapsed.mean()), 4),
        "test_rows_dropped_incomplete_outcome": test_all.count() - len(test),
        "test_lapse_by_state": test.groupby("state").lapsed.mean().round(4).to_dict(),
        "auc_excluding_cards_that_close": {s: round(float(auc(stay.lapsed, stay[s])), 4) for s in SCORES},
        "chosen_lapse_rate_top20": round(float(rate), 4),
    }, cfg, "model_summary")

    now = score(models, obs.filter(F.col("month") == w["snapshot_month"])).select(
        "card_id", "state", "balance", F.col(chosen).alias("lapse_probability"), "tiebreak")
    now.write.mode("overwrite").parquet(f"{cfg['paths']['gold']}/lapse_scores")
