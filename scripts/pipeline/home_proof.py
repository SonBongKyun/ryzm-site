"""Keep the intro snapshot in sync with the published dashboard, including static builds."""
import html
import json
from pathlib import Path
import re


def with_snapshot(home, state):
    label = state["regime"]["label"].strip()
    if not label:
        raise ValueError("Missing published regime label")
    result, count = re.subn(r'(<strong id="proof-regime">)[^<]*(</strong>)',
                            lambda m: m[1] + html.escape(label) + m[2], home)
    if count != 1:
        raise ValueError("Expected one Live Proof regime label")
    return result


if __name__ == "__main__":
    page = Path("index.html")
    state = json.loads(Path("data/dashboard_state.json").read_text(encoding="utf-8"))
    source = page.read_text(encoding="utf-8")
    updated = with_snapshot(source, state)
    if updated != source:
        page.write_text(updated, encoding="utf-8", newline="\n")
