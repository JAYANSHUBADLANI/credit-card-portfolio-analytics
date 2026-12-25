"""Portfolio KPIs. The logic sits in the .sql files, this only runs and saves them."""
from .common import run_sql, save_table


def survival(curve):
    """Kaplan-Meier share of cards activated by the end of each month on file."""
    curve = curve.sort_values("months_on_file").copy()
    curve["activated_share"] = 1 - (1 - curve["first_draws"] / curve["at_risk"]).cumprod()
    return curve


def run(spark, cfg):
    spark.read.parquet(cfg["paths"]["silver"]).createOrReplaceTempView("card_month")
    w = cfg["windows"]
    snap = {"snapshot": w["snapshot_month"]}
    for name in ["state_snapshot", "monthly_kpis", "concentration", "implied_rate"]:
        save_table(run_sql(spark, name, **snap), cfg, name)
    save_table(survival(run_sql(spark, "activation_curve", **snap).toPandas()), cfg, "activation_curve")
    save_table(run_sql(spark, "transitions", first=w["transition_first_month"],
                       last=w["transition_last_month"]), cfg, "transitions")
