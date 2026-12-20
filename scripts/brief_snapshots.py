"""The dashboard reading each Korea Bridge brief was written from.

A brief quotes numbers from one dashboard snapshot, and the dashboard moves on three times a day. The dial and
the map inside a brief are drawn from the reading kept here, so the picture always matches the text. The line
"Live now" under the picture follows the live dashboard.

    python3 scripts/brief_snapshots.py    # keeps the reading of every brief that has none yet

The reading is found by the time the brief quotes (2026-12-18T08:54+09:00), first in data/dashboard_state.json,
then in the git history of that file. A brief without a kept reading shows the live one and says so.
"""
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FILE = "data/brief_snapshots.json"
STATE = "data/dashboard_state.json"
BUBBLE = ("id", "label", "short", "group", "node_id", "metric_value", "delta", "range_label", "priced_in", "flow", "tension",
          "source", "source_url", "published_at", "stale", "example")


def load(root=ROOT):
    try:
        items = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))["items"]
        return {k: v for k, v in items.items() if v.get("compass") and v.get("regime") and isinstance(v["bubble_map"]["bubbles"], list)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def quoted(body):
    """(generated_at, as_of) as the brief writes them; either can be empty."""
    made = re.search(r"(?i)dashboard[^\n]*?(\d{4}-\d\d-\d\dT\d\d:\d\d\+09:00)", body)  # other times in a brief are not the dashboard's
    stamp = re.search(r"\b(?:dashboard|Regime Dial) snapshot (?:at|of) ([A-Z][a-z]{2} \d{1,2}),? (\d\d:\d\d KST)", body)
    return made[1] if made else "", " ".join(stamp.groups()) if stamp else ""


def trim(state):
    bubbles = state["bubble_map"]["bubbles"]
    return {"generated_at": state.get("generated_at"), "as_of": state["compass"].get("snapshot_stamp") or state.get("as_of"),
            "compass": state["compass"], "prev_needle": state.get("prev_needle"), "quadrants": state.get("quadrants"),
            "regime": {"label": state["regime"]["label"], "drivers": [{"text": d["text"]} for d in state["regime"]["drivers"][:3]]},
            "bubble_map": {"bubbles": [{k: b[k] for k in BUBBLE if k in b} for b in bubbles]}}


def past_states(root):
    git = lambda *a: subprocess.run(["git", *a], cwd=root, capture_output=True, check=True).stdout.decode("utf-8")  # noqa: E731
    for commit in git("log", "--format=%H", "--", STATE).split():
        try:
            yield json.loads(git("show", "%s:%s" % (commit, STATE)))
        except (ValueError, subprocess.CalledProcessError):
            continue


def find(body, root=ROOT, states=None):
    """The reading that the brief quotes, or None. The stamp in the text decides; the generated time picks among runs with that stamp."""
    made, stamp = quoted(body)
    if not made and not stamp:
        return None
    if states is None:
        def states_of():
            yield json.loads((Path(root) / STATE).read_text(encoding="utf-8"))
            yield from past_states(root)
        states = states_of()
    first = None
    for state in states:
        try:
            kept = trim(state)
        except (KeyError, TypeError, AttributeError):
            continue
        if stamp and kept["as_of"] != stamp:
            continue
        if made and kept["generated_at"] == made or not made and stamp:
            return kept
        first = first or (kept if stamp else None)
    return first


def fits(kept, body):
    """Whether a kept reading is the one the brief names. A brief that names none keeps what it has."""
    made, stamp = quoted(body)
    return (not stamp or kept["as_of"] == stamp) and (not made or kept["generated_at"] == made)


def keep(briefs, root=ROOT):
    """Saves the reading of each brief that shows a tool and has none, or names another one now. Returns the slugs that were not found."""
    items, missed, new = load(root), [], False
    for b in briefs:
        if b["slug"] in items and fits(items[b["slug"]], b["body"]) or not re.search(r"\{\{\s*(?:regime-dial|priced-in-map)", b["body"]):
            continue
        try:
            got = find(b["body"], root)
        except (OSError, ValueError, subprocess.CalledProcessError):
            got = None
        if got:
            items[b["slug"]], new = got, True
        else:
            missed.append(b["slug"])
            if not b["slug"] in items:
                continue
            if quoted(b["body"])[1] != items[b["slug"]]["as_of"]:  # another reading must not pose as the one it names
                del items[b["slug"]]
                new = True
    if new:
        text = json.dumps({"version": 1, "items": dict(sorted(items.items()))}, ensure_ascii=False, indent=1)
        (Path(root) / FILE).write_text(text + "\n", encoding="utf-8", newline="\n")
    return missed


if __name__ == "__main__":
    import build_briefs
    left = keep(build_briefs.load_briefs())
    print("%d briefs have their reading" % len(load()), *("\n  NOT FOUND: %s" % s for s in left))
    raise SystemExit(bool(left))
