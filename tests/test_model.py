import numpy as np
import pandas as pd
import pytest
from conftest import raw_row
from pyspark.sql import functions as F

from card_portfolio.metrics import auc, bootstrap, capture
from card_portfolio.model import feature_names, observations


def test_auc_by_hand():
    assert auc([0, 0, 1, 1], [1, 2, 3, 4]) == 1
    assert auc([0, 0, 1, 1], [1, 3, 2, 4]) == 0.75
    assert auc([0, 1, 0, 1], [5, 5, 5, 5]) == 0.5


def test_capture_by_hand():
    share, rate = capture([1, 0, 1, 0, 0], [9, 8, 1, 2, 3], 0.4, np.arange(5))
    assert (share, rate) == (0.5, 0.5)


def test_bootstrap_is_repeatable_and_brackets_the_estimate():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 600)
    f = pd.DataFrame({"customer_id": np.arange(600) // 2, "lapsed": y, "tiebreak": np.arange(600),
                      "s": y + rng.normal(0, 1, 600)})
    a, b = (bootstrap(f, ["s"], 0.2, 50, 1) for _ in range(2))
    assert a.equals(b)
    assert a.s_auc.min() < auc(f.lapsed, f.s) < a.s_auc.max()


def panel_rows(future):
    rows = [raw_row(1, m, AMT_BALANCE=100.0 + m, AMT_PAYMENT_CURRENT=5.0,
                    AMT_DRAWINGS_CURRENT=10.0 if m % 2 == 0 else 0.0,
                    AMT_DRAWINGS_POS_CURRENT=10.0 if m % 2 == 0 else 0.0) for m in range(-20, -11)]
    return rows + [raw_row(1, m, **future) for m in (-11, -10, -9)]


def test_features_do_not_see_the_outcome_window(spark, cfg, make_panel):
    seen = []
    for future in [{}, dict(AMT_BALANCE=900.0, AMT_DRAWINGS_CURRENT=700.0, SK_DPD=60)]:
        p, _ = make_panel(panel_rows(future))
        p.createOrReplaceTempView("card_month")
        obs = observations(spark, cfg, [-12])
        seen.append(obs.select(*feature_names(obs), "rule", "lapsed").first().asDict())
    assert [s.pop("lapsed") for s in seen] == [1.0, 0.0]
    assert seen[0] == seen[1]


def test_customer_never_changes_side(spark, cfg, make_panel):
    p, _ = make_panel([raw_row(c, m, AMT_DRAWINGS_CURRENT=1.0, AMT_BALANCE=1.0, SK_ID_CURR=c // 2)
                       for c in range(20) for m in (-15, -12)])
    p.createOrReplaceTempView("card_month")
    worst = (observations(spark, cfg, [-15, -12]).groupBy("customer_id")
             .agg(F.countDistinct("bucket").alias("n")).agg(F.max("n")).first()[0])
    assert worst == 1


def test_training_outcomes_end_before_the_test_month(cfg):
    m = cfg["model"]
    assert max(m["train_months"]) + m["outcome_months"] < m["test_month"]
    assert m["test_month"] + m["outcome_months"] <= cfg["windows"]["snapshot_month"]
