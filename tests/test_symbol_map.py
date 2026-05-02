"""Invariant tests: SYMBOL_MAP agrees with IG TradeHistory currency conventions.

Wrong share class (e.g. ISF.L vs ISFD.L) or wrong accounting currency on an
LSE ETF is the dominant source of valuation drift; these tests lock the
mapping to what the CSV proves IG used for execution.
"""
from __future__ import annotations

import pandas as pd
import pytest

from ig_analytics.parsers.trades import parse_trades
from ig_analytics.portfolio.symbols import resolve


def _latest_open_ccy(trades: pd.DataFrame, market_name: str) -> str:
    g = trades.loc[trades["market_name"] == market_name].sort_values("timestamp")
    qty = g["quantity"].cumsum().iloc[-1]
    if qty == 0:
        return ""
    return str(g["currency"].iloc[-1]).strip().upper()


@pytest.fixture(scope="module")
def trades():
    return parse_trades()


@pytest.mark.parametrize(
    "market_name, expected_yahoo, expected_ccy",
    [
        ("iShares Core FTSE 100 UCITS ETF", "ISFD.L", "USD"),
        ("Vanguard FTSE Emerging Markets UCITS ETF", "VFEM.DE", "EUR"),
        ("FTSE 100 UCITS ETF", "UB03.L", "GBP"),
        ("iShares MSCI Europe ex-UK UCITS ETF", "IEUX.L", "GBP"),
        ("iShares Core S&P 500 UCITS ETF - CSPX", "CSPX.L", "USD"),
    ],
)
def test_resolve_matches_expected_ticker_and_currency(
    market_name: str, expected_yahoo: str, expected_ccy: str
):
    sym = resolve(market_name)
    assert sym.yahoo == expected_yahoo
    assert sym.currency == expected_ccy


def test_trade_csv_currency_matches_symbol_for_open_etfs(trades: pd.DataFrame):
    """Latest fill currency for still-open IG names must match SYMBOL_MAP."""
    for market in (
        "iShares Core FTSE 100 UCITS ETF",
        "Vanguard FTSE Emerging Markets UCITS ETF",
        "FTSE 100 UCITS ETF",
        "iShares MSCI Europe ex-UK UCITS ETF",
    ):
        ccy = _latest_open_ccy(trades, market)
        assert ccy, f"{market}: not found or closed in trade history"
        assert resolve(market).currency == ccy
