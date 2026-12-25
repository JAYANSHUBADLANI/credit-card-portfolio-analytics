import pytest
from conftest import raw_row

from card_portfolio.panel import raw_schema, read_raw


def by_month(df):
    return {r["month"]: r for r in df.collect()}


def draw(x):
    return dict(AMT_DRAWINGS_CURRENT=x, AMT_DRAWINGS_POS_CURRENT=x, CNT_DRAWINGS_CURRENT=1.0)


def test_states_follow_a_card_through_its_life(make_panel):
    p, _ = make_panel([
        raw_row(1, -10),
        raw_row(1, -9, **draw(100.0), AMT_BALANCE=100.0),
        raw_row(1, -8, AMT_BALANCE=80.0),
        raw_row(1, -7, AMT_BALANCE=60.0),
        raw_row(1, -6, AMT_BALANCE=40.0),
        raw_row(1, -5),
        raw_row(1, -4, AMT_CREDIT_LIMIT_ACTUAL=0.0),
    ])
    assert [by_month(p)[m]["state"] for m in range(-10, -3)] == [
        "not_activated", "revolver", "revolver", "revolver", "paying_down", "dormant", "closed"]


def test_paying_the_full_balance_is_a_transactor(make_panel):
    p, _ = make_panel([raw_row(1, -9, **draw(100.0), AMT_BALANCE=100.0),
                       raw_row(1, -8, **draw(50.0), AMT_BALANCE=50.0, AMT_PAYMENT_CURRENT=100.0)])
    assert by_month(p)[-8]["state"] == "transactor"


def test_card_cut_off_at_the_file_edge_is_not_called_never_used(make_panel):
    p, _ = make_panel([raw_row(1, -96), raw_row(2, -95)])
    assert {r["card_id"]: r["state"] for r in p.collect()} == {1: "dormant", 2: "not_activated"}


def test_implied_charge(make_panel):
    p, _ = make_panel([
        raw_row(1, -9, AMT_BALANCE=1000.0),
        # 1000 + 200 drawn - 150 paid leaves 1050, the file says 1087, so 37 was charged.
        raw_row(1, -8, **draw(200.0), AMT_BALANCE=1087.0, AMT_PAYMENT_CURRENT=150.0),
        raw_row(1, -6, AMT_BALANCE=1100.0),
        # A payment on a card that owes nothing is not a charge.
        raw_row(2, -9), raw_row(2, -8, AMT_PAYMENT_CURRENT=500.0),
    ])
    got = {(r["card_id"], r["month"]): r["implied_charge"] for r in p.collect()}
    assert got[1, -9] is None and got[1, -6] is None  # no previous month
    assert got[1, -8] == pytest.approx(37)
    assert got[2, -8] == 0


def test_a_missing_month_does_not_stretch_the_window(make_panel):
    p, _ = make_panel([raw_row(1, -10, **draw(10.0)), raw_row(1, -7), raw_row(1, -6)])
    assert by_month(p)[-7]["state"] == "dormant"


def test_first_90dpd_balance_is_counted_once(make_panel):
    p, _ = make_panel([raw_row(1, -9, AMT_BALANCE=500.0, SK_DPD=95),
                       raw_row(1, -8, AMT_BALANCE=600.0, SK_DPD=125)])
    assert [by_month(p)[m]["balance_at_first_90dpd"] for m in (-9, -8)] == [500, 0]


def test_ledger_accounts_for_every_row(make_panel):
    p, report = make_panel([raw_row(1, -9), raw_row(1, -8, NAME_CONTRACT_STATUS="Refused"),
                            raw_row(1, -7, AMT_DRAWINGS_CURRENT=-5.0)])
    assert report["ledger"] == {"kept": 1, "card not opened yet": 1, "negative drawing amount": 1}
    assert p.count() == 1


def test_duplicate_card_month_stops_the_run(make_panel):
    with pytest.raises(ValueError, match="identify a row"):
        make_panel([raw_row(1, -9), raw_row(1, -9)])


def test_missing_split_with_drawings_stops_the_run(make_panel):
    with pytest.raises(ValueError, match="split"):
        make_panel([raw_row(1, -9, AMT_DRAWINGS_CURRENT=5.0, AMT_DRAWINGS_ATM_CURRENT=None)])


def test_reordered_header_is_rejected(spark, tmp_path):
    names = raw_schema().names
    names[3], names[4] = names[4], names[3]
    f = tmp_path / "x.csv"
    f.write_text(",".join(names) + "\n" + ",".join(["1"] * len(names)) + "\n")
    with pytest.raises(Exception):
        read_raw(spark, str(f)).collect()
