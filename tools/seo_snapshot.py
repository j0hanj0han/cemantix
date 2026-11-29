"""Garde-fou SEO d'une refonte : photographie chaque page HTML de docs/ puis compare deux photos.

Ce qui doit rester identique : title, meta description, canonical, robots, og:*, twitter:*,
article:published_time, JSON-LD (comparé après parsing), H1, rel=prev/next.
Ce qui peut grandir mais pas perdre : liens internes, liens externes, blocs de texte du contenu
(p, h2, h3, li, td, th, summary, dt, dd, figcaption — hors pied de page et barre de navigation).

Usage :
    python tools/seo_snapshot.py snapshot docs /chemin/avant.json
    python tools/seo_snapshot.py compare /chemin/avant.json /chemin/apres.json [--allow champ:fichier ...]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

SITE = "https://solution-du-jour.fr"
HOST = "solution-du-jour.fr"
EXACT_FIELDS = ("title", "description", "canonical", "robots", "og", "twitter",
                "published", "jsonld", "h1", "prev", "next")
BLOCK_TAGS = ("p", "h2", "h3", "li", "td", "th", "summary", "dt", "dd", "figcaption")


def page_url(docs: Path, f: Path) -> str:
    rel = f.relative_to(docs).as_posix()
    if rel == "index.html":
        return SITE + "/"
    if rel.endswith("/index.html"):
        return f"{SITE}/{rel[:-len('index.html')]}"
    return f"{SITE}/{rel[:-len('.html')]}"


def norm_url(u: str) -> str:
    parts = urlsplit(u)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def norm_text(t: str) -> str:
    """Espaces repliés, symboles décoratifs (emoji, flèches) retirés."""
    t = "".join(c for c in t if unicodedata.category(c) not in ("So", "Sk", "Cs", "Co")
                and c not in "←→‹›»«️‍")
    return re.sub(r"\s+", " ", t).strip()


def _meta(soup, **attrs) -> str | None:
    tag = soup.find("meta", attrs=attrs)
    return tag.get("content") if tag else None


def snapshot_file(args: tuple[str, str]) -> tuple[str, dict]:
    docs, path = Path(args[0]), Path(args[1])
    url = page_url(docs, path)
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    head = soup.head or soup

    jsonld = []
    for s in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            jsonld.append(json.dumps(json.loads(s.string or ""), sort_keys=True, ensure_ascii=False))
        except json.JSONDecodeError:
            jsonld.append("INVALID:" + (s.string or "")[:80])
    og = {m["property"]: m.get("content") for m in head.find_all("meta", attrs={"property": True})
          if m["property"].startswith("og:")}
    tw = {m["name"]: m.get("content") for m in head.find_all("meta", attrs={"name": True})
          if m["name"].startswith("twitter:")}
    canonical = head.find("link", rel="canonical")
    prev = head.find("link", rel="prev")
    nxt = head.find("link", rel="next")

    internal, external = set(), set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("#", "mailto:", "javascript:")):
            continue
        absu = norm_url(urljoin(url, href))
        (internal if urlsplit(absu).netloc == HOST else external).add(absu)

    body = soup.body or soup
    for chrome in body.select("header.topbar, footer, .skip-link"):
        chrome.decompose()
    blocks = set()
    for tag in body.find_all(BLOCK_TAGS):
        t = norm_text(tag.get_text(" "))
        if t:
            blocks.add(t)

    return path.relative_to(docs).as_posix(), {
        "title": (soup.title.string or "").strip() if soup.title else None,
        "description": _meta(head, name="description"),
        "canonical": canonical.get("href") if canonical else None,
        "robots": _meta(head, name="robots"),
        "og": og,
        "twitter": tw,
        "published": _meta(head, property="article:published_time"),
        "jsonld": sorted(jsonld),
        "h1": [norm_text(h.get_text(" ")) for h in soup.find_all("h1")],
        "prev": prev.get("href") if prev else None,
        "next": nxt.get("href") if nxt else None,
        "links": sorted(internal),
        "ext_links": sorted(external),
        "blocks": sorted(blocks),
        "words": len(norm_text(soup.get_text(" ")).split()),
    }


def snapshot(docs: Path, out: Path) -> None:
    files = sorted(p for p in docs.rglob("*.html") if ".tmp" not in p.name)
    with ProcessPoolExecutor() as ex:
        result = dict(ex.map(snapshot_file, [(str(docs), str(f)) for f in files], chunksize=50))
    out.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(f"{len(result)} pages photographiées → {out}")


def compare(before_p: Path, after_p: Path, allow: list[str], max_examples: int = 8) -> int:
    before = json.loads(before_p.read_text(encoding="utf-8"))
    after = json.loads(after_p.read_text(encoding="utf-8"))
    allowed = {tuple(a.split(":", 1)) for a in allow}
    problems: dict[str, list[str]] = {}

    def add(kind: str, msg: str) -> None:
        problems.setdefault(kind, []).append(msg)

    for f in sorted(set(before) - set(after)):
        add("page disparue", f)
    for f in sorted(set(after) - set(before)):
        print(f"  + page nouvelle : {f}")

    link_gain, n = 0, 0
    for f in sorted(set(before) & set(after)):
        b, a = before[f], after[f]
        for field in EXACT_FIELDS:
            if b[field] != a[field] and (field, f) not in allowed and (field, "*") not in allowed:
                add(f"{field} modifié", f"{f}\n      avant : {str(b[field])[:300]}\n      après : {str(a[field])[:300]}")
        for field in ("links", "ext_links", "blocks"):
            lost = set(b[field]) - set(a[field])
            if lost and (field, f) not in allowed:
                add(f"{field} perdus", f"{f} : {sorted(lost)[:5]}{' …' if len(lost) > 5 else ''} ({len(lost)})")
        link_gain += len(a["links"]) - len(b["links"])
        n += 1

    print(f"\n{n} pages comparées. Liens internes : +{link_gain / max(n, 1):.1f} par page en moyenne.")
    if not problems:
        print("✅ Aucune régression SEO.")
        return 0
    for kind, msgs in problems.items():
        print(f"\n❌ {kind} : {len(msgs)} page(s)")
        for m in msgs[:max_examples]:
            print(f"   - {m}")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("docs", type=Path)
    s.add_argument("out", type=Path)
    c = sub.add_parser("compare")
    c.add_argument("before", type=Path)
    c.add_argument("after", type=Path)
    c.add_argument("--allow", action="append", default=[],
                   help="exception assumée, forme champ:fichier (fichier = * pour toutes les pages)")
    c.add_argument("--examples", type=int, default=8)
    args = ap.parse_args()
    if args.cmd == "snapshot":
        snapshot(args.docs, args.out)
        return 0
    return compare(args.before, args.after, args.allow, args.examples)


if __name__ == "__main__":
    sys.exit(main())
