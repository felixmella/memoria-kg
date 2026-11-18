"""CLI: collect the Memoria Chilena corpus as text files the extraction reads.

Every minisite is one page, `w3-article-<id>.html`, that holds both texts this project uses:
the presentation (`#UT_texto_presentacion`) and the chronology (`#ut_cronologia_simple`,
pairs of a year and a description). The list of minisites is one page as well, the site's
listing by format. `fetch` downloads the listing and every page into `data/corpus/html/`
(a cache: a page already there is not fetched again), and `parse` turns the cache into

    data/corpus/text/<stem>.txt              the presentation, paragraphs split by a blank line
    data/corpus/text/<stem>_Chronology.txt   "<year>\\n<description>" entries, a blank line apart
    data/corpus/manifest.json                one record per minisite: id, title, URL, sizes
    data/corpus/links.json                   the links the site's editors put in the texts

in the format of `data/input/`, so `run.py --method document-graph` reads a minisite as it
reads the pilot. An opening epigraph and the site's notes about the minisite itself ("La
actualización de este minisitio se publicó...") are not narrative: they are left out of the
text and kept in the manifest. A stem is the title with the characters a Windows filename
cannot hold replaced; `title` in the manifest is the title as published.

The links are a by-product worth keeping. The editors link a mention in one minisite to the
minisite about it (class `mark_ut`), to a short article inside a minisite (`mark_ui`) or to
a digitized object (`mark_od`), so
two mentions that link to the same page name the same thing: a reference for entity
alignment across minisites that no model produced. Each link is stored with its exact span
in the text file.

Examples:
    python corpus.py fetch                 # the whole listing, 2 s between requests
    python corpus.py fetch --ids 3647 3323 # some minisites only
    python corpus.py parse
    python corpus.py stats

robots.txt asks for 2 seconds between requests (Crawl-Delay: 2); `--delay` cannot go lower.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

ROOT = Path(__file__).resolve().parent
CORPUS_DIR = ROOT / "data" / "corpus"
SITE = "https://www.memoriachilena.gob.cl/602/"
# The listing of minisites by format ("Minisitio"), the count the report cites.
LISTING_ID = 158119
LISTING_URL = f"{SITE}w3-propertyvalue-{LISTING_ID}.html"
USER_AGENT = "Mozilla/5.0 (compatible; academic research crawler; knowledge graph thesis)"
MIN_DELAY = 2.0  # robots.txt: Crawl-Delay: 2

# Pages of the site's footer, linked from every page, including the listing.
NOT_MINISITES = {123834, 123836, 123837, 123838, 123897, 124676}

_LINK_CLASSES = {"mark_ut": "ut", "mark_ui": "ui", "mark_od": "od"}
_ARTICLE_HREF = re.compile(r"w3-article-(\d+)\.html")
# Invisible characters the site's texts carry now and then (a soft hyphen inside "Larraín", a
# zero-width space). A model copying a name never writes them, so every copy check against
# the text would fail on that word.
_INVISIBLE = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")
_BLOCK = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "blockquote",
          "table", "tr", "hr", "dl", "dt", "dd", "section", "article"}
_SKIP = {"script", "style"}


def article_url(article_id: int) -> str:
    return f"{SITE}w3-article-{article_id}.html"


class Link(NamedTuple):
    start: int
    end: int
    text: str
    kind: str     # "ut": a minisite, "ui": an article inside one, "od": a digitized object
    target: int   # the article id the link points to


class _TextParser(HTMLParser):
    """HTML fragment -> plain text with paragraphs a blank line apart, and its links.

    Whitespace inside a paragraph collapses to one space; a block element ends a paragraph;
    `<br>` is a line break. Link offsets are exact positions in the returned text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: List[str] = []
        self.size = 0
        self.pending: Optional[str] = None  # break to write before the next text
        self.skip = 0
        self.open_links: List[Tuple[int, str, int]] = []  # (start, kind, target)
        self.links: List[Tuple[int, int, str, int]] = []

    def _last(self) -> str:
        return self.out[-1][-1] if self.out else ""

    def _write(self, s: str) -> None:
        self.out.append(s)
        self.size += len(s)

    def _drop_trailing_space(self) -> None:
        if self._last() == " ":
            self.out[-1] = self.out[-1][:-1]
            self.size -= 1
            if not self.out[-1]:
                self.out.pop()

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        elif tag in _BLOCK:
            self.pending = "\n\n"
        elif tag == "br":
            self.pending = self.pending or "\n"
        elif tag == "a":
            a = dict(attrs)
            kind = next((_LINK_CLASSES[c] for c in (a.get("class") or "").split()
                         if c in _LINK_CLASSES), None)
            m = _ARTICLE_HREF.search(a.get("href") or "")
            # A link without a class we know is pushed too, so its </a> closes it.
            self.open_links.append((self.size, kind, int(m.group(1)) if m and kind else 0))

    def handle_startendtag(self, tag, attrs):
        if tag in ("br", "hr"):
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK:
            self.pending = "\n\n"
        elif tag == "a" and self.open_links:
            start, kind, target = self.open_links.pop()
            if kind and target:
                self.links.append((start, self.size, kind, target))

    def handle_data(self, data):
        if self.skip:
            return
        s = re.sub(r"\s+", " ", _INVISIBLE.sub("", data).replace("\xa0", " "))
        if not s:
            return
        if not s.strip():
            # Whitespace between inline elements is one space, unless a break comes first.
            if self.out and self.pending is None and self._last() not in " \n":
                self._write(" ")
            return
        if self.pending and self.out:
            self._drop_trailing_space()  # no space before a line break
            self._write(self.pending)
            s = s.lstrip()
        elif not self.out or self._last() in " \n":
            s = s.lstrip()
        self.pending = None
        self._write(s)

    def result(self) -> Tuple[str, List[Link]]:
        text = "".join(self.out).rstrip()
        links = []
        for start, end, kind, target in sorted(self.links):
            end = min(end, len(text))
            while start < end and text[start] in " \n":
                start += 1
            while end > start and text[end - 1] in " \n":
                end -= 1
            if start < end:
                links.append(Link(start, end, text[start:end], kind, target))
        return text, links


def html_to_text(fragment: str) -> Tuple[str, List[Link]]:
    parser = _TextParser()
    parser.feed(fragment)
    parser.close()
    return parser.result()


def _box(page: str, opening: str) -> Optional[str]:
    """The inner HTML of the element whose opening tag starts with `opening`."""
    i = page.find(opening)
    if i < 0:
        return None
    tag = re.match(r"<(\w+)", opening).group(1)
    depth, pos = 0, i
    pattern = re.compile(rf"<(/?){tag}\b[^>]*?(/?)>", re.I)
    for m in pattern.finditer(page, i):
        if m.group(2):
            continue
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return page[page.index(">", i) + 1:m.start()]
    return None


# A presentation may open with an epigraph: a quotation and its attribution, centred. It is
# not the minisite's narrative, and the hand-collected pilot texts leave it out.
_EPIGRAPH = re.compile(r'\s*<p[^>]*text-align:\s*(?:center|right)[^>]*>.*?</p>', re.S | re.I)


def split_epigraph(fragment: str) -> Tuple[str, str]:
    """(epigraph HTML, the rest): the leading run of centred paragraphs, if any."""
    end = 0
    while True:
        m = _EPIGRAPH.match(fragment, end)
        if not m:
            break
        end = m.end()
    return fragment[:end], fragment[end:]


# A paragraph about the minisite itself, not its subject: "La actualización de este minisitio
# se publicó durante julio de 2023." (about 40 minisites), or where its chronology's data came
# from. The hand-collected pilot texts leave it out.
_SITE_NOTE = re.compile(r"\W*La (?:actualización|cronología) de este minisitio\b", re.I)
_PARAGRAPH = re.compile(r"<p\b[^>]*>.*?</p>", re.S | re.I)


def split_site_notes(fragment: str) -> Tuple[List[str], str]:
    """(the notes as text, the fragment without them)."""
    notes = []

    def drop(m: re.Match) -> str:
        text = html_to_text(m.group(0))[0]
        if _SITE_NOTE.match(text):
            notes.append(text)
            return ""
        return m.group(0)

    return notes, _PARAGRAPH.sub(drop, fragment)


class Minisite(NamedTuple):
    article_id: int
    title: str
    narrative: str
    narrative_links: List[Link]
    chronology: str
    chronology_links: List[Link]
    chronology_entries: int
    epigraph: str = ""
    site_notes: Tuple[str, ...] = ()


def parse_title(page: str) -> Optional[str]:
    m = re.search(r'<h1 class="titulo[^"]*">(.*?)</h1>', page, re.S)
    if not m:
        m = re.search(r"<title>(.*?)</title>", page, re.S)
    if not m:
        return None
    title = _INVISIBLE.sub("", html.unescape(re.sub(r"<[^>]+>", "", m.group(1))))
    title = re.sub(r"\s+", " ", title).strip()
    return re.sub(r"\s*-\s*Memoria Chilena.*$", "", title)


def parse_chronology(box: str) -> Tuple[str, List[Link], int]:
    """`"<year>\\n<description>"` entries a blank line apart, as in `data/input/`."""
    marks = [m.start() for m in re.finditer(r'<p class="fecha"', box)]
    blocks: List[str] = []
    links: List[Link] = []
    offset = 0
    for i, start in enumerate(marks):
        entry = box[start:marks[i + 1] if i + 1 < len(marks) else len(box)]
        m = re.match(r'<p class="fecha">(.*?)</p>', entry, re.S)
        date, _ = html_to_text(m.group(1)) if m else ("", [])
        body = entry[m.end():] if m else entry
        # The description sits under a heading ("Descripción" or "Descripción:").
        body = re.sub(r"<h2>.*?</h2>", "", body, count=0, flags=re.S)
        description, entry_links = html_to_text(body)
        if not description:
            continue
        head = f"{date}\n" if date else ""
        if blocks:
            offset += 2  # the blank line before this entry
        base = offset + len(head)
        links += [l._replace(start=l.start + base, end=l.end + base) for l in entry_links]
        block = head + description
        blocks.append(block)
        offset += len(block)
    return "\n\n".join(blocks), links, len(blocks)


def parse_minisite(page: str, article_id: int) -> Minisite:
    title = parse_title(page) or str(article_id)
    pres = _box(page, '<div id="UT_texto_presentacion"') or ""
    notes, pres = split_site_notes(pres)
    epigraph, body = split_epigraph(pres)
    narrative, narrative_links = html_to_text(body)
    if not narrative:  # nothing but centred paragraphs: then they are the text
        (narrative, narrative_links), epigraph = html_to_text(pres), ""
    cron = _box(page, '<div id="ut_cronologia_simple"')
    chronology, chronology_links, entries = parse_chronology(cron) if cron else ("", [], 0)
    return Minisite(article_id, title, narrative, narrative_links, chronology,
                    chronology_links, entries, html_to_text(epigraph)[0] if epigraph else "",
                    tuple(notes))


def parse_listing(page: str) -> Dict[int, str]:
    """Article id -> title, in the listing's order, without the footer pages."""
    found: Dict[int, str] = {}
    for m in re.finditer(r'<a[^>]*href="w3-article-(\d+)\.html"[^>]*>(.*?)</a>', page, re.S):
        aid = int(m.group(1))
        label = re.sub(r"\s+", " ", _INVISIBLE.sub("", html.unescape(
            re.sub(r"<[^>]+>", "", m.group(2))))).strip()
        if aid not in NOT_MINISITES and aid not in found and label:
            found[aid] = label
    return found


_FILENAME_SWAPS = {":": " -", "/": "-", "\\": "-", "?": "", "*": "", "\"": "'", "<": "",
                   ">": "", "|": "-"}


# Windows refuses paths over 260 characters (git included). A stem this long still leaves a
# checkout room for a deep folder and the "_Chronology.txt" suffix.
MAX_STEM = 100


def stem_for(title: str, article_id: Optional[int] = None) -> str:
    """A filename stem for a title: the title, with what Windows cannot hold replaced. A
    title longer than MAX_STEM is cut at a word and given its article id, to stay unique."""
    s = "".join(_FILENAME_SWAPS.get(c, c) for c in title)
    s = re.sub(r"[\x00-\x1f]", "", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ") or "untitled"
    if len(s) > MAX_STEM:
        tail = f" [{article_id}]" if article_id is not None else ""
        cut = s[:MAX_STEM - len(tail) + 1].rsplit(" ", 1)[0].rstrip(" .,-")
        s = cut + tail
    return s


# ---------------------------------------------------------------------------------------------
# fetch


def _get(url: str, retries: int = 3) -> str:
    import requests

    for attempt in range(retries):
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
            if r.status_code == 200:
                r.encoding = "utf-8"
                return r.text
            error = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            error = str(e)
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"{url}: {error}")


def cmd_fetch(args: argparse.Namespace) -> None:
    html_dir = args.out / "html"
    html_dir.mkdir(parents=True, exist_ok=True)
    delay = max(args.delay, MIN_DELAY)
    listing_path = html_dir / f"listing-{LISTING_ID}.html"
    if args.refresh_listing or not listing_path.exists():
        listing_path.write_text(_get(LISTING_URL),
                                encoding="utf-8")
        time.sleep(delay)
    listing = parse_listing(listing_path.read_text(encoding="utf-8"))
    ids = [int(i) for i in args.ids] if args.ids else list(listing)
    todo = [i for i in ids if not (html_dir / f"{i}.html").exists()]
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(listing)} minisites listed; {len(ids) - len(todo)} of {len(ids)} already "
          f"cached; fetching {len(todo)} at one request every {delay:g} s "
          f"(about {len(todo) * delay / 60:.0f} min).")
    failed = []
    for n, aid in enumerate(todo, 1):
        try:
            page = _get(article_url(aid))
        except RuntimeError as e:
            failed.append(aid)
            print(f"  [{n}/{len(todo)}] {aid}: FAILED {e}", flush=True)
        else:
            (html_dir / f"{aid}.html").write_text(page, encoding="utf-8")
            if n % 25 == 0 or n == len(todo):
                print(f"  [{n}/{len(todo)}] {aid} {listing.get(aid, '')}", flush=True)
        time.sleep(delay)
    if failed:
        print(f"{len(failed)} failed (run fetch again to retry): {failed}")


# ---------------------------------------------------------------------------------------------
# parse


def cmd_parse(args: argparse.Namespace) -> None:
    html_dir, text_dir = args.out / "html", args.out / "text"
    listing_path = html_dir / f"listing-{LISTING_ID}.html"
    if not listing_path.exists():
        sys.exit(f"No listing in {html_dir}; run `python corpus.py fetch` first.")
    listing = parse_listing(listing_path.read_text(encoding="utf-8"))
    text_dir.mkdir(parents=True, exist_ok=True)
    records, all_links, stems = [], {}, {}
    missing = []
    for aid, listed_title in listing.items():
        path = html_dir / f"{aid}.html"
        if not path.exists():
            missing.append(aid)
            continue
        site = parse_minisite(path.read_text(encoding="utf-8"), aid)
        stem = stem_for(site.title, aid)
        if stem in stems:  # two titles that sanitize alike
            stem = f"{stem} [{aid}]"
        stems[stem] = aid
        files = {}
        if site.narrative:
            (text_dir / f"{stem}.txt").write_text(site.narrative + "\n", encoding="utf-8",
                                                 newline="\n")
            files["narrative"] = f"{stem}.txt"
        if site.chronology:
            (text_dir / f"{stem}_Chronology.txt").write_text(site.chronology + "\n",
                                                            encoding="utf-8", newline="\n")
            files["chronology"] = f"{stem}_Chronology.txt"
        records.append({
            "article_id": aid,
            "title": site.title,
            "listed_title": listed_title if listed_title != site.title else None,
            "stem": stem,
            "url": article_url(aid),
            "files": files,
            "narrative_chars": len(site.narrative),
            "chronology_chars": len(site.chronology),
            "chronology_entries": site.chronology_entries,
            "links": len(site.narrative_links) + len(site.chronology_links),
            "epigraph": site.epigraph or None,
            "site_notes": list(site.site_notes) or None,
            "sha1": hashlib.sha1((site.narrative + "\x00" + site.chronology)
                                 .encode("utf-8")).hexdigest(),
        })
        all_links[str(aid)] = {
            part: [l._asdict() for l in links]
            for part, links in (("narrative", site.narrative_links),
                                ("chronology", site.chronology_links)) if links
        }
    # text/ is this command's output alone: a text no minisite was written to this time (a
    # stem that changed, a minisite gone from the listing) is removed, not left stale.
    written = {name for r in records for name in r["files"].values()}
    stale = [p for p in text_dir.glob("*.txt") if p.name not in written]
    for p in stale:
        p.unlink()
    if stale:
        print(f"{len(stale)} text file(s) no minisite was written to were removed.")
    manifest = {
        "source": "Memoria Chilena, Biblioteca Nacional de Chile",
        "license": "CC BY-SA 3.0",
        "listing": LISTING_URL,
        "parsed_at": dt.datetime.now().isoformat(timespec="seconds"),
        "minisites": records,
    }
    (args.out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    (args.out / "links.json").write_text(
        json.dumps(all_links, ensure_ascii=False, indent=None), encoding="utf-8")
    print(f"{len(records)} minisites parsed into {text_dir}"
          + (f"; {len(missing)} listed but not fetched" if missing else ""))
    empty = [r["title"] for r in records if not r["files"]]
    if empty:
        print(f"{len(empty)} with neither presentation nor chronology: {empty[:10]}")


# ---------------------------------------------------------------------------------------------
# stats


def load_manifest(out: Path = CORPUS_DIR) -> dict:
    return json.loads((out / "manifest.json").read_text(encoding="utf-8"))


def cmd_stats(args: argparse.Namespace) -> None:
    sites = load_manifest(args.out)["minisites"]
    n = len(sites)
    narr = sorted(s["narrative_chars"] for s in sites)
    total = sorted(s["narrative_chars"] + s["chronology_chars"] for s in sites)
    with_chrono = sum(1 for s in sites if s["chronology_chars"])

    def q(xs, p):
        return xs[min(len(xs) - 1, int(p * len(xs)))]

    print(f"Minisites: {n}; with a presentation {sum(1 for x in narr if x)}, "
          f"with a chronology {with_chrono}")
    print(f"Characters: {sum(total):,} in all ({sum(narr):,} presentation, "
          f"{sum(total) - sum(narr):,} chronology)")
    print(f"Per minisite: median {q(total, .5):,}, p90 {q(total, .9):,}, max {total[-1]:,}")
    print(f"Chronology entries: {sum(s['chronology_entries'] for s in sites):,}")
    print(f"Editors' links: {sum(s['links'] for s in sites):,}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=CORPUS_DIR,
                        help="corpus directory (default data/corpus/)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download the listing and the minisite pages")
    f.add_argument("--ids", nargs="*", help="only these article ids")
    f.add_argument("--limit", type=int, default=0, help="at most this many pages")
    f.add_argument("--delay", type=float, default=MIN_DELAY,
                   help=f"seconds between requests (at least {MIN_DELAY:g})")
    f.add_argument("--refresh-listing", action="store_true",
                   help="download the listing again even if it is cached")
    sub.add_parser("parse", help="cached pages -> text files, manifest and links")
    sub.add_parser("stats", help="sizes of the parsed corpus")
    args = parser.parse_args()
    {"fetch": cmd_fetch, "parse": cmd_parse, "stats": cmd_stats}[args.cmd](args)


if __name__ == "__main__":
    main()
