"""One-line meanings for the terms readers meet in the market snapshot and the Regime Dial.

Used by news_home.quote_basis (hover text on the snapshot strip), start_page.py (the #terms list)
and tools_pages.build_regime_dial (the plain-words line under the current regime).
Keep each line short, plain and true for any day: no numbers that change with the market.
"""

TERMS = (
    ("US2Y", "The 2-year US Treasury yield. It moves with what markets expect the Fed to do next."),
    ("US10Y", "The 10-year US Treasury yield. It sets the base cost of long-term money around the world."),
    ("SOFR", "The rate for borrowing dollars overnight against Treasury collateral. When it rises, short-term dollars cost more."),
    ("ON RRP", "Cash that money market funds park at the New York Fed overnight. A low balance means the spare cash buffer is thin."),
    ("USD/KRW", "How many Korean won one US dollar buys. A higher number means a weaker won."),
    ("KOSPI", "Korea's main stock index."),
    ("DXY", "The US dollar against six major currencies. A higher number means a stronger dollar."),
)
TERM = dict(TERMS)

# Regime Dial quadrants in everyday words. Keys are the quadrant ids in pipeline/scoring.py.
REGIME_PLAIN = {
    "liquidity_rally": "Money is cheaper and easier to find, so investors take more risk. Foreign buying tends to reach Korea in this phase.",
    "selective_growth": "Borrowing is getting dearer, but money is still around. Investors stay in, but only where earnings are clear.",
    "stagflation_defense": "Borrowing costs are rising while dollars get harder to find. Markets play defense, and the won tends to feel it first.",
    "safe_haven": "Dollars are scarce but yields are falling. Investors move into bonds and wait.",
}
