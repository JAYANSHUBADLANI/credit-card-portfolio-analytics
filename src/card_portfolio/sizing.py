"""What each action would have to earn. No campaign data exists, so the output is a
break-even contact cost under stated assumptions, not a forecast of campaign results."""
import numpy as np
import pandas as pd

from .common import run_sql, save_json, save_table

PARTS = ["charges", "charges_alt", "drawn_pos", "balance_months", "balance_90dpd"]


def contribution(parts, interchange, funding, loss, charge="charges"):
    """12 month contribution before operating cost, in the units of the file."""
    return (parts[charge] + interchange * parts["drawn_pos"]
            - funding / 12 * parts["balance_months"] - loss * parts["balance_90dpd"])


def add_strata(cards):
    """Groups of similar cards, so lapsed and retained cards are compared like for like."""
    util = pd.cut(cards.utilisation, [-np.inf, 0, .25, .5, .75, .95, np.inf], labels=False)
    limit = pd.qcut(cards.credit_limit, 4, labels=False, duplicates="drop")
    return cards.assign(stratum=cards.state + "_" + cards.draw_months_l3m.astype(str)
                        + "_" + util.astype(str) + "_" + limit.astype(str))


def retained_minus_lapsed(cards):
    """Mean difference per component within strata, weighted to the cards that lapsed."""
    g = cards.groupby(["stratum", "kept_drawing"])
    mean, n = g[PARTS].mean().unstack(), g.size().unstack()
    ok = n.notna().all(axis=1)
    weight = n.loc[ok, 0] / n.loc[ok, 0].sum()
    diff = {p: float(((mean.loc[ok, (p, 1)] - mean.loc[ok, (p, 0)]) * weight).sum()) for p in PARTS}
    return diff, float(n.loc[ok, 0].sum() / n[0].sum())


def bootstrap_gap(cards, value, reps, seed):
    """Bootstrap the stratified gap for one value per card. Same weighting as above."""
    rng = np.random.default_rng(seed)
    code, _ = pd.factorize(cards.stratum)
    kept, v, k = cards.kept_drawing.to_numpy(), np.asarray(value, dtype=float), code.max() + 1
    out = []
    for _ in range(reps):
        i = rng.integers(0, len(cards), len(cards))
        cell = code[i] * 2 + kept[i]
        n = np.bincount(cell, minlength=2 * k).reshape(k, 2)
        total = np.bincount(cell, v[i], minlength=2 * k).reshape(k, 2)
        ok = (n > 0).all(axis=1)
        mean = total[ok] / n[ok]
        out.append(np.average(mean[:, 1] - mean[:, 0], weights=n[ok, 0]))
    return np.array(out)


def mean_interval(values, reps, seed):
    rng = np.random.default_rng(seed)
    v = np.asarray(values)
    means = [v[rng.integers(0, len(v), len(v))].mean() for _ in range(reps)]
    return np.quantile(means, [.025, .975])


def scenario(eco, level):
    return {k: v[level] for k, v in eco.items()}


def value_of(parts, s, charge="charges"):
    return contribution(parts, s["interchange_rate"], s["annual_funding_rate"], s["loss_given_90dpd"], charge)


def size(values, pools, eco):
    rows = []
    for level in ["low", "base", "high"]:
        s = scenario(eco, level)
        for play, parts in values.items():
            # The low case also uses the lower payment definition.
            v = value_of(parts, s, "charges_alt" if level == "low" else "charges")
            per_contact = v * s["value_haircut"] * s["incremental_response"]
            rows.append({"scenario": level, "play": play, "pool_cards": pools[play],
                         "value_per_card_12m": v, "break_even_cost_per_contact": per_contact,
                         "break_even_budget": per_contact * pools[play]})
    return pd.DataFrame(rows)


def one_at_a_time(values, eco):
    """Move one assumption at a time from the base case."""
    base, rows = scenario(eco, "base"), []
    for play, parts in values.items():
        def even(s, charge="charges"):
            return value_of(parts, s, charge) * s["value_haircut"] * s["incremental_response"]
        for k in eco:
            rows.append({"play": play, "assumption": k, "base": even(base),
                         "low": even({**base, k: eco[k]["low"]}), "high": even({**base, k: eco[k]["high"]})})
        rows.append({"play": play, "assumption": "payment_column", "base": even(base),
                     "low": even(base, "charges_alt"), "high": even(base)})
    return pd.DataFrame(rows)


def run(spark, cfg):
    w, m, eco = cfg["windows"], cfg["model"], cfg["economics"]
    snap = w["snapshot_month"]
    spark.read.parquet(cfg["paths"]["silver"]).createOrReplaceTempView("card_month")

    last = snap - 11
    events = run_sql(spark, "first_use_events", first=last - 12, last=last).toPandas()
    cards = add_strata(run_sql(spark, "retention_value", observe=snap - 12).toPandas())
    diff, matched = retained_minus_lapsed(cards)
    values = {p: events.loc[events.play == p, PARTS].mean().to_dict() for p in ["activate", "reactivate"]}
    values["retain"] = diff

    scores = spark.read.parquet(f"{cfg['paths']['gold']}/lapse_scores").toPandas()
    pools = {r["state"]: r["n"] for r in spark.sql(
        f"SELECT state, COUNT(*) AS n FROM card_month WHERE month = {snap} "
        "AND (state = 'dormant' OR (state = 'not_activated' AND months_on_file >= 3)) GROUP BY state").collect()}
    pools = {"activate": pools["not_activated"], "reactivate": pools["dormant"],
             "retain": int(round(len(scores) * m["target_depth"]))}

    table = size(values, pools, eco)
    save_table(table, cfg, "sizing")
    save_table(one_at_a_time(values, eco), cfg, "sizing_sensitivity")

    s = scenario(eco, "base")
    summary = {"matched_share_of_lapsed": round(matched, 4), "components": values, "plays": {}}
    for p in ["activate", "reactivate"]:
        mine = events[events.play == p]
        v = value_of(mine, s)
        lo, hi = mean_interval(v, m["bootstrap"], m["seed"])
        summary["plays"][p] = {"events": int(len(v)), "mean_value": float(v.mean()), "low": float(lo),
                               "high": float(hi), "median_value": float(v.median()),
                               "share_at_or_below_zero": float((v <= 0).mean()),
                               "state_after_12m": mine.state_12m.value_counts(normalize=True).round(4).to_dict()}
    boots = bootstrap_gap(cards, value_of(cards, s), m["bootstrap"], m["seed"])
    lapsed = cards[cards.kept_drawing == 0]
    summary["plays"]["retain"] = {
        "lapsed_cards": int(len(lapsed)), "retained_cards": int(len(cards) - len(lapsed)),
        "mean_value": float(value_of(diff, s)), "low": float(np.quantile(boots, .025)),
        "high": float(np.quantile(boots, .975)),
        "raw_mean_lapsed": float(value_of(lapsed, s).mean()),
        "raw_mean_retained": float(value_of(cards[cards.kept_drawing == 1], s).mean())}
    # Losses in this file are close to zero, so ask how bad they could get instead.
    # Yearly loss as a share of the average balance that takes the base value to zero.
    for p, parts in values.items():
        before_loss = value_of({**parts, "balance_90dpd": 0.0}, s)
        summary["plays"][p]["loss_rate_that_removes_all_value"] = before_loss / (parts["balance_months"] / 12)
    save_json(summary, cfg, "sizing_summary")
