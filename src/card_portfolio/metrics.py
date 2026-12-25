"""Ranking metrics in plain numpy."""
import numpy as np
import pandas as pd


def auc(y, score):
    y = np.asarray(y).astype(bool)
    ranks = pd.Series(np.asarray(score)).rank().to_numpy()
    pos, neg = y.sum(), (~y).sum()
    return (ranks[y].sum() - pos * (pos + 1) / 2) / (pos * neg)


def capture(y, score, depth, tiebreak):
    """Share of all events found in the top `depth` of cards, and the event rate among them."""
    y = np.asarray(y, dtype=float)
    n = int(round(len(y) * depth))
    top = np.lexsort((tiebreak, -np.asarray(score)))[:n]
    return y[top].sum() / y.sum(), y[top].mean()


def bootstrap(frame, scores, depth, reps, seed):
    """Resample customers and return draws of AUC and capture for every score column."""
    rng = np.random.default_rng(seed)
    codes, _ = pd.factorize(frame["customer_id"])
    order = np.argsort(codes, kind="stable")
    starts = np.r_[0, np.cumsum(np.bincount(codes))]
    y, tie = frame["lapsed"].to_numpy(), frame["tiebreak"].to_numpy()
    values = {s: frame[s].to_numpy() for s in scores}
    n = len(starts) - 1
    out = []
    for _ in range(reps):
        pick = rng.integers(0, n, n)
        rows = np.concatenate([order[starts[i]:starts[i + 1]] for i in pick])
        row = {}
        for s in scores:
            row[f"{s}_auc"] = auc(y[rows], values[s][rows])
            row[f"{s}_capture"] = capture(y[rows], values[s][rows], depth, tie[rows])[0]
        out.append(row)
    return pd.DataFrame(out)
