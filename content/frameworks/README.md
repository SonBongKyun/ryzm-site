# Frameworks (Markdown)

Evergreen Framework articles live here. Each `<slug>.md` becomes `/articles/<slug>/` in the Frameworks category.

Front matter: `title`, `description` (155 chars max), `slug`, `date` (YYYY-MM-DD), optional `updated`, optional `topics: ["Korea", "FX"]`.

Build:

```bash
python3 scripts/ingest_frameworks.py
python3 scripts/build_articles.py --retemplate
PYTHONPATH=scripts:scripts/pipeline python3 -c "import build_briefs; build_briefs.build_all()"
```

The last step restores the mobile nav script and rebuilds llms-full.txt. No em or en dashes; the ingester stops on them.
