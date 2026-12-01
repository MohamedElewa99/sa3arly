"""Which models are on Dubizzle with many ads but thin in our data?

Dubizzle's ad pages are behind a "Security check" (we never get around it), but its cars sitemap is open and
allowed by robots.txt: one link per ad, the ad title in the link ('toyota-hilux-2027-manual-benzine-ID123.html')
and the date it last changed. No price or km, so it can't price anything: it only tells us what Dubizzle has.
Models that are missing here are then captured by hand with the browser button (sa3arly/capture), one results
page per model, and saved with source 'dubizzle'.
    py -m sa3arly dzgap                      reads the sitemap (one request) and the database
    py -m sa3arly dzgap --sitemap FILE       from a saved copy of the sitemap
    py -m sa3arly dzgap --links              plus one Dubizzle ad link per thin model (your machine only)
Prints car names and counts only (links only with --links)."""
from __future__ import annotations

import re
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from .normalize import make_key

SITEMAP = "https://www.dubizzle.com.eg/sitemaps/en/ads-cars-for-sale.xml"
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>(?:\s*<lastmod>\s*([^<\s]+)\s*</lastmod>)?")
_YEAR = re.compile(r"^(19[89]\d|20[0-3]\d)$")


_AR = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})
DESIGN = Path(__file__).resolve().parent.parent / "design" / "sa3arly.dc.html"


def key(s: str) -> str:
    """'Elantra AD', 'elantra-ad', 'ELANTRA_AD' -> 'elantraad'; Arabic spelling variants made one ('إلنترا' = 'النترا')."""
    return re.sub(r"[^a-z0-9؀-ۿ]+", "", (s or "").lower().translate(_AR))


def arabic_names(path: Path = DESIGN) -> dict:
    """English -> Arabic car names from the app's search map (design file, `var AL = {...}`), e.g. 'hilux' -> 'هايلكس'."""
    try:
        src = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    m = re.search(r"var AL = \{(.*?)\n\s*\};", src, re.S)
    return {k1 or k2: v for k1, k2, v in re.findall(r"(?:'([^']+)'|([a-z0-9]+))\s*:\s*'([^']+)'", m.group(1))} if m else {}


def fetch_sitemap(url: str = SITEMAP, timeout: int = 60) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) sa3arly-sitemap-check",
                                               "Accept": "application/xml,text/xml"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", "replace")
    if "<urlset" not in body[:2000]:
        raise RuntimeError("the sitemap didn't come back as a sitemap (blocked or moved): stopping, nothing retried")
    return body


def ads(xml: str) -> list[tuple[str, str, str]]:
    """(link, title words, lastmod) of every car ad in the sitemap."""
    out = []
    for link, mod in _LOC.findall(xml):
        m = re.search(r"/ad/([^/]+?)-ID\d+\.html$", link)
        if m:
            out.append((link, unquote(m.group(1)).lower(), mod or ""))
    return out


@dataclass
class Catalog:
    """Our makes and models, keyed for matching titles: make key -> {model key: (make, model)}."""
    makes: dict = field(default_factory=dict)                  # make key -> display name
    models: dict = field(default_factory=lambda: defaultdict(dict))
    by_model: dict = field(default_factory=lambda: defaultdict(set))   # model key -> {make key}
    arabic_makes: dict = field(default_factory=dict)                    # Arabic key -> make key

    def add(self, make: str, model: str):
        mk, mo = make_key(make), key(model)
        if not mk or not mo or mo in ("other", "others"):
            return
        self.makes.setdefault(mk, make)
        self.models[mk].setdefault(mo, (self.makes[mk], model))
        self.by_model[mo].add(mk)

    def add_arabic(self, names: dict):
        """Arabic spellings of the makes and models we have: 'تويوتا-هايلكس' finds Toyota Hilux."""
        for en, ar in names.items():
            k, a = key(en), key(ar)
            if not a:
                continue
            mk = make_key(en)
            if mk in self.makes:
                self.arabic_makes[a] = mk
            for m in list(self.models):
                # the same name, or the only model of that family ('elantra' -> our 'Elantra AD')
                hit = [k] if k in self.models[m] else [x for x in self.models[m] if len(k) >= 3 and x.startswith(k)]
                if len(hit) == 1 and a not in self.models[m]:
                    self.models[m][a] = self.models[m][hit[0]]
                    self.by_model[a].add(m)


def _model_in(cat: Catalog, mk: str, words: list[str]):
    """The longest run of title words (1-3, from the start) that is a model of this make."""
    for n in (3, 2, 1):
        if len(words) >= n:
            k = key("".join(words[:n]))
            if k in cat.models[mk]:
                return cat.models[mk][k]
    if words:                                      # 'elantra' for our only 'Elantra AD': a family name, when unique
        w = key(words[0])
        fam = {v for k, v in cat.models[mk].items() if k.startswith(w) and len(w) >= 3}
        if len(fam) == 1:
            return next(iter(fam))
    return None


def parse_title(cat: Catalog, title: str):
    """(make, model or None, year or None) from an ad title like 'toyota-hilux-2027-manual-benzine'; None if no make."""
    words = [w for w in title.split("-") if w]
    year = next((int(w) for w in words if _YEAR.match(w)), None)
    for i in range(len(words)):
        for n in (3, 2, 1):                        # 'land-rover', 'alfa-romeo', 'mercedes-benz', 'بي-ام-دبليو'
            if i + n > len(words):
                continue
            for cand in ("".join(words[i:i + n]), " ".join(words[i:i + n])):
                mk = cat.arabic_makes.get(key(cand)) or make_key(cand)
                if mk in cat.makes:
                    rest = words[:i] + words[i + n:]
                    # right after the make, else anywhere in the title ('elantra-2019-hyundai')
                    m = _model_in(cat, mk, words[i + n:]) or next(
                        (m for j in range(len(rest)) if (m := _model_in(cat, mk, rest[j:]))), None)
                    return cat.makes[mk], m[1] if m else None, year
    for i in range(len(words)):                    # no make written ('gle-450-2025'): a model name only one make has
        for n in (3, 2, 1):
            k = key("".join(words[i:i + n]))
            if len(k) >= 3 and len(cat.by_model.get(k, ())) == 1:
                mk = next(iter(cat.by_model[k]))
                return cat.makes[mk], cat.models[mk][k][1], year
    return None


def gap(cat: Catalog, dz_ads: list, ours: dict, min_ads: int = 10, max_ours: int = 5) -> dict:
    """ours: (make, model) -> our recent ad count. Returns the summary and the thin models, most Dubizzle ads first."""
    per = defaultdict(lambda: {"n": 0, "years": Counter(), "link": None})
    no_make = no_model = 0
    for link, title, _ in dz_ads:
        r = parse_title(cat, title)
        if not r:
            no_make += 1
            continue
        mk, mo, y = r
        if not mo:
            no_model += 1
            continue
        p = per[(mk, mo)]
        p["n"] += 1
        p["link"] = p["link"] or link
        if y:
            p["years"][y] += 1
    thin = []
    for (mk, mo), p in per.items():
        have = ours.get((mk, mo), 0)
        if p["n"] >= min_ads and have <= max_ours:
            ys = sorted(p["years"])
            thin.append({"make": mk, "model": mo, "dubizzle": p["n"], "ours": have,
                         "years": f"{ys[0]}–{ys[-1]}" if ys else "", "link": p["link"]})
    thin.sort(key=lambda t: (-t["dubizzle"], t["make"], t["model"]))
    matched = sum(p["n"] for p in per.values())
    return {"ads": len(dz_ads), "matched": matched, "no_make": no_make, "no_model": no_model,
            "models": len(per), "thin": thin}


def load(cx, days: int = 60):
    """Our catalog (every make/model we know) and our ads per model in the last `days` days, every source."""
    cat = Catalog()
    for mk, mo in cx.execute("select mk.name_en, mo.name_en from models mo join makes mk on mk.id = mo.make_id"):
        cat.add(mk, mo)
    cat.add_arabic(arabic_names())
    ours = Counter()
    for mk, mo, n in cx.execute("""select mk.name_en, mo.name_en, count(*) from listings l
                                   join makes mk on mk.id = l.make_id join models mo on mo.id = l.model_id
                                   where l.last_seen > now() - make_interval(days => %s) group by 1, 2""", (days,)):
        k = (cat.makes.get(make_key(mk)), (cat.models[make_key(mk)].get(key(mo)) or (None, None))[1])
        if all(k):
            ours[k] += n
    return cat, ours


def report(res: dict, links: bool = False) -> list[str]:
    """Car names and counts; with links=True also one Dubizzle ad link per thin model (its title is in the link,
    so only for a run on the owner's machine, never in the public Actions logs)."""
    pct = lambda n: f"{n * 100 // max(res['ads'], 1)}%"          # noqa: E731
    lines = [f"[dzgap] Dubizzle car ads in the sitemap: {res['ads']}; matched to one of our models: {res['matched']} ({pct(res['matched'])})",
             f"[dzgap] make found but model not in our list: {res['no_model']}; no known make in the title: {res['no_make']}",
             f"[dzgap] models on Dubizzle: {res['models']}; thin in our data: {len(res['thin'])}"]
    for t in res["thin"]:
        lines.append(f"[dzgap] thin | {t['make']} | {t['model']} | dubizzle {t['dubizzle']} | ours {t['ours']} | years {t['years']}" + (f" | {t['link']}" if links else ""))
    return lines
