# Publishing a Korea or US Close

Closes are written by X Ryzm in QA READY folders on the box, then ingested and
shipped by a publishing agent. There is no routine for this. Every Close ship
is one PR and one deploy: the Close page **and** a refresh of the home hero.

Source folders (do not edit them):

```
/workspace/ryzm-app/closes/korea-close-YYYYMMDD/
/workspace/ryzm-app/closes/us-close-YYYYMMDD/
```

Publish only when the Close is QA READY (or the user has explicitly approved
the same copy). Do not run `build_dashboard.py`. Do not open a production
deploy until the user says to ship.

## 1. Ingest the Close page

From a fresh clone of current `main`, on a new branch:

```
python3 scripts/build_articles.py --local-close /workspace/ryzm-app/closes/<korea|us>-close-YYYYMMDD --retemplate
```

This writes `sources/closes/<slug>.json`, decodes the share image under
`assets/articles/`, builds `/articles/<slug>/`, and updates list pages, feeds,
the sitemap and the Featured Research block on the home page.

`--retemplate` can also rewrite favicon hrefs and drop the `data-ryzm-nav`
script on pages that are not the new Close. After the build:

- `git diff --stat` and revert any chrome-only change (favicon, nav script,
  unchanged article bodies).
- On pages that legitimately changed, restore the previous favicon block and
  nav script if the retemplate stripped them.
- The new Close page should carry the same nav script as a sibling Close.

Re-fetch `main` before committing `index.html`. The hourly Breaking inserter
updates `ul.breaking-list` and `div.feed` on `main`; those sections must win.
Protected regions (`<!-- ticker -->`, `<!-- market-read -->`, `<!-- ryzm-dash -->`,
`<!-- regime-summary -->`, `breaking-list`, `feed`, `data-ryzm-nav`) stay intact.

## 2. Refresh the home hero

```
python3 scripts/pipeline/home_hero.py --from-close /workspace/ryzm-app/closes/<korea|us>-close-YYYYMMDD
```

A slug also works once the Close is in `sources/closes/`:

```
python3 scripts/pipeline/home_hero.py --from-close korea-close-december-3-2026
```

This updates only the mechanical fields in `data/home_hero.json` (pulse date
and session label, basis, source chips, and the KOSPI spark's last point when
the Close is a Korea Close). It writes sourced candidate numbers and "Next"
items to `data/home_hero_candidates.json`. It does **not** write the take, the
signal/noise picks, or the "If X → Y" watch lines, and it does not touch
`index.html`.

Then the publishing agent writes those editorial lines in `data/home_hero.json`,
using only numbers from the candidates (or from the cited Close / dashboard
data). Watch lines are conditional scenarios, not forecasts. American English.
Watch uses only events from the Close's Next section, as many as there
are, from 1 to 3; never take Watch items from facts.txt.
No `href="#"`, no X/x.com links, no SavePick label.

Render and confirm the hero is not stale:

```
python3 scripts/pipeline/home_hero.py
python3 scripts/pipeline/home_hero.py --check
PYTHONPATH=scripts python3 -m unittest discover -s scripts/tests
python3 scripts/validate_home.py index.html
```

`--check` (and `test_hero_is_not_stale_vs_published_closes`) fail if the hero
is older than the newest published Korea or US Close, or if the take does not
cite the newest Close. Every number in the editorial lines must appear in its
cited sources.

## 3. Ship

One PR: Close page + list/feed/sitemap updates + `data/home_hero.json` +
`data/home_hero_candidates.json` + the rendered hero in `index.html`. Push in
small batches (GitHub `push_files` accepts at most four files per call). Verify
blobs against a fresh clone before opening the PR. Squash-merge, then deploy
production only after the user approves the ship, pinned to the merge sha.
