"""Build one bracket page per ADCC World Championship from Digitsu match data + Wikipedia podiums.

Inputs (build/data/):
  digitsu_<year>.tsv   winner \t loser \t method \t division label \t stage
  wiki.json            Wikipedia podium / superfight tables
  meta.json            {year: {"place":..., "dates":...}}
Output: site/adcc-<year>.html and site/index.html
"""
import json, re, unicodedata, html, sys
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SITE = ROOT.parent / "site"
YEARS = [1998, 1999, 2000, 2001, 2003, 2005, 2007, 2009, 2011, 2013, 2015, 2017, 2019, 2022, 2024, 2026]
TEMPLATE = (ROOT / "template.html").read_text(encoding="utf-8")
WIKI = json.loads((DATA / "wiki.json").read_text(encoding="utf-8"))
def _rd(p):
    b = p.read_bytes()
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("cp1252")
META = json.loads(_rd(DATA / "meta_digitsu.json"))
LOG = []

# ---------- names ----------
def norm(n):
    n = unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r'"[^"]*"', " ", n)
    n = re.sub(r"\(.*?\)", " ", n)
    n = re.sub(r"[^a-z ]", " ", n)
    return " ".join(n.split())

ALIASES = {  # Wikipedia spelling -> Digitsu spelling differences that token matching misses
    "mica galvao": "micael galvao", "bia mesquita": "beatriz mesquita", "cyborg abreu": "roberto abreu",
    "ronaldo souza": "ronaldo souza", "jacare": "ronaldo souza", "gabi garcia": "gabrielle garcia",
    "nicholas meregali": "nicholas meregali", "nick rodriguez": "nicholas rodriguez",
}

def _tok_eq(x, y):
    if x == y:
        return True
    if min(len(x), len(y)) < 4 or abs(len(x) - len(y)) > 1:
        return False
    # edit distance <= 1
    if len(x) == len(y):
        return sum(c != d for c, d in zip(x, y)) <= 1
    if len(x) > len(y):
        x, y = y, x
    return any(y[:i] + y[i + 1:] == x for i in range(len(y)))

NICK = {"mike": "michael", "leo": "leonardo", "rafa": "rafael", "jj": "jean", "jt": "jonathan", "pj": "paul", "nick": "nicholas", "gabi": "gabrielle", "bia": "beatriz", "mica": "micael",
        "cyborg": "roberto", "buchecha": "marcus", "jacare": "ronaldo", "xande": "alexandre", "vinny": "vinicius",
        "joao": "joao", "dj": "dj"}

def same(a, b):
    a, b = norm(a), norm(b)
    a, b = ALIASES.get(a, a), ALIASES.get(b, b)
    if not a or not b:
        return False
    if a == b:
        return True
    ta = [NICK.get(t, t) for t in a.split()]
    tb = [NICK.get(t, t) for t in b.split()]
    if sorted(ta) == sorted(tb):
        return True
    first_ok = _tok_eq(ta[0], tb[0]) or (min(len(ta[0]), len(tb[0])) >= 3 and (ta[0].startswith(tb[0]) or tb[0].startswith(ta[0])))
    if _tok_eq(ta[-1], tb[-1]) and first_ok:
        return True
    if _tok_eq(ta[0], tb[0]) and any(_tok_eq(x, y) for x in ta[1:] for y in tb[1:]):
        return True
    common = sum(1 for x in ta if any(_tok_eq(x, y) for y in tb))
    return common >= 2

def clean_wiki_name(c):
    c = re.sub(r"\s*\([A-Z]{3}\).*$", "", c or "").strip()
    c = re.sub(r"\s*\(\d+/\d+\)$", "", c).strip()
    return c.replace('"Pato" ', "").replace("Simõess", "Simões")

# ---------- divisions ----------
MEN = [("m66", "Men −66 kg", "−66 kg"), ("m77", "Men −77 kg", "−77 kg"), ("m88", "Men −88 kg", "−88 kg"),
       ("m99", "Men −99 kg", "−99 kg"), ("p99", "Men +99 kg", "+99 kg"), ("abs", "Men absolute", "Absolute")]
WOMEN_OLD = [("w60", "Women −60 kg", "W −60 kg"), ("wp60", "Women +60 kg", "W +60 kg")]
WOMEN_2005 = [("w60", "Women −60 kg", "W −60 kg"), ("wp60", "Women +60 kg", "W +60 kg"), ("wabs", "Women absolute", "W absolute")]
WOMEN_2007 = [("w55", "Women −55 kg", "W −55 kg"), ("w60", "Women −60 kg", "W −60 kg"), ("w67", "Women −67 kg", "W −67 kg"),
              ("wp67", "Women +67 kg", "W +67 kg"), ("wabs", "Women absolute", "W absolute")]
WOMEN_NEW = [("w55", "Women −55 kg", "W −55 kg"), ("w65", "Women −65 kg", "W −65 kg"),
             ("wp65", "Women +65 kg", "W +65 kg"), ("wabs", "Women absolute", "W absolute")]

def wiki_key(label, year):
    l = label.lower().replace("–", "-").replace("−", "-")
    for word, k in (("super heavy", "p99"), ("medium heavy", "m88"), ("heavyweight", "m99"), ("middleweight", "m77"), ("featherweight", "m66")):
        if word in l:
            return k
    w = "women" in l
    if "absolute" in l:
        return "wabs" if w else "abs"
    m = re.search(r"(\+?)-?\s*(\d+)", l)
    if not m:
        return None
    plus, n = m.group(1) == "+", int(m.group(2))
    if w or n in (55, 60, 67) or (n == 65 and year >= 2024):
        return {55: "w55", 60: "wp60" if plus else "w60", 65: "wp65" if plus else "w65", 67: "wp67" if plus else "w67"}.get(n)
    return {66: "m66", 77: "m77", 88: "m88", 99: "p99" if plus else "m99"}.get(n)

def podiums(year):
    out = {}
    for t in WIKI:
        if t["h"].endswith(f"ADCC {year}"):
            last = None
            for row in t["rows"][1:]:
                if len(row) == 1 and last:  # bronze on a row of its own (2024 table)
                    out[last] = (out[last] + ["", ""])[:2] + [clean_wiki_name(row[0])]
                    continue
                if len(row) < 2:
                    continue
                k = wiki_key(row[0], year)
                if k:
                    out[k] = [clean_wiki_name(c) for c in row[1:4]]
                    last = k
    # women's champions table fills women's gold for years without event table rows
    for t in WIKI:
        if "Women's Submission" in t["h"]:
            hdr = t["rows"][0]
            for row in t["rows"][1:]:
                if row and row[0] == str(year):
                    for i, c in enumerate(row[2:], start=2):
                        c = clean_wiki_name(c)
                        if c and c not in ("-", "—", "N/A") and i < len(hdr):
                            k = wiki_key("women " + hdr[i], year)
                            if k and k not in out:
                                out[k] = [c, "", ""]
    return out

def superfights(year):
    for t in WIKI:
        if "Superfight Champions" in t["h"]:
            return [(clean_wiki_name(r[2]), r[3]) for r in t["rows"][1:] if r[0] == str(year)]
    return []

def label_key(lbl, year):
    l = (lbl or "").lower()
    if not l.strip():
        return "?"
    if "absolute" in l:
        return "abs?"  # men or women decided by podium overlap
    k = wiki_key(l, year)
    return k or "?"

# ---------- matches ----------
STAGE = {"semi final": 1, "semi-final": 1, "quarter-final": 2, "semi-finals": 1, "semifinals": 1, "quarter-finals": 2, "quarterfinals": 2, "round of 16": 3,
         "round of 32": 4, "round of 64": 5, "round of 128": 6, "eighth-finals": 3}
GENERIC = {"points": "Points", "decision": "Ref decision", "penalty": "Penalties", "advantage": "Advantage",
           "submission": "Submission", "dq": "DQ", "disqualification": "DQ", "forfeit": "Forfeit",
           "walkover": "Walkover", "injury": "Injury", "": ""}

def how(method):
    m = re.split(r" About this match", method or "")[0].strip()
    g = GENERIC.get(m.lower())
    if g is not None:
        return g
    return "Sub · " + m

def stage_of(s):
    s = (s or "").lower().strip()
    if s.startswith("final"):
        return "F"
    if "3rd" in s or "third" in s or "bronze" in s:
        return "B"
    if "super" in s:
        return "S"
    if s.startswith("round 1") or s.startswith("rd1"):
        return None  # first round: depth depends on bracket size
    for k, v in STAGE.items():
        if s.startswith(k):
            return v
    return None

FIX = {"Cobrinha Cobrinha": "Rubens Charles", "JT Tores": "JT Torres", "Kareem Barkalev": "Karimula Barkalaev",
       "Shioda Sayaka": "Sayaka Shioda", "Kikuta Sanae": "Sanae Kikuta", "Hashi Takayo": "Takayo Hashi"}

def load(year):
    p = DATA / f"digitsu_{year}.tsv"
    if not p.exists():
        return []
    rows, seen = [], {}
    for line in p.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) < 5:
            continue
        w, l, meth, div, st = parts[:5]
        w, l = FIX.get(w.strip(), w.strip()), FIX.get(l.strip(), l.strip())
        m = dict(w=w.strip(), l=l.strip(), how=how(meth), raw=meth, div=div, st=stage_of(st), sraw=st, i=len(seen))
        key = (frozenset((norm(m["w"]), norm(m["l"]))), m["st"], label_key(div, year))
        if key not in seen:  # same match under another spelling?
            for k2, o in seen.items():
                if k2[1] == m["st"] and k2[2] == key[2] and same(o["w"], m["w"]) and same(o["l"], m["l"]):
                    key = k2
                    break
        if key in seen:  # duplicate entry: keep the more specific method
            o = seen[key]
            if o["how"] in ("Submission", "") and m["how"].startswith("Sub ·"):
                o["how"] = m["how"]
            continue
        seen[key] = m
        rows.append(m)
    return rows

def components(ms):
    parent = list(range(len(ms)))
    def f(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    by = defaultdict(list)
    for i, m in enumerate(ms):
        by[norm(m["w"])].append(i)
        by[norm(m["l"])].append(i)
    for idx in by.values():
        for j in idx[1:]:
            parent[f(j)] = f(idx[0])
    g = defaultdict(list)
    for i in range(len(ms)):
        g[f(i)].append(ms[i])
    return list(g.values())

def assign(year, rows, pods, divs):
    """Return {div_id: [matches]} using labels, connectivity and podium names."""
    groups = defaultdict(list)
    for m in rows:
        if m["st"] == "S":
            continue
        groups[label_key(m["div"], year)].append(m)
    out = defaultdict(list)
    pending = []
    ids = [d[0] for d in divs]
    shared = groups.pop("?", [])
    for lk, ms in groups.items():
        for comp in components(ms):
            names = {norm(x) for m in comp for x in (m["w"], m["l"])}
            score = {}
            for k, pod in pods.items():
                if k not in ids:
                    continue
                score[k] = sum(2 if i == 0 else 1 for i, p in enumerate(pod) if p and any(same(p, n) for n in names))
            cand = None
            if lk in ids:
                cand = lk
                # a known label wins unless the podium clearly says otherwise
                best = max(score, key=score.get) if score else None
                if best and best != lk and score[best] >= 1 and score.get(lk, 0) == 0:
                    cand = best
                elif len(comp) <= 2 and score.get(lk, 0) == 0 and lk in pods and not any(
                        same(x, n) for m in groups[lk] if m not in comp for x in (m["w"], m["l"]) for n in names):
                    cand = None  # isolated, probably mislabeled: decide by where these fighters fought
                    pending.append((names, comp, lk))
                    continue
            else:
                pool = {k: v for k, v in score.items() if (lk != "abs?" or k in ("abs", "wabs"))}
                if pool and max(pool.values()) > 0:
                    cand = max(pool, key=pool.get)
                elif lk == "abs?":
                    cand = "abs"
            if cand is None:
                pending.append((names, comp, lk))
                continue
            out[cand].extend(comp)
    # second pass: the weight class these fighters were placed in elsewhere
    for names, comp, lk in pending:
        votes = defaultdict(int)
        for k, mlist in out.items():
            if k in ("abs", "wabs"):
                continue
            for m in mlist:
                for x in (m["w"], m["l"]):
                    if any(same(x, n) for n in names):
                        votes[k] += 1
        if votes:
            out[max(votes, key=votes.get)].extend(comp)
        else:
            shared.extend(comp)
    return out, shared

def ms(m):
    return f"|{m['w']}||{m['l']}|{m['how']}" if m else ""

def bracket(ms_, pod, shared=()):
    own = len(ms_)
    pool = list(ms_) + list(shared)
    used = set()
    def take(pred):
        for i, m in enumerate(pool):
            if i not in used and pred(m):
                used.add(i)
                return m
        return None
    g, s_ = (pod[0], pod[1]) if pod and len(pod) > 1 and pod[0] and pod[1] else (None, None)
    pair = lambda m: g and ((same(m["w"], g) and same(m["l"], s_)) or (same(m["w"], s_) and same(m["l"], g)))
    f = take(lambda m: m["st"] == "F" and pair(m))
    if not f and g:
        f = take(lambda m: m["st"] is None and pair(m))
    if not f and g:
        f = take(lambda m: m["st"] == "F" and same(m["w"], g))
    if not f and not g:
        f = next((m for m in pool[:own] if m["st"] == "F"), None)
        if f:
            used.add(pool.index(f))
    # listing order: is the final near the end (ascending) or the start?
    idx = sorted(m["i"] for m in pool)
    sign = 1 if not f or not idx or f["i"] >= idx[len(idx) // 2] else -1
    known = [x for m in pool[:own] for x in (m["w"], m["l"])] + [x for x in (pod or []) if x]
    base = pool[:own] + [m for m in pool[own:] if any(same(m["w"], x) or same(m["l"], x) for x in known)]
    wcache = {}
    def wins(name):
        if name not in wcache:
            wcache[name] = sum(1 for m in base if same(m["w"], name))
        return wcache[name]
    def latest(pred):  # the win against the opponent with the most wins is the later round
        c = [(wins(m["l"]), m["i"] * sign, i) for i, m in enumerate(pool) if i not in used and pred(m)]
        if not c:
            return None
        i = max(c)[-1]
        used.add(i)
        return pool[i]
    if not f and not g and pod and pod[0]:  # only the champion is known
        f = latest(lambda m: m["st"] in (None, "F") and same(m["w"], pod[0]) and m in pool[:own])
    p3 = pod[2] if pod and len(pod) > 2 and pod[2] else None
    b = take(lambda m: m["st"] == "B" and (same(m["w"], p3) if p3 else m in pool[:own]))
    if not b and pod and len(pod) > 2 and pod[2] and not any(isinstance(m["st"], int) for m in pool):
        b = latest(lambda m: m["st"] is None and same(m["w"], pod[2]))
    depths = [m["st"] for m in pool if isinstance(m["st"], int)]
    maxd = max(depths) if depths else 0
    if any(m["st"] is None for m in pool):
        cw = max([wins(x) for x in known] or [0]) + (0 if f else 1)  # most wins = number of rounds
        maxd = max(maxd, min(5, cw - 1))
    slots = [f["w"], f["l"]] if f else ([pod[0], pod[1]] if pod and pod[0] else [None, None])
    cols, placed = [], []
    for d in range(1, maxd + 1):
        col, nxt = [], []
        for p in slots:
            m = take(lambda m, p=p, d=d: m["st"] == d and p and same(m["w"], p)) if p else None
            if not m and p:  # stage label missing: accept an unlabelled win by this fighter
                m = latest(lambda m, p=p: m["st"] is None and same(m["w"], p))
            if not m and p:  # stage label wrong: accept another round's win by this fighter
                m = take(lambda m, p=p, d=d: isinstance(m["st"], int) and m["st"] != d and same(m["w"], p)
                         and not any(isinstance(o["st"], int) and o["st"] == m["st"] and same(o["w"], p) for o in placed))
            if m:
                placed.append(m)
            col.append(m)
            nxt += [m["w"], m["l"]] if m else [None, None]
        cols.append(col)
        slots = nxt
    # drop leading rounds that hold almost nothing (byes / unrecorded early rounds)
    while cols and sum(1 for m in cols[-1] if m) == 0:
        cols.pop()
    if not b and cols and len(cols[0]) == 2 and all(cols[0]):
        l1, l2 = cols[0][0]["l"], cols[0][1]["l"]
        b = take(lambda m: (same(m["w"], l1) and same(m["l"], l2)) or (same(m["w"], l2) and same(m["l"], l1)))
    shown = [m for m in [f, b] + placed if m]
    dup = lambda m: any({norm(m["w"]), norm(m["l"])} == {norm(o["w"]), norm(o["l"])} or
                        (same(m["w"], o["w"]) and same(m["l"], o["l"])) for o in shown)
    claimed = [pool[i] for i in used if i >= own]
    extra = [m for i, m in enumerate(pool) if i < own and i not in used and not dup(m)]
    # a sparse opening round (prelims around byes) reads better as a list
    pre = []
    if len(cols) >= 4 and sum(1 for m in cols[-1] if m) <= len(cols[-1]) // 2:
        pre = [m for m in cols.pop() if m]
    cols.reverse()
    return cols, f, b, extra, claimed, pre

def render_rounds(cols):
    out = []
    for col in cols:
        out.append([ms(m) if m else "||||Not on record" for m in col])
    return out

def build_year(year):
    rows = load(year)
    for m in rows:
        if any(same(m["w"], w) and same(m["l"], l) or same(m["w"], l) and same(m["l"], w) for w, l in superfights(year)):
            m["st"] = "S"
    pods = podiums(year)
    divs = list(MEN)
    keys = set(pods)
    if year >= 2024:
        divs += [d for d in WOMEN_NEW if d[0] in keys or d[0] != "wabs"]
    elif year >= 2009:
        divs += WOMEN_OLD
    elif year == 2007:
        divs += WOMEN_2007
    elif year == 2005:
        divs += WOMEN_2005
    groups, shared = assign(year, rows, pods, divs)
    D = []
    order = sorted(divs, key=lambda d: d[0] in ("abs", "wabs"))  # weight classes claim first
    built = {}
    for did, name, short in order:
        mlist = groups.get(did, [])
        pod = pods.get(did)
        if not mlist and not pod:
            continue
        cols, f, b, extra, claimed, pre = bracket(mlist, pod, shared)
        ids_ = {id(m) for m in claimed}
        shared = [m for m in shared if id(m) not in ids_]
        built[did] = (mlist, cols, f, b, extra, pre)
    left = []
    for m in shared:
        hit = None
        for did, (_, cols, f, b, extra, pre) in built.items():
            names = [x for c in cols for mm in c if mm for x in (mm["w"], mm["l"])] + [x for mm in (f, b) if mm for x in (mm["w"], mm["l"])]
            n = sum(1 for p in (m["w"], m["l"]) if any(same(p, x) for x in names))
            if n and (not hit or n > hit[1] or (n == hit[1] and hit[0] in ("abs", "wabs"))):
                hit = (did, n)
        if hit:
            built[hit[0]][4].append(m)
        else:
            left.append(m)
    shared = left
    if shared:
        LOG.append(f"{year}: {len(shared)} unlabelled matches not placed in any bracket, e.g. " + "; ".join(f"{m['w']} v {m['l']}" for m in shared[:3]))
    for did, name, short in divs:
        if did not in built:
            continue
        mlist, cols, f, b, extra, pre = built[did]
        if pre:
            d_pre = [ms(m) for m in pre]
        else:
            d_pre = None
        pod = pods.get(did)
        d = {"id": did, "n": name, "short": short, "r": render_rounds(cols)}
        if f: d["f"] = ms(f)
        if b: d["b"] = ms(b)
        notes = []
        if pod and pod[0]:
            p = [pod[0], pod[1] if len(pod) > 1 else "", pod[2] if len(pod) > 2 else ""]
            if f and not same(f["w"], p[0]):
                LOG.append(f"{year} {did}: final winner {f['w']} vs wiki gold {p[0]}")
                notes.append(f"Sources disagree on the champion: Digitsu records {f['w']} winning the final, Wikipedia lists {p[0]}.")
            d["pod"] = [f["w"] if f else p[0], f["l"] if f else p[1], b["w"] if b else p[2]]
        if not mlist and not cols and not f:
            notes.append("No individual match results are on record for this division; podium from Wikipedia.")
        elif any("Not on record" in s for r in d["r"] for s in r) or not f:
            notes.append("Dashed boxes are matches missing from the match record.")
        if extra:
            d["x"] = [ms(m) for m in extra]
        if d_pre:
            d["pre"] = d_pre
        if notes:
            d["note"] = " ".join(notes)
        D.append(d)
    sfs = [m for m in rows if m["st"] == "S"]
    return D, sfs

YEAR_LINKS = lambda cur: '<a class="home" href="index.html">Home</a>' + "".join(
    f'<a href="adcc-{y}.html"{" aria-current=page" if y == cur else ""}>{y}</a>' for y in YEARS)

E = html.escape

def superfight_html(year, sfs):
    items = []
    wiki_sf = superfights(year)
    for w, l in wiki_sf:
        dm = next((m for m in sfs if same(m["w"], w) or same(m["l"], w)), None)
        meth = f" · {dm['how']}" if dm and dm["how"] else ""
        items.append(f"<p><b>{E(w)}</b> def. {E(l)}{E(meth)}</p>")
    for m in sfs:
        if not any(same(m["w"], w) or same(m["l"], w) for w, _ in wiki_sf):
            items.append(f"<p><b>{E(m['w'])}</b> def. {E(m['l'])}{E(' · ' + m['how'] if m['how'] else '')}</p>")
    if not items:
        return ""
    h = "Superfight" if len(items) == 1 else "Superfights"
    return f'<section class="sf"><div class="wrap">\n  <h2>{h}</h2>\n  ' + "\n  ".join(items) + "\n</div></section>"

PLACE = {2000: "Abu Dhabi, United Arab Emirates", 2001: "Abu Dhabi, United Arab Emirates", 2003: "São Paulo, Brazil",
         2005: "Long Beach, California", 2007: "Trenton, New Jersey", 2009: "Barcelona, Spain", 2015: "São Paulo, Brazil",
         2017: "Espoo, Finland"}
MONTHS = dict(Jan="January", Feb="February", Mar="March", Apr="April", May="May", Jun="June", Jul="July", Aug="August",
              Sep="September", Oct="October", Nov="November", Dec="December")

def nice_dates(d):
    m = re.match(r"([A-Z][a-z]{2}) (\d+)(?: - (?:([A-Z][a-z]{2}) )?(\d+))?, (\d{4})", d or "")
    if not m:
        return d or ""
    mo, a, mo2, b, y = m.groups()
    if b and mo2 and mo2 != mo:
        return f"{a} {MONTHS[mo]} – {b} {MONTHS[mo2]} {y}"
    return f"{a}–{b} {MONTHS[mo]} {y}" if b else f"{a} {MONTHS[mo]} {y}"

def meta_of(year):
    m = dict(META.get(str(year), {}))
    if year in PLACE or not m.get("place"):
        m["place"] = PLACE.get(year, m.get("place", ""))
    m["dates"] = nice_dates(m.get("dates"))
    return m

def page(year, D, sfs):
    meta = meta_of(year)
    champ = lambda k: next(((d.get("pod") or [d["f"].split("|")[1] if d.get("f") else ""])[0] for d in D if d["id"] == k), "")
    abs_c = champ("abs")
    intro = f"{meta.get('place', '')} · {meta.get('dates', '')}."
    if abs_c:
        intro += f" {abs_c} won the absolute."
    wsf = superfights(year)
    if wsf:
        intro += " Superfight: " + "; ".join(f"{w} def. {l}" for w, l in wsf) + "."
    prev_ = YEARS[YEARS.index(year) - 1] if YEARS.index(year) > 0 else None
    next_ = YEARS[YEARS.index(year) + 1] if YEARS.index(year) < len(YEARS) - 1 else None
    pn = (f'<a href="adcc-{prev_}.html">← ADCC {prev_}</a>' if prev_ else "<span></span>") + \
         (f'<a href="adcc-{next_}.html">ADCC {next_} →</a>' if next_ else "<span></span>")
    slug = meta.get("digitsu", "")
    footer = (f'Match results from <a href="https://digitsu.com/events/{E(slug)}">Digitsu</a>; podiums and superfights cross-checked with '
              '<a href="https://en.wikipedia.org/wiki/ADCC_Submission_Fighting_World_Championship">Wikipedia</a>. '
              'Seeds were not recorded for this edition. Where the record is incomplete the gaps are shown as dashed boxes, '
              'and matches that could not be placed in the bracket are listed under it.')
    search = (f"Tournament brackets and results for the {year} ADCC Submission Fighting World Championship. Pick a division to see "
              "every recorded match from the early rounds to the final, with winners and how each match was won, plus the podiums "
              "and superfight. Looks like a sports results bracket with a dark scoreboard header.")
    return (TEMPLATE.replace("__TITLE__", f"ADCC {year} brackets").replace("__SEARCH__", E(search))
            .replace("__YEARS__", YEAR_LINKS(year)).replace("__H1__", f"ADCC {year} World Championship")
            .replace("__INTRO__", E(intro)).replace("__SUPERFIGHT__", superfight_html(year, sfs))
            .replace("__PREVNEXT__", pn).replace("__FOOTER__", footer)
            .replace("__DATA__", json.dumps(D, ensure_ascii=False, indent=0).replace("</", "<\\/")))

def page_2026():
    """Reuse the hand-checked 2026 page, adding the edition bar and prev/next links."""
    src = (ROOT.parent / "ADCC 2026 brackets.html").read_text(encoding="utf-8")
    css = ('.yrs{display:flex;gap:2px;overflow-x:auto;padding:10px 0 0}.yrs a{flex:none;color:#9c99a3;text-decoration:none;'
           'font:700 16px "Barlow Condensed",sans-serif;padding:8px 10px;min-height:40px;display:flex;align-items:center;border-radius:4px}'
           '.yrs a:hover{background:#24242a;color:#fff}.yrs a[aria-current]{background:var(--red);color:#fff}.yrs a.home{color:#f5f3f0}'
           'header{padding-top:0!important}header h1{margin-top:18px}.pn{display:flex;justify-content:space-between;padding:20px 0 0;font-weight:600}.pn a{color:var(--ink)}')
    src = src.replace("</style>\n</head>", css + "\n</style>\n</head>", 1)
    src = src.replace("<header>\n", f'<header>\n  <div class="wrap"><nav class="yrs" aria-label="Editions">{YEAR_LINKS(2026)}</nav></div>\n', 1)
    src = src.replace("</tbody></table>\n</section>", '</tbody></table>\n  <div class="pn"><a href="adcc-2024.html">← ADCC 2024</a><span></span></div>\n</section>', 1)
    src = src.replace("show(location.hash.slice(1));\n", 'show(location.hash.slice(1));\n{const y=document.querySelector(".yrs [aria-current]");if(y)y.parentElement.scrollLeft=y.offsetLeft-y.parentElement.clientWidth/2;}\n', 1)
    return src

def index(all_d, n_matches):
    gold = lambda d: (d.get("pod") or [d["f"].split("|")[1] if d.get("f") else ""])[0]
    rows = []
    for y in YEARS:
        D = all_d[y]
        meta = meta_of(y) if y != 2026 else {"place": "Tauron Arena, Kraków, Poland", "dates": "12–13 September 2026"}
        champs = [f'<li><a href="adcc-{y}.html#{d["id"]}"><small>{E(d["short"])}</small>{E(gold(d))}</a></li>' for d in D if gold(d)]
        rows.append(f'<article><a class="yr" href="adcc-{y}.html"><b>{y}</b><span>{E(meta.get("place", ""))}<br>{E(meta.get("dates", ""))}</span></a><ul>{"".join(champs)}</ul></article>')
    # title leaderboard: division golds (weight + absolute) and superfights, names merged across spellings
    people = []  # [display, weight, absolute, superfight, years]
    def add(name, kind, y):
        if not name:
            return
        for p in people:
            if same(p[0], name):
                p[kind] += 1; p[4].add(y); return
        p = [name, 0, 0, 0, {y}]; p[kind] += 1; people.append(p)
    for y in YEARS:
        for d in all_d[y]:
            add(gold(d), 2 if d["id"] in ("abs", "wabs") else 1, y)
        for w, _ in superfights(y):
            add(w, 3, y)
    people.sort(key=lambda p: (-(p[1] + p[2] + p[3]), -p[2], min(p[4])))
    top = people[:12]
    mx = top[0][1] + top[0][2] + top[0][3]
    bars = []
    for p in top:
        tot = p[1] + p[2] + p[3]
        seg = "".join(f'<i class="{c}" style="width:{100 * n / mx:.2f}%"></i>' for c, n in (("wt", p[1]), ("ab", p[2]), ("sf", p[3])) if n)
        parts = ", ".join(t for t in (f"{p[1]} weight" if p[1] else "", f"{p[2]} absolute" if p[2] else "", f"{p[3]} superfight" if p[3] else "") if t)
        yrs = sorted(p[4])
        span = f"{yrs[0]}" if len(yrs) == 1 else f"{yrs[0]}–{yrs[-1]}"
        bars.append(f'<li><span class="nm">{E(p[0])}</span><span class="bar">{seg}</span><b>{tot}</b><small>{E(parts)} · {span}</small></li>')
    latest = YEARS[-1]
    lc = [f'<li><a href="adcc-{latest}.html#{d["id"]}"><small>{E(d["short"])}</small>{E(gold(d))}</a></li>' for d in all_d[latest] if gold(d)]
    hosts = len({(meta_of(y).get("place") or "").split(",")[0].split("·")[-1].strip() for y in YEARS if y != 2026} | {"Kraków"})
    stats = [(str(len(YEARS)), "editions"), (f"{YEARS[0]}–{YEARS[-1]}", "years covered"), (f"{n_matches:,}", "matches on record"), (str(hosts), "host cities")]
    return (INDEX.replace("__ROWS__", "\n".join(reversed(rows))).replace("__YEARS__", YEAR_LINKS(None))
            .replace("__LATEST__", "".join(lc)).replace("__LY__", str(latest))
            .replace("__STATS__", "".join(f"<div><b>{E(a)}</b><span>{E(b_)}</span></div>" for a, b_ in stats))
            .replace("__BARS__", "\n".join(bars)))

INDEX = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ADCC World Championship brackets</title>
<meta name="claude:search" content="Home page of an archive of every ADCC Submission Fighting World Championship from 1998 to 2026: the latest champions, a leaderboard of the most ADCC titles, and every edition with its champions, each linking to full bracket pages. Looks like a sports results archive with a dark scoreboard header.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700;800&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
:root{color-scheme:light dark;--bg:light-dark(#f3f1ee,#111113);--card:light-dark(#fff,#1c1c20);--ink:light-dark(#141416,#f1efec);--mut:light-dark(#6a6870,#9c99a3);--line:light-dark(#d6d2cc,#34343b);--red:#d7263d;--gold:#d4a72c;--hd:#141416}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 Inter,system-ui,sans-serif;overflow-x:clip}
h1,h2{font-family:"Barlow Condensed",Inter,sans-serif;line-height:1.05;margin:0}
h1{font-size:clamp(40px,7vw,72px);font-weight:800}
h2{font-size:clamp(28px,4vw,38px);font-weight:800;margin-bottom:14px}
.wrap{max-width:1240px;margin:0 auto;padding:0 18px}
a:focus-visible{outline:3px solid var(--red);outline-offset:2px}
.yrs{display:flex;gap:2px;overflow-x:auto;padding:10px 0 0;scrollbar-width:thin}
.yrs a{flex:none;color:#9c99a3;text-decoration:none;font:700 16px "Barlow Condensed",sans-serif;padding:8px 10px;min-height:40px;display:flex;align-items:center;border-radius:4px}
.yrs a:hover{background:#24242a;color:#fff}
.yrs a.home{background:var(--red);color:#fff}
header{background:var(--hd);color:#f5f3f0;border-bottom:6px solid var(--red);padding-bottom:30px}
.hero{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:28px 40px;align-items:end;padding-top:26px}
header p{margin:10px 0 0;color:#b9b6bf;max-width:56ch;font-size:16px}
.cta{display:inline-flex;align-items:center;min-height:44px;margin-top:18px;padding:0 18px;background:var(--red);color:#fff;text-decoration:none;font-weight:600;border-radius:6px}
.cta:hover{background:#b81e33}
.latest h3{font:700 15px Inter,sans-serif;color:#9c99a3;margin:0 0 8px}
.latest ul{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:1px;background:#2c2c33;border:1px solid #2c2c33}
.latest a{display:block;background:var(--hd);color:#f5f3f0;text-decoration:none;padding:10px 12px;min-height:44px}
.latest a:hover{background:#24242a}
.latest small{display:block;color:#9c99a3;font-size:12.5px}
.latest a{font:700 19px/1.15 "Barlow Condensed",sans-serif}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1px;background:var(--line);border:1px solid var(--line);margin:26px 0 0}
.stats div{background:var(--card);padding:14px 16px}
.stats b{display:block;font:800 clamp(26px,4vw,40px)/1 "Barlow Condensed",sans-serif}
.stats span{color:var(--mut);font-size:13.5px}
section{padding:34px 0 0}
.lead{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.lead li{display:grid;grid-template-columns:minmax(0,190px) minmax(0,1fr) 34px;grid-template-areas:"nm bar n" "nm sm sm";column-gap:12px;align-items:center}
.lead .nm{grid-area:nm;font-weight:600}
.lead .bar{grid-area:bar;display:flex;height:16px;background:var(--card);border:1px solid var(--line);border-radius:3px;overflow:hidden}
.lead i{display:block;height:100%}
.lead .wt{background:var(--gold)}.lead .ab{background:var(--red)}.lead .sf{background:light-dark(#141416,#f1efec)}
.lead b{grid-area:n;font:800 22px/1 "Barlow Condensed",sans-serif;text-align:right}
.lead small{grid-area:sm;color:var(--mut);font-size:12.5px}
.key{display:flex;flex-wrap:wrap;gap:6px 18px;color:var(--mut);font-size:13px;margin:0 0 14px}
.key i{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:6px;vertical-align:-1px}
article{display:grid;grid-template-columns:170px minmax(0,1fr);gap:16px;border-bottom:1px solid var(--line);padding:16px 0}
.yr{color:inherit;text-decoration:none;display:flex;flex-direction:column}
.yr b{font:800 44px/1 "Barlow Condensed",sans-serif}
.yr:hover b{color:var(--red)}
.yr span{color:var(--mut);font-size:13.5px;margin-top:4px}
article ul{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:6px}
article li a{display:block;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:7px 10px;color:inherit;text-decoration:none;font-weight:600;min-height:44px}
article li a:hover{border-color:var(--red)}
article li small{display:block;color:var(--mut);font-weight:500;font-size:12.5px}
footer{color:var(--mut);font-size:13px;padding:24px 0 40px}
footer a{color:inherit}
@media(max-width:800px){.hero{grid-template-columns:1fr}.stats{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:600px){article{grid-template-columns:1fr}.yr{flex-direction:row;align-items:baseline;gap:12px}.lead li{grid-template-columns:minmax(0,1fr) 34px;grid-template-areas:"nm n" "bar bar" "sm sm";row-gap:4px}}
</style>
</head>
<body>
<header>
  <div class="wrap"><nav class="yrs" aria-label="Editions">__YEARS__</nav></div>
  <div class="wrap hero">
    <div>
      <h1>ADCC World Championship</h1>
      <p>Brackets, podiums and superfights from every edition of the world's most prestigious submission grappling event, 1998 to __LY__.</p>
      <a class="cta" href="adcc-__LY__.html">Open the __LY__ brackets</a>
    </div>
    <div class="latest">
      <h3>__LY__ champions</h3>
      <ul>__LATEST__</ul>
    </div>
  </div>
</header>
<main class="wrap">
  <div class="stats">__STATS__</div>
  <section>
    <h2>Most ADCC titles</h2>
    <p class="key"><span><i style="background:var(--gold)"></i>Weight class</span><span><i style="background:var(--red)"></i>Absolute</span><span><i style="background:light-dark(#141416,#f1efec)"></i>Superfight</span></p>
    <ol class="lead">
__BARS__
    </ol>
  </section>
  <section>
    <h2>Every edition</h2>
__ROWS__
  </section>
</main>
<footer class="wrap">Match results from <a href="https://digitsu.com/events">Digitsu</a> (2026 from FloGrappling and BJJ Doc); podiums, superfights and title counts cross-checked with <a href="https://en.wikipedia.org/wiki/ADCC_Submission_Fighting_World_Championship">Wikipedia</a>. Older editions are incomplete.</footer>
</body>
</html>
"""

def main():
    SITE.mkdir(exist_ok=True)
    all_d = {}
    for y in YEARS:
        if y == 2026:
            src = (ROOT.parent / "ADCC 2026 brackets.html").read_text(encoding="utf-8")
            # champions for the index, taken from the 2026 page's data
            D = []
            for m in re.finditer(r'\{id:"(\w+)",n:"([^"]+)",short:"([^"]+)".*?f:"([^"]+)"', src, re.S):
                D.append({"id": m.group(1), "n": m.group(2), "short": m.group(3), "f": m.group(4)})
            all_d[y] = D
            (SITE / "adcc-2026.html").write_text(page_2026(), encoding="utf-8")
            continue
        D, sfs = build_year(y)
        all_d[y] = D
        (SITE / f"adcc-{y}.html").write_text(page(y, D, sfs), encoding="utf-8")
        nm = sum(len([s for s in r if "Not on record" not in s]) for d in D for r in d["r"])
        print(y, "divisions", len(D), "bracket matches", nm, "extras", sum(len(d.get("x", [])) for d in D))
    n = sum(len(load(y)) for y in YEARS if y != 2026)
    n += len(re.findall(r'"(?:\d+|x)\|[^"|]+\|(?:\d+|x)\|', (ROOT.parent / "ADCC 2026 brackets.html").read_text(encoding="utf-8")))
    (SITE / "index.html").write_text(index(all_d, n), encoding="utf-8")
    print("\n".join(LOG))

if __name__ == "__main__":
    main()
