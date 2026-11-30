"""How dealers write their ads, from the ad texts we already collected. Prints only counts of short phrases (digits,
links and names of showrooms dropped), never a whole ad, because the logs of this public repo are public."""
from __future__ import annotations

import collections
import re

AR = re.compile(r"[؀-ۿ]+")
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def report(cx, limit: int = 4000) -> None:
    rows = cx.execute("""select seller_type, description from listings where description is not null and length(description) > 60
                         order by last_seen desc limit %s""", (limit,)).fetchall()
    kinds = collections.Counter(k or "?" for k, _ in rows)
    print(f"[adstyle] ads with text: {len(rows)}; seller types: {dict(kinds.most_common(6))}")
    dealer = [d for k, d in rows if k and re.search(r"deal|show|agen|معرض|تاجر|company|business", k, re.I)] or [d for _, d in rows]
    lines = [len([x for x in d.splitlines() if x.strip()]) for d in dealer]
    lines.sort()
    emo = sum(1 for d in dealer if EMOJI.search(d))
    print(f"[adstyle] dealer ads: {len(dealer)}; lines per ad median {lines[len(lines) // 2] if lines else 0}, "
          f"p25 {lines[len(lines) // 4] if lines else 0}, p75 {lines[3 * len(lines) // 4] if lines else 0}; with emoji {emo}")
    starts, grams, marks = collections.Counter(), collections.Counter(), collections.Counter()
    for d in dealer:
        for ln in d.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            m = re.match(r"^([^\w\s؀-ۿ]{1,3})", ln)
            if m:
                marks[m.group(1)] += 1
            w = AR.findall(ln)
            if len(w) >= 2 and w[0] != "معرض":
                starts[" ".join(w[:2])] += 1
        words = AR.findall(d)
        seen = set()
        for n in (2, 3):
            for i in range(len(words) - n + 1):
                g = " ".join(words[i:i + n])
                if "معرض" in g or g in seen:
                    continue
                seen.add(g)
                grams[g] += 1
    print("[adstyle] line openers:", ", ".join(f"{k} {v}" for k, v in starts.most_common(40)))
    print("[adstyle] line marks:", ", ".join(f"{k} {v}" for k, v in marks.most_common(12)))
    print("[adstyle] phrases (ads using them):", ", ".join(f"{k} {v}" for k, v in grams.most_common(120)))
