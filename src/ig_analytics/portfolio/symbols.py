"""IG MarketName -> Yahoo ticker + currency mapping.

This is the single source of truth for translating IG instrument names to the
upstream price providers. Phase 1 only uses the `yahoo` field; Phase 2 will
add `polygon` / `hfdata` fields and a per-symbol exchange identifier.

Notes on individual instruments seen in the CSVs:
  - 24 Hours / All Sessions variants are the same underlying equity, just IG's
    extended-hours wrapper.
  - LSE-listed ETFs can be USD- or EUR-denominated share classes; the Yahoo
    ticker + `Symbol.currency` must match IG's trade `Currency` column, not
    just the listing venue.
  - Tuscan Holdings -> renamed to Microvast (MVST) after SPAC merger Jul-2021.
  - Corsair Gaming (CRSR) -> taken private Sep-2024 (post-trade in our data).
  - Ted Baker (TBK.L) -> acquired and delisted Oct-2022 (post-trade in our data).
  - Cineworld (CINE.L) -> delisted from LSE in Aug-2023 after Chapter 11.
  - easyJet Rights -> ephemeral 2021 rights issue (`yahoo=None`); BUY/SELL fills
    are merged into one FIFO bucket regardless of IG dash/spacing quirks — see
    `analysis/fifo.py`).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Symbol:
    """Resolution metadata for a single IG MarketName."""

    yahoo: str | None
    currency: str
    delisted: bool = False
    note: str = ""


SYMBOL_MAP: dict[str, Symbol] = {
    # --- US equities (24 Hours / All Sessions are the same instrument) ---
    "Intel Corp (24 Hours)": Symbol("INTC", "USD"),
    "Intel Corp (All Sessions)": Symbol("INTC", "USD"),
    "DigitalOcean Holdings Inc": Symbol("DOCN", "USD"),
    "Cloudflare Inc": Symbol("NET", "USD"),
    "Alphabet Inc - A (24 Hours)": Symbol("GOOGL", "USD"),
    "Alphabet Inc A (24 Hours)": Symbol("GOOGL", "USD"),
    "Alphabet Inc - A (All Sessions)": Symbol("GOOGL", "USD"),
    "Reddit Inc (24 Hours)": Symbol("RDDT", "USD"),
    "Rivian Automotive Inc (24 Hours)": Symbol("RIVN", "USD"),
    "CRISPR Therapeutic SA": Symbol("CRSP", "USD"),
    "Beyond Meat Inc (All Sessions)": Symbol("BYND", "USD"),
    "American Airlines Group Inc (All Sessions)": Symbol("AAL", "USD"),
    "Hewlett Packard Enterprise Company": Symbol("HPE", "USD"),
    "Telos Corp": Symbol("TLS", "USD"),
    "Tuscan Holdings Corporation": Symbol(
        "MVST", "USD", note="Renamed to Microvast post Jul-2021 SPAC merger"
    ),
    "Oklo Inc": Symbol("OKLO", "USD"),
    "AltC Acquisition Corp": Symbol(
        "OKLO", "USD", note="SPAC; became Oklo Inc on 09-May-2024 (1:1 ticker change)"
    ),
    "Corsair Gaming Inc": Symbol(
        "CRSR", "USD", delisted=True, note="Taken private Sep-2024"
    ),
    # --- UK-listed instruments ---
    "iShares Core FTSE 100 UCITS ETF": Symbol(
        "ISFD.L",
        "USD",
        note="USD-acc LSE share class; IG reports USD market value. ISF.L is the GBP/GBp class.",
    ),
    "FTSE 100 UCITS ETF": Symbol(
        "UB03.L", "GBP", note="UBS ETF (LU) FTSE 100 UCITS ETF; quoted in GBp by Yahoo"
    ),
    "iShares MSCI Europe ex-UK UCITS ETF": Symbol("IEUX.L", "GBP"),  # quoted in GBp by Yahoo
    "iShares Core S&P 500 UCITS ETF - CSPX": Symbol(
        "CSPX.L", "USD", note="USD share class listed on LSE; Yahoo quotes in USD"
    ),
    "Vanguard FTSE Emerging Markets UCITS ETF": Symbol(
        "VFEM.DE",
        "EUR",
        note="EUR share class listed in Germany; matches IG EUR prices. VFEM.L is a different GBP line.",
    ),
    "iShares - Healthcare Innovation UCITS ETF USD": Symbol(
        "HEAL.L", "USD", note="USD share class listed on LSE; Yahoo quotes in USD"
    ),
    "easyJet PLC": Symbol("EZJ.L", "GBP"),
    "Cineworld Group PLC": Symbol(
        "CINE.L", "GBP", delisted=True, note="Delisted from LSE Aug-2023"
    ),
    "Ted Baker PLC": Symbol(
        "TBK.L", "GBP", delisted=True, note="Acquired and delisted Oct-2022"
    ),
    # --- Corporate actions / ephemeral instruments (price = 0 placeholder) ---
    "easyJet PLC Rights Deadline 21/09/21 4:30pm UK Time": Symbol(
        None, "GBP", delisted=True, note="2021 rights issue; position nets to zero"
    ),
    "easyJet PLC Rights \x96 Deadline 21/09/21 4:30pm UK Time": Symbol(
        None, "GBP", delisted=True, note="2021 rights issue; position nets to zero"
    ),
    "easyJet PLC Rights  Deadline 21/09/21 4:30pm UK Time": Symbol(
        None, "GBP", delisted=True, note="2021 rights issue; position nets to zero"
    ),
}


def resolve(market_name: str) -> Symbol:
    """Look up a Symbol for an IG MarketName.

    Raises KeyError with a helpful message if unmapped, listing similar names.
    """
    if market_name in SYMBOL_MAP:
        return SYMBOL_MAP[market_name]
    # try a forgiving lookup that ignores the (24 Hours)/(All Sessions) suffix
    base = market_name.split(" (")[0].strip()
    for key, sym in SYMBOL_MAP.items():
        if key.split(" (")[0].strip() == base:
            return sym
    raise KeyError(
        f"No SYMBOL_MAP entry for {market_name!r}. "
        "Add it to portfolio/symbols.py - need (yahoo_ticker, currency)."
    )


def all_active_symbols() -> list[Symbol]:
    """Unique symbols across the map (deduped on yahoo ticker, ignoring None placeholders)."""
    seen: dict[str, Symbol] = {}
    for sym in SYMBOL_MAP.values():
        if sym.yahoo and sym.yahoo not in seen:
            seen[sym.yahoo] = sym
    return list(seen.values())
