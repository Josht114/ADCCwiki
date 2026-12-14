# ADCC World Championship brackets

A bracket page for every ADCC Submission Fighting World Championship, 1998–2026.

- `site/` — the generated pages: `index.html` plus `adcc-<year>.html` per edition.
- `ADCC 2026 brackets.html` — hand-checked 2026 page (source for `site/adcc-2026.html`).
- `build/crawl.py` — fetches match results from Digitsu into `build/data/digitsu_<year>.tsv`.
- `build/build.py` — rebuilds `site/` from that data plus Wikipedia podiums (`build/data/wiki.json`).
- `build/template.html` — the page design.

Rebuild:

```
python build/build.py
```

Match results come from [Digitsu](https://digitsu.com/events); podiums and superfights are cross-checked with
[Wikipedia](https://en.wikipedia.org/wiki/ADCC_Submission_Fighting_World_Championship). Older editions are
incomplete: missing matches show as dashed boxes, and matches whose round is unknown are listed under the bracket.
