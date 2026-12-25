import pytest

from card_portfolio.common import get_spark, load_config
from card_portfolio.panel import RAW_COLUMNS, build_states, clean, raw_schema


@pytest.fixture(scope="session")
def spark():
    s = get_spark("tests", partitions=2)
    yield s
    s.stop()


@pytest.fixture(scope="session")
def cfg():
    return load_config()


def raw_row(card, month, **over):
    row = dict.fromkeys(RAW_COLUMNS, 0.0)
    row.update(SK_ID_PREV=card, SK_ID_CURR=card + 1000, MONTHS_BALANCE=month, SK_DPD=0, SK_DPD_DEF=0,
               AMT_CREDIT_LIMIT_ACTUAL=1000.0, NAME_CONTRACT_STATUS="Active")
    row.update(over)
    return tuple(row[c] for c in RAW_COLUMNS)


@pytest.fixture(scope="session")
def make_panel(spark, cfg):
    def make(rows):
        kept, report = clean(spark.createDataFrame(rows, raw_schema()))
        return build_states(spark, kept, cfg), report
    return make
