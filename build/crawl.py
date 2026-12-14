"""Crawl Digitsu match pages for each ADCC World Championship into build/data/digitsu_<year>.tsv.
Resumable: already-fetched match pages are cached in build/data/cache/."""
import re, sys, time, html, json, urllib.request, urllib.error
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
CACHE = DATA / "cache"
CACHE.mkdir(parents=True, exist_ok=True)
EVENTS = {
    1998: "1998-adcc-world-championship", 1999: "1999-adcc-world-championship", 2000: "2000-adcc-world-championship",
    2001: "2001-adcc-world-championship", 2003: "2003-adcc-world-championship", 2005: "2005-adcc-world-championship",
    2007: "2007-adcc-world-championships", 2009: "2009-adcc-world-championships", 2011: "2011-adcc-world-championship",
    2013: "2013-adcc", 2015: "2015-adcc-world-championship", 2017: "2017-adcc-world-championships",
    2019: "2019-adcc-world-championship", 2022: "2022-adcc-world-championship", 2024: "2024-adcc-world-championship",
}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"}
DELAY = 1.2

def get(url, headers=None):
    wait = 5
    for _ in range(10):
        try:
            req = urllib.request.Request(url, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=30) as r:
                time.sleep(DELAY)
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            print("  http", e.code, "waiting", wait, flush=True)
        except Exception as e:
            print("  err", e, flush=True)
        time.sleep(wait)
        wait = min(wait * 2, 120)
    return None

from html.parser import HTMLParser
class _T(HTMLParser):
    def __init__(s):
        super().__init__(convert_charrefs=True); s.out = []; s.skip = 0
    def handle_starttag(s, t, a):
        if t in ("script", "style", "template"): s.skip += 1
    def handle_endtag(s, t):
        if t in ("script", "style", "template") and s.skip: s.skip -= 1
    def handle_data(s, d):
        if not s.skip: s.out.append(d)

def text(h):
    p = _T(); p.feed(h)
    return " ".join(" ".join(p.out).split())

def meta(slug):
    h = get(f"https://digitsu.com/events/{slug}") or ""
    t = text(h)
    d = re.search(r"((?:[A-Z][a-z]{2} \d{1,2}(?: - (?:[A-Z][a-z]{2} )?\d{1,2})?, \d{4}))", t)
    pl = re.search(r"corrections\. (.*?) ADCC (?:Next|Previous)", t)
    pages = max([1] + [int(x) for x in re.findall(r"matchups\?page=(\d+)", h)])
    return (d.group(1) if d else ""), (pl.group(1).strip() if pl else ""), pages

def main(years):
    metas = json.loads((DATA / "meta_digitsu.json").read_bytes().decode("utf-8", "replace")) if (DATA / "meta_digitsu.json").exists() else {}
    for y in years:
        slug = EVENTS[y]
        out = DATA / f"digitsu_{y}.tsv"
        if out.exists():
            print(y, "done already"); continue
        dates, place, pages = meta(slug)
        metas[str(y)] = {"dates": dates, "place": place, "digitsu": slug}
        (DATA / "meta_digitsu.json").write_text(json.dumps(metas, indent=1, ensure_ascii=False), encoding="utf-8")
        items = []  # (w, l, method, weight, link) in listing order
        for p in range(1, pages + 1):
            h = get(f"https://digitsu.com/events/{slug}/matchups?page={p}", {"Turbo-Frame": "matchups-table"}) or ""
            for tr in re.findall(r"(?s)<tr\b.*?</tr>", h):
                tds = [text(td) for td in re.findall(r"(?s)<td\b.*?</td>", tr)]
                if len(tds) < 5:
                    continue
                lk = re.search(r"/matchups/[a-z0-9-]+", tr)
                items.append((tds[0], tds[2], tds[3], tds[4], lk.group(0) if lk else ""))
        print(y, slug, "pages", pages, "rows", len(items), "with detail", sum(1 for i in items if i[4]), flush=True)
        rows, bad = [], []
        for i, (w, l_, meth, wt, l) in enumerate(items):
            stage, div = "", wt
            if l:
                c = CACHE / (l.split("/")[-1] + ".txt")
                if c.exists():
                    t = c.read_text(encoding="utf-8")
                else:
                    h = get("https://digitsu.com" + l)
                    t = ""
                    if h is not None:
                        t = text(h)
                        m = re.search(r"Result (.*?) (?:Full rivalry|Watch this match|All matchups)", t)
                        t = m.group(1) if m else t[:600]
                        c.write_text(t, encoding="utf-8")
                m = re.match(r"^(.*?) def (.*?)(?: by (.*?))?(?: Division (.*?))?(?: Attire (.*?))?(?: Stage (.*?))?$", t)
                if m:
                    w, l_, meth = m.group(1), m.group(2), m.group(3) or meth
                    div = m.group(4) or wt
                    stage = re.split(r" About this match", m.group(6) or "")[0]
                else:
                    bad.append(l)
            if meth.lower() == "unknown":
                meth = ""
            rows.append("\t".join([w, l_, meth, div, stage, l]))
        out.write_text("\n".join(rows) + "\n", encoding="utf-8")
        if bad:
            (DATA / f"digitsu_{y}.bad").write_text("\n".join(bad), encoding="utf-8")
        print(y, "saved", len(rows), "bad", len(bad), flush=True)

if __name__ == "__main__":
    ys = [int(a) for a in sys.argv[1:]] or [2024, 2022, 2019, 2017, 2015, 2013, 2011, 2009, 2007, 2005, 2003, 2001, 2000, 1999, 1998]
    main(ys)
