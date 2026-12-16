"""Trim the homepage Breaking list to the newest N items.

The hourly ryzm-breaking routine (Gemini via Apps Script) prepends new <li>
items to ul.breaking-list in index.html and does not cap the list. This module
is the in-repo cap: after a write, or when run as a script, it keeps the first
N items (newest first) and leaves the rest of the page, including div.feed,
untouched.

Older headlines are not copied to a Breaking archive: /archive/ is the
articles / closes / briefs / frameworks library, not a Breaking archive.
Trimmed items remain in git history of index.html.

The Vercel build (scripts/decode_assets.sh) runs this on its copy of
index.html, so the deployed home page shows at most 20 items even while the
committed file grows between trims.

This script is safe to run on index.html. It must not be wired into a hook
that would reject or rewrite an incoming Breaking commit, so the hourly
commit flow stays intact.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

DEFAULT_LIMIT = 20
BREAKING_LIST_RE = re.compile(r'(<ul class="breaking-list">)(.*?)(</ul>)', re.S)
LI_RE = re.compile(r'<li\b.*?</li>', re.S)


def trim_breaking_list(html: str, limit: int = DEFAULT_LIMIT) -> str:
    """Return html with ul.breaking-list reduced to the first `limit` <li> items.

    If the list is missing or already at or under the limit, the string is
    returned unchanged.
    """
    if limit < 0:
        raise ValueError("limit must be >= 0")
    match = BREAKING_LIST_RE.search(html or "")
    if not match:
        return html
    inner = match.group(2)
    items = LI_RE.findall(inner)
    if len(items) <= limit:
        return html
    kept = items[:limit]
    lead_m = re.match(r"^\s*", inner)
    lead = lead_m.group(0) if lead_m else ""
    trail_m = re.search(r"\s*$", inner)
    trail = trail_m.group(0) if trail_m else ""
    sep_m = re.search(r"</li>(\s*)<li\b", inner)
    sep = sep_m.group(1) if sep_m else "\n      "
    new_inner = lead + sep.join(kept) + trail
    return html[: match.start()] + match.group(1) + new_inner + match.group(3) + html[match.end() :]


def trim_breaking_file(path, limit: int = DEFAULT_LIMIT) -> bool:
    """Trim path in place. Return True if the file changed."""
    path = Path(path)
    original = path.read_text(encoding="utf-8")
    updated = trim_breaking_list(original, limit=limit)
    if updated == original:
        return False
    path.write_text(updated, encoding="utf-8", newline="\n")
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page", nargs="?", default="index.html", type=Path)
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    args = parser.parse_args(argv)
    changed = trim_breaking_file(args.page, limit=args.limit)
    print(("trimmed to %s items" if changed else "already at or under %s items") % args.limit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
