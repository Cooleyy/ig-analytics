"""Tests for the IG CSV parsers."""
from __future__ import annotations

import pandas as pd
import pytest

from ig_analytics.parsers.activity import epic_to_market_name, parse_activity
from ig_analytics.parsers.trades import parse_trades
from ig_analytics.parsers.transactions import (
    CATEGORY_DTYPE,
    _parse_gbp_amount,
    parse_transactions,
)


class TestParseGbpAmount:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("£10,000.00", 10_000.0),
            ("£-1,234.56", -1_234.56),
            ("-£42", -42.0),
            ("£0.78", 0.78),
            ("0", 0.0),
            ("-", 0.0),
            ("", 0.0),
            (None, 0.0),
            ("(123.45)", -123.45),
        ],
    )
    def test_parses_known_shapes(self, raw, expected):
        assert _parse_gbp_amount(raw) == pytest.approx(expected)

    def test_rejects_garbage(self):
        with pytest.raises(ValueError):
            _parse_gbp_amount("not a number")


class TestParseTransactions:
    def test_round_trip_against_real_csv(self):
        df = parse_transactions()
        assert len(df) > 200
        assert df["timestamp"].is_monotonic_increasing
        assert set(df.columns) >= {
            "timestamp", "category", "summary", "market_name",
            "amount_gbp", "transaction_type", "currency_iso",
        }
        assert isinstance(df["category"].dtype, pd.CategoricalDtype)
        assert df["category"].cat.categories.tolist() == list(CATEGORY_DTYPE.categories)

    def test_cash_in_total_matches_card_payments(self):
        df = parse_transactions()
        cash_in = df[df["category"] == "cash_in"]["amount_gbp"].sum()
        # Manually summed Card payment + Inter Account Transfer rows: £102,999.45
        assert cash_in == pytest.approx(102_999.45, abs=0.01)

    def test_categories_cover_all_summary_patterns(self):
        df = parse_transactions()
        # Every row should be classified, none should be 'other' if our mapping is complete
        other = df[df["category"] == "other"]
        assert other.empty, f"Unclassified rows: {other['summary'].unique()}"


class TestParseTrades:
    def test_round_trip_against_real_csv(self):
        df = parse_trades()
        assert len(df) > 50
        assert df["timestamp"].is_monotonic_increasing
        assert set(df.columns) >= {
            "timestamp", "market_name", "direction", "quantity", "price_quoted",
            "price_native", "currency", "cost_proceeds_gbp", "conversion_rate",
        }

    def test_buy_signed_quantity_positive(self):
        df = parse_trades()
        assert (df.loc[df["direction"] == "BUY", "quantity"] > 0).all()
        assert (df.loc[df["direction"] == "SELL", "quantity"] < 0).all()

    def test_native_price_normalisation(self):
        """USD-quoted IG prices come in cents; should be divided by 100."""
        df = parse_trades()
        usd = df[df["currency"] == "USD"]
        # Every USD trade should have price_native ~= price_quoted / 100
        assert (usd["price_native"] == usd["price_quoted"] / 100.0).all()


class TestParseActivity:
    def test_round_trip_against_real_csv(self):
        df = parse_activity()
        assert len(df) > 100
        assert df["timestamp"].is_monotonic_increasing
        assert set(df.columns) >= {"text_epic", "market_name", "size", "level"}

    def test_epic_to_market_name_mapping(self):
        df = parse_activity()
        mapping = epic_to_market_name(df)
        assert "UB.D.INTC.CASH.IP" in mapping
        assert "Intel" in mapping["UB.D.INTC.CASH.IP"]
