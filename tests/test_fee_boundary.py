"""The 3% fee limit must be decided identically by the proposal stage and the verifier."""
import pandas as pd
import pytest
from engine import DEFAULTS, propose, _fee_ok


@pytest.mark.parametrize("diff,ok", [(8.96, True), (8.97, True), (8.98, False), (0, True), (-0.01, False)])
def test_fee_ok_on_299(diff, ok):
    assert _fee_ok(diff, 299.00, 3.0) is ok


def _run(bank_amount):
    pay = pd.DataFrame(dict(payment_id=["PAY_A"], amount=[299.00], date=[pd.Timestamp("2026-12-01")]))
    bank = pd.DataFrame(dict(row_id=[1], payment_id=["PAY_A"], amount=[bank_amount],
                             date=[pd.Timestamp("2026-12-01")], dup=[False]))
    return propose(pay, bank, None, dict(DEFAULTS))[0]


def test_exactly_three_percent_is_proposed():
    props = _run(290.03)
    assert len(props) == 1 and props[0]["kind"] == "id_tolerant"


def test_just_inside_limit_is_proposed():
    assert len(_run(290.04)) == 1


def test_just_outside_limit_is_not_proposed():
    assert _run(290.02) == []
