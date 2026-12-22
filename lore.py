"""Wyszukuje w data/biblia.txt fragmenty pasujące do haseł."""
import os, re

PATH = os.getenv("LORE_FILE", "data/biblia.txt")

def chunks(text, size=1200):
    out, cur = [], ""
    for line in text.splitlines():
        cur += line + "\n"
        if len(cur) >= size: out.append(cur[:2000]); cur = ""
    return out + ([cur] if cur.strip() else [])

def search(terms, top=3):
    if not os.path.exists(PATH): return ""
    with open(PATH, encoding="utf-8", errors="replace") as f: parts = chunks(f.read())
    pats = [re.compile(r"\b" + re.escape(str(t).strip()), re.I) for t in (terms or [])[:5] if len(str(t).strip()) > 2]
    scored = []
    for n, part in enumerate(parts):
        hits = [len(p.findall(part)) for p in pats]
        if any(hits): scored.append((sum(h > 0 for h in hits), min(sum(hits), 10), -n, part))
    return "\n---\n".join(x[3] for x in sorted(scored, reverse=True)[:top])
