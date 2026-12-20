"""One-line meanings for the terms readers meet in the market snapshot and the Regime Dial.

Used by news_home.quote_basis (hover text on the snapshot strip), start_page.py (the #terms list)
and tools_pages.build_regime_dial (the plain-words line under the current regime).
Keep each line short, plain and true for any day: no numbers that change with the market.
"""

TERMS = (
    ("US2Y", "The 2-year US Treasury yield. It moves with what markets expect the Fed to do next."),
    ("US10Y", "The 10-year US Treasury yield. A benchmark for long-term borrowing costs in the US and beyond."),
    ("SOFR", "The rate for borrowing dollars overnight against Treasury collateral. When it rises, short-term dollars cost more."),
    ("ON RRP", "The New York Fed's overnight reverse repo facility, where money market funds and other eligible firms can park cash. A low balance means less spare cash sits there."),
    ("USD/KRW", "How many Korean won one US dollar buys. A higher number means a weaker won."),
    ("KOSPI", "Korea's main stock index."),
    ("DXY", "The US dollar against six major currencies. A higher number means a stronger dollar."),
)
TERM = dict(TERMS)

# Regime Dial quadrants in everyday words. Keys are the quadrant ids in pipeline/scoring.py.
REGIME_PLAIN = {
    "liquidity_rally": "Rates are easing and dollar liquidity is improving, so investors take more risk. Foreign money tends to reach Korea in this phase.",
    "selective_growth": "Rates are rising, but dollar liquidity is holding up. Investors stay in, but only where earnings are clear.",
    "stagflation_defense": "Rates are rising while dollar liquidity is getting tighter. Markets play defense, and the pressure tends to show up in USD/KRW.",
    "safe_haven": "Dollar liquidity is getting tighter while yields ease. Money tends to move into bonds.",
}
