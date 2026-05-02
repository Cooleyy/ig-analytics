"""Buy-and-hold benchmark simulation against external cash flows."""
from __future__ import annotations

import pandas as pd
import pytest

from ig_analytics.analysis.benchmark import _simulate_units_and_value, deposit_tranche_return


def test_simulate_buy_on_deposit_constant_price():
    grid = pd.date_range("2025-01-01", periods=5, freq="D", tz="UTC")
    px = pd.Series([100.0] * len(grid), index=grid)
    events = pd.DataFrame(
        {
            "timestamp": [pd.Timestamp("2025-01-03 15:30:00", tz="UTC")],
            "amount_gbp": [500.0],
        }
    )

    vals = _simulate_units_and_value(events, grid, px)

    assert vals.loc[grid[0]] == 0.0
    assert vals.loc[grid[1]] == 0.0
    assert vals.loc[grid[2]] == pytest.approx(500.0)
    assert vals.loc[grid[3]] == pytest.approx(500.0)


def test_deposit_tranche_return_scales_with_price_ratio():
    v, g, p = deposit_tranche_return(1000.0, 10.0, 12.5)
    assert v == pytest.approx(1250.0)
    assert g == pytest.approx(250.0)
    assert p == pytest.approx(0.25)


def test_simulate_deposit_then_partial_withdrawal():
    grid = pd.date_range("2025-06-01", periods=4, freq="D", tz="UTC")
    px = pd.Series([50.0] * len(grid), index=grid)
    events = pd.DataFrame(
        {
            "timestamp": [
                pd.Timestamp("2025-06-01 12:00:00", tz="UTC"),
                pd.Timestamp("2025-06-02 12:00:00", tz="UTC"),
            ],
            "amount_gbp": [1000.0, -250.0],
        }
    )

    vals = _simulate_units_and_value(events, grid, px)

    assert vals.loc[grid[0]] == pytest.approx(1000.0)
    assert vals.loc[grid[1]] == pytest.approx(750.0)
