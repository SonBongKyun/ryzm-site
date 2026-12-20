"""Local transition properties. No publisher, remote sources or form submissions."""
import contextlib
import io
import itertools
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import html5lib

import build_articles
import build_briefs
import build_dashboard
import build_home
from pipeline import common, ledger, render, snapshot
from trim_breaking import trim_breaking_list
import update_ticker as ticker
from validate_home import validate_document

ROOT = Path(__file__).resolve().parents[2]


class ClientTransitions(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the browser state suite")
    def test_client_transitions(self):
        # The existing unittest job runs on Ubuntu with Node already installed.
        result = subprocess.run(["node", "--test", "scripts/tests/state.test.cjs"], cwd=ROOT,
                                text=True, encoding="utf-8", capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class StaticTransitions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.page = self.root / 'index.html'

    def test_trim_composition_keeps_newest_prefix_and_other_sections(self):
        for size in (0, 1, 4, 6, 19, 20, 21, 64):
            rows = ['<li>%d</li>' % i for i in range(size)]
            for nl in ('\n', '\r\n'):
                def page(n):
                    return '<ul class="breaking-list">' + nl.join(rows[:n]) + '</ul><div class="feed">X</div>'
                for a, b in itertools.product((0, 1, 4, 6, 20, 30), repeat=2):
                    self.assertEqual(trim_breaking_list(trim_breaking_list(page(size), a), b), page(min(a, b)))

    def test_dashboard_bad_boundaries_refuse_write(self):
        source = (ROOT / 'index.html').read_text(encoding='utf-8')
        for bad in (source.replace('<!-- /ryzm-dash -->', ''), source + '<!-- ryzm-dash --><!-- /ryzm-dash -->'):
            self.page.write_text(bad, encoding='utf-8')
            with patch.object(build_dashboard, 'INDEX', self.page), self.assertRaises(SystemExit):
                build_dashboard.main()
            self.assertEqual(self.page.read_text(encoding='utf-8'), bad)

    def test_split_rebuild_rejects_empty_artifacts(self):
        (self.root / 'assets/css').mkdir(parents=True)
        (self.root / 'data').mkdir()
        (self.root / 'data/dashboard_state.json').write_bytes((ROOT / 'data/dashboard_state.json').read_bytes())
        for name in ('assets/css/home.css', 'updates/index.html', 'tools/index.html'):
            self.page.write_bytes((ROOT / 'index.html').read_bytes())
            build_home.build(self.root)
            (self.root / name).write_bytes(b'')
            with self.assertRaises(ValueError):
                build_home.build(self.root)

    def test_validate_rejects_duplicate_targets_and_missing_lists(self):
        source = ('<!doctype html><html><body><div id="breaking"><ul class="breaking-list"></ul>'
                  '</div><div id="feed"><div class="feed"></div></div></body></html>')
        validate_document(source)
        for bad in ('<div class="feed"></div>', '<ul class="breaking-list"></ul>'):
            for count in (0, 2):
                with self.assertRaises(ValueError):
                    validate_document(source.replace(bad, bad * count))
        with self.assertRaises(ValueError):
            validate_document(source.replace('<body>', '<body><p id="feed"></p>'))

    def test_search_template_and_checked_in_page_cover_both_producers(self):
        brief = dict(title='Sample', path='/briefs/test/', date='2026-01-01',
                     description='Body', tags=[], category='Test')
        path = self.root / 'search-index.json'
        path.write_text('{"items":[]}')
        with patch.object(build_briefs, 'ROOT', self.root):
            build_briefs.sync_search([brief])
            first = path.read_bytes()
            build_briefs.sync_search([brief])
            self.assertEqual(first, path.read_bytes())
        kind = json.loads(first)['items'][0]['kind']
        self.assertEqual(kind, build_articles.content_kind(brief))
        for html in (build_articles.render_search(), (ROOT / 'search/index.html').read_text(encoding='utf-8')):
            self.assertIn(build_articles.SEARCH_JS, html)
            self.assertIn('data-kind="%s"' % kind, html)

    def test_all_signup_forms_preserve_native_validation_and_retry(self):
        found = 0
        for path in ROOT.rglob('index.html'):
            src = path.read_text(encoding='utf-8')
            for markup in re.findall(r'<form\b.*?</form>', src, re.S):
                form = html5lib.parseFragment(markup, namespaceHTMLElements=False).find('form')
                if form.get('role') == 'search':
                    continue
                found += 1
                self.assertEqual(form.get('action'), 'https://ryzm6121.substack.com/subscribe', path)
                self.assertEqual((form.get('method'), form.get('target')), ('get', '_blank'))
                field = form.find(".//input[@name='email']")
                self.assertEqual(field.get('type'), 'email')
                self.assertIn('required', field.attrib)
                button = form.find(".//button[@type='submit']")
                for node in (form, field, button):
                    self.assertFalse({'disabled', 'readonly', 'novalidate', 'formnovalidate', 'onsubmit'} & node.attrib.keys())
        self.assertGreater(found, 0)

    def test_all_partial_ticker_subsets_preserve_order_and_basis(self):
        old = [(k, '1', 'Dec 1', 'delayed') for k in 'ABCDE']
        source = '<!-- ticker -->' + ticker.render(old, '\n') + '<!-- /ticker -->'
        for flags in itertools.product((False, True), repeat=len(old)):
            fresh = [(v[0], '2', 'Dec 2') for v, flag in zip(old, flags) if flag]
            merged, kept = ticker.carry_over(fresh[::-1], source)
            self.assertEqual(merged, [(v[0], '2', 'Dec 2') if flag else v for v, flag in zip(old, flags)])
            self.assertEqual(kept, [v[0] for v, flag in zip(old, flags) if not flag])

    def test_duplicate_new_ticker_labels_use_last_value_once(self):
        items = [('A', '1', 'Dec 1'), ('A', '2', 'Dec 2')]
        self.assertEqual(ticker.carry_over(items, ''), ([items[1]], []))

    def test_repeated_ticker_labels_or_markers_cannot_authorize_write(self):
        block = '<!-- ticker -->old<!-- /ticker -->'
        for labels, raw in (('AAAB', block), ('ABCD', block * 2)):
            self.page.write_text(raw)
            with patch.object(ticker, 'INDEX', self.page), patch.object(ticker, 'collect',
                 return_value=([(k,'1','Dec 2') for k in labels], [])), patch('sys.argv', ['ticker']), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ticker.main(), 1)
            self.assertEqual(self.page.read_text(), raw)

    def reading(self, stamp='Dec 1', date='2026-12-01', x=2):
        return dict(generated_at=date+'T03:00:00+09:00', compass=dict(
            snapshot_stamp=stamp, x=x, y=4, as_of_data=date, quadrant='selective_growth'))

    def test_history_corruption_never_silently_truncates_existing_readings(self):
        with patch.object(common, 'DATA', str(self.root)), patch.object(ledger, 'LEDGER', self.root/'ledger.json'):
            for fn, path in [(render.append_history, self.root/'compass_history.json'), (ledger.append, ledger.LEDGER)]:
                for bad in ('{"entries":', '{}', '{"entries":{}}'):
                    path.write_text(bad)
                    with self.assertRaises(ValueError):
                        fn(self.reading())
                    self.assertEqual(path.read_text(), bad)

    def test_out_of_order_replay_cannot_replace_newer_same_stamp(self):
        with patch.object(common, 'DATA', str(self.root)), patch.object(ledger, 'LEDGER', self.root/'ledger.json'):
            for fn, path in [(render.append_history, self.root/'compass_history.json'), (ledger.append, ledger.LEDGER)]:
                for date in (2, 3, 1, 1):
                    fn(self.reading(date='2026-12-0%d' % date, x=date))
                self.assertEqual([e['x'] for e in json.loads(path.read_text())['entries']], [3])

    def test_kst_year_boundary_against_lagging_or_leading_history(self):
        for y in range(2024, 2034):
            self.assertEqual(common.label_to_iso('Jan 1', f'{y}-12-31'), f'{y+1}-01-01')
            self.assertEqual(common.label_to_iso('Dec 31', f'{y}-01-01'), f'{y-1}-12-31')

    def test_ticker_dry_run_never_writes_even_in_json_only_mode(self):
        with patch.object(ticker, 'write_json_snapshot') as write, \
                patch('sys.argv', ['ticker', '--dry-run', '--json-only']), contextlib.redirect_stdout(io.StringIO()):
            ticker.main()
            write.assert_not_called()

    def test_invalid_or_stale_points_cannot_extend_compass_history(self):
        with patch.object(common, 'DATA', str(self.root)):
            for attrs in [dict(stale=True), dict(snapshot_stamp=None), dict(x=float('inf'))]:
                reading = self.reading()
                reading['compass'].update(attrs)
                render.append_history(reading)
                self.assertFalse((self.root/'compass_history.json').exists())

    def test_bad_history_or_missing_ticker_cannot_publish_half_a_refresh(self):
        path = self.root / 'history_full.json'
        with patch.object(common, 'PIPE', str(self.root)), patch.object(common, 'DATA', str(self.root)), \
                patch.object(snapshot, 'fetch_all', return_value=({'US2Y': [('2026-01-01', 1)]}, [])), \
                patch.object(common, 'read_ticker', return_value=({}, None)):
            path.write_text('{')
            with self.assertRaises(ValueError):
                snapshot.refresh()
            self.assertEqual(path.read_text(), '{')
            path.write_text('{"series":[]}')
            self.assertFalse(snapshot.refresh()['ok'])
            self.assertEqual(path.read_text(), '{"series":[]}')
            self.assertEqual(list(self.root.iterdir()), [path])

    def test_partial_refresh_carries_failed_series_with_stale_flag(self):
        path = self.root / 'history_full.json'
        old = dict(key='US2Y', history=[dict(date='2025-12-31', value=2)], last_success='old')
        path.write_text(json.dumps(dict(series=[old])))
        data = {'US2Y': dict(label='US2Y', display='2%', value=2, date_label='Dec 31')}
        with patch.object(common, 'PIPE', str(self.root)), patch.object(common, 'DATA', str(self.root)), \
                patch.object(snapshot, 'fetch_all', return_value=({'DXY': [('2026-01-02', 20)]}, ['offline'])), \
                patch.object(common, 'read_ticker', return_value=(data, 'Jan 2 09:00 KST')):
            self.assertTrue(snapshot.refresh()['ok'])
        for name in ('history_full.json', 'snapshot_history.json'):
            rows = {r['key']: r for r in json.loads((self.root / name).read_text())['series']}
            self.assertEqual(rows['US2Y']['history'], old['history'])
            self.assertEqual(rows['US2Y']['last_success'], 'old')
            self.assertTrue(rows['US2Y']['stale'])
            self.assertFalse(rows['DXY']['stale'])
