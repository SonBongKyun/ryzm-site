"""Reader entry pages must work from static HTML and survive regeneration."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import html5lib

import build_articles
import build_briefs

ROOT = Path(__file__).resolve().parents[2]
PAGES = ("subscribe", "briefs", "about")


class DispatchTests(unittest.TestCase):
    def test_pages_match_their_builders(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for slug in PAGES:
                (out / slug).mkdir()
            # Simulate the input saved by the offline article rebuild.
            source = (ROOT / "about/index.html").read_text(encoding="utf-8")
            metadata = json.loads(source.split('<script type="application/ld+json">')[1].split('</script>')[0])
            content = source.split('<div class="prose">\n')[1].split('\n    </div>\n  </article>')[0]
            pg = dict(title=metadata["name"], content=content, ready=True, date=metadata["datePublished"],
                      modified=metadata["dateModified"], URL=metadata["url"])
            (out / "about/index.html").write_text(build_articles.render_about(pg, {}), encoding="utf-8")
            with patch.object(build_articles, "ROOT", tmp):
                build_articles.write_subscribe()
            build_briefs.patch_chrome(tmp)
            with patch.object(build_briefs, "OUT_DIR", out / "briefs"), \
                    patch.object(build_briefs, "SHELL", out / "about/index.html"):
                build_briefs.write_index(build_briefs.load_briefs())
            for slug in PAGES:
                rel = slug + "/index.html"
                self.assertEqual((out / rel).read_bytes(), (ROOT / rel).read_bytes(), rel)

    def test_signup_is_addressable_and_uses_the_existing_provider(self):
        for slug in PAGES:
            with self.subTest(page=slug):
                source = (ROOT / slug / "index.html").read_text(encoding="utf-8")
                doc = html5lib.parse(source, namespaceHTMLElements=False)
                main = doc.find(".//main")
                self.assertEqual(len(main.findall(".//h1")), 1)
                ids = [node.get("id") for node in doc.iter() if node.get("id")]
                self.assertEqual(len(ids), len(set(ids)))
                forms = main.findall(".//form")
                if slug == "subscribe":
                    self.assertEqual(forms, [])
                    cta = main.find(".//a[@data-ryzm-event='newsletter_signup_click']")
                    self.assertIsNotNone(cta)
                    self.assertEqual(cta.get("href"), "https://ryzm6121.substack.com/subscribe")
                    self.assertEqual(cta.get("rel"), "noopener")
                    self.assertIsNotNone(main.find(".//a[@data-ryzm-event='newsletter_to_book_click']"))
                    self.assertNotIn("name=\"email\"", source)
                    continue
                self.assertEqual(len(forms), 2 if slug == "briefs" else 1)
                for form in forms:
                    self.assertEqual(form.get("action"), "https://ryzm6121.substack.com/subscribe")
                    self.assertEqual(form.get("method"), "get")
                    field = form.find("input[@name='email']")
                    self.assertEqual(field.get("type"), "email")
                    self.assertIn("required", field.attrib)
                    self.assertEqual(form.find("label").get("for"), field.get("id"))
                    self.assertIsNotNone(form.find("button[@type='submit']"))
                hero = next(el for el in main.iter() if el.get("class") == "dispatch-head")
                self.assertIs(hero.find(".//form"), forms[0])
                copy = " ".join(hero.itertext()).lower()
                self.assertIn("publish", copy)
                self.assertIn("free", copy)
                self.assertNotRegex(copy, r"weekly|every (day|week|morning)|per week|[\u2013\u2014]")
                if slug == "briefs":
                    self.assertLess(source.index('id="sub-email-briefs-top"'), source.index('<ul class="brief-list">'))

    def test_research_samples_and_tool_links_resolve(self):
        for slug in ("subscribe", "about"):
            doc = html5lib.parse((ROOT / slug / "index.html").read_text(encoding="utf-8"),
                                 namespaceHTMLElements=False)
            cards = doc.find(".//*[@class='dispatch-cards']")
            self.assertEqual(len(cards.findall("li")), 3)
            for card in cards.findall("li"):
                path = card.find("a").get("href")
                self.assertTrue(path.startswith("/"))
                self.assertTrue((ROOT / path.strip("/") / "index.html").is_file(), path)
