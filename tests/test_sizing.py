import numpy as np
import pandas as pd
import pytest
from conftest import raw_row

from card_portfolio.common import run_sql
from card_portfolio.kpis import survival
from card_portfolio.sizing import PARTS, bootstrap_gap, contribution, retained_minus_lapsed, size

UNIT = dict(charges=100.0, charges_alt=80.0, drawn_pos=1000.0, balance_months=1200.0, balance_90dpd=10.0)


def test_contribution_by_hand():
    # 100 + 1% of 1000 - 12% a year on an average balance of 100 - 50% of 10
    assert contribution(UNIT, 0.01, 0.12, 0.5) == pytest.approx(100 + 10 - 12 - 5)


def test_low_case_uses_the_lower_charge_definition(cfg):
    t = size({"activate": UNIT}, {"activate": 10}, cfg["economics"]).set_index("scenario")
    assert t.value_per_card_12m["low"] == pytest.approx(80 + 5 - 12 - 10)
    base = t.loc["base"]
    assert base.break_even_cost_per_contact == pytest.approx(base.value_per_card_12m * 0.5 * 0.02)
    assert base.break_even_budget == pytest.approx(base.break_even_cost_per_contact * 10)


def cards():
    # Stratum b is richer and lapses less. A raw comparison mixes that in, the true gap is 10.
    rows = [("a", 0, 5.0)] * 30 + [("a", 1, 15.0)] * 10 + [("b", 0, 100.0)] * 10 + [("b", 1, 110.0)] * 30
    f = pd.DataFrame(rows, columns=["stratum", "kept_drawing", "v"])
    return f.assign(**{p: f.v for p in PARTS})


def test_retention_gap_compares_like_with_like():
    f = cards()
    diff, matched = retained_minus_lapsed(f)
    assert diff["charges"] == pytest.approx(10) and matched == 1
    assert f[f.kept_drawing == 1].v.mean() - f[f.kept_drawing == 0].v.mean() > 50


def test_fast_bootstrap_agrees_with_the_estimate():
    f = cards()
    assert np.allclose(bootstrap_gap(f, f.v, 20, 1), 10)


def test_activation_curve_censors_closed_and_unseen_cards(spark, make_panel):
    used = dict(AMT_DRAWINGS_CURRENT=5.0, AMT_BALANCE=5.0)
    p, _ = make_panel(
        [raw_row(1, -10, **used), raw_row(1, -9)]                         # used at once
        + [raw_row(2, -10), raw_row(2, -9, **used)]                       # used a month later
        + [raw_row(3, m) for m in (-10, -9, -8)]                          # never used
        + [raw_row(4, -10), raw_row(4, -9, AMT_CREDIT_LIMIT_ACTUAL=0.0)]  # closed unused
        + [raw_row(5, -10, AMT_BALANCE=50.0)]                             # used before we saw it
    )
    p.createOrReplaceTempView("card_month")
    c = survival(run_sql(spark, "activation_curve", snapshot=-3).toPandas()).set_index("months_on_file")
    assert list(c.at_risk[:3]) == [4, 2, 1]
    assert list(c.first_draws[:3]) == [1, 1, 0]
    assert c.activated_share[1] == pytest.approx(1 - 3 / 4 * 1 / 2)


def test_first_use_event_needs_three_unused_months(spark, make_panel):
    used = dict(AMT_DRAWINGS_CURRENT=5.0, AMT_BALANCE=5.0)
    p, _ = make_panel([raw_row(1, m) for m in (-20, -19)] + [raw_row(1, -18, **used)]
                      + [raw_row(2, m) for m in (-20, -19, -18)] + [raw_row(2, -17, **used)])
    p.createOrReplaceTempView("card_month")
    got = run_sql(spark, "first_use_events", first=-26, last=-14).collect()
    assert [(r["card_id"], r["play"]) for r in got] == [(2, "activate")]
