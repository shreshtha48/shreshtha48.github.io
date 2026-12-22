#!/usr/bin/env python3
"""Build shreshtha48.github.io into _site/.

    python build.py              fetch new posts from LessWrong and Hashnode, then build
    python build.py --offline    build from the saved posts in data/posts.json only

Needs only Python 3.12 or newer, nothing to install.

Where things come from:
  site.json              your own words: bio, the now.txt window, feed title, project labels and
                         one-liners, which projects to feature, links
  data/resume/*.json     a copy of your resume data (education, experience, projects, ...)
  data/posts.json        saved list of posts; refreshed on every online build
  data/extra_posts.json  posts published anywhere else (optional, same fields as posts.json)
  reading/*.md           your reading notes, one file per day (see README: "Reading notes");
                         reading/drafts/ is never built or committed
  assets/                stylesheet, script, fonts, photo, resume PDF, feed stylesheet
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import shutil
import sys
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

HERE = Path(__file__).resolve().parent
UA = "shreshtha48.github.io site builder (+https://shreshtha48.github.io)"


# ----------------------------------------------------------------- helpers

def load(rel: str, default=None):
    p = HERE / rel
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def inline(s: str) -> str:
    """Resume text -> HTML: **bold** and [text](url); everything else is escaped."""
    def bold(t: str) -> str:
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    out, pos = [], 0
    for m in re.finditer(r"\[([^\]]+)\]\(((?:https?://|mailto:|/)[^)\s]+|[\w.-]+\.(?:html|xml|pdf))\)", s):
        out.append(bold(esc(s[pos:m.start()])))
        out.append(f'<a href="{esc(m.group(2))}">{bold(esc(m.group(1)))}</a>')
        pos = m.end()
    out.append(bold(esc(s[pos:])))
    return "".join(out)


def plain(s: str) -> str:
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s).replace("**", "")


def parse_date(s: str) -> dt.datetime:
    d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def first_sentences(text: str, limit: int = 320) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[: end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "…"


def one_line(text: str, limit: int = 170) -> str:
    """The first sentence of a post's summary, for the writing list."""
    text = " ".join((text or "").split())
    m = re.match(r"(.+?[.?!])(\s|$)", text)
    s = m.group(1) if m and len(m.group(1)) <= limit else text
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "…"


def clean_title(t: str) -> str:
    return " ".join(t.split()).rstrip(":").strip()


def lower_dates(s: str) -> str:
    return s.lower().replace(" - ", " to ")


def http(url: str, data: bytes | None = None, headers: dict | None = None) -> bytes:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


# ----------------------------------------------------------------- posts

def fetch_lesswrong(user_id: str) -> list[dict]:
    if not re.fullmatch(r"[A-Za-z0-9]+", user_id):
        raise ValueError("bad LessWrong user id")
    query = ('{ posts(input:{terms:{view:"userPosts", userId:"%s", limit:200}}) { results {'
             ' title pageUrl postedAt draft isEvent'
             ' contents { plaintextDescription wordCount } tags { name } } } }' % user_id)
    raw = http("https://www.lesswrong.com/graphql",
               data=json.dumps({"query": query}).encode(),
               headers={"Content-Type": "application/json"})
    posts = []
    for p in json.loads(raw)["data"]["posts"]["results"]:
        if p.get("draft") or p.get("isEvent"):
            continue
        c = p.get("contents") or {}
        posts.append({
            "title": clean_title(p["title"]),
            "url": p["pageUrl"],
            "date": p["postedAt"],
            "source": "LessWrong",
            "summary": first_sentences((c.get("plaintextDescription") or "").split("\n\n")[0]),
            "tags": [t["name"] for t in (p.get("tags") or []) if t.get("name") and t["name"] != "AI"],
            "words": c.get("wordCount"),
        })
    return posts


def fetch_rss(url: str, source: str) -> list[dict]:
    root = ET.fromstring(http(url))
    posts = []
    for it in root.iter("item"):
        def get(tag):
            el = it.find(tag)
            return (el.text or "").strip() if el is not None else ""
        desc = re.sub(r"<[^>]+>", " ", html.unescape(get("description")))
        tags = [c.text.strip() for c in it.findall("category")
                if c.text and len(c.text.strip()) <= 30 and "#" not in c.text]
        posts.append({
            "title": clean_title(get("title")),
            "url": get("link"),
            "date": parsedate_to_datetime(get("pubDate")).astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
            "source": source,
            "summary": first_sentences(desc),
            "tags": tags,
            "words": None,
        })
    return posts


def gather_posts(site: dict, offline: bool) -> list[dict]:
    saved = load("data/posts.json", [])
    src = site["sources"]
    fetchers = {
        "LessWrong": lambda: fetch_lesswrong(src["lesswrong_user_id"]),
        "Hashnode": lambda: fetch_rss(src["hashnode_rss"], "Hashnode"),
    }
    got, fresh = [], False
    for name, fn in fetchers.items():
        posts = None
        if not offline:
            try:
                posts = fn()
                fresh = True
                print(f"  {name}: {len(posts)} posts fetched")
            except Exception as e:  # network down, API changed, ...: keep the saved copy
                print(f"  {name}: could not fetch ({e}); using saved posts", file=sys.stderr)
        if posts is None:
            posts = [p for p in saved if p.get("source") == name]
        got += posts
    if fresh:
        cache = sorted(got, key=lambda p: p["date"], reverse=True)
        (HERE / "data/posts.json").write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    by_url = {p["url"]: p for p in got}
    for p in load("data/extra_posts.json", []):
        by_url[p["url"]] = {"tags": [], "words": None, "summary": "", **p}
    posts = sorted(by_url.values(), key=lambda p: parse_date(p["date"]), reverse=True)
    for p in posts:
        p["title"] = clean_title(p["title"])
        p["_d"] = parse_date(p["date"])
    return posts


# ----------------------------------------------------------------- reading notes

READING = HERE / "reading"
META_LINE = re.compile(r"\s*(authors|source)\s*:\s*(.*)$", re.I)


def strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def parse_notes(text: str, name: str = "") -> dict:
    """One day of reading notes (markdown) -> {date, title, published, summary, items}.

    ---
    date: 2026-12-19
    title: optional headline
    ---
    Your summary of the day.

    ## [Paper title](https://link)
    authors: A, B, C et al.
    source: arXiv

    Your note on it.
    """
    text = strip_comments(text.replace("\r\n", "\n").lstrip("\ufeff"))
    meta: dict[str, str] = {}
    m = re.match(r"\s*---\n(.*?)\n---[ \t]*(?:\n|$)", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            k, sep, v = line.partition(":")
            if sep:
                meta[k.strip().lower()] = v.strip()
        text = text[m.end():]
    raw_date = meta.get("date") or name
    try:
        day = dt.date.fromisoformat(raw_date)
    except ValueError:
        raise ValueError(f"{name or 'notes'}: the date should look like 2026-12-19, not {raw_date!r}") from None
    if name and re.fullmatch(r"\d{4}-\d{2}-\d{2}", name) and name != day.isoformat():
        raise ValueError(f"{name}.md says date: {day.isoformat()}; the file name and the date should match")
    published = None
    if meta.get("published"):
        try:
            published = parse_date(meta["published"])
        except ValueError:
            raise ValueError(f"{name}: bad published time {meta['published']!r}") from None
    chunks = re.split(r"(?m)^##[ \t]+", text)
    items = []
    for ch in chunks[1:]:
        head, _, rest = ch.partition("\n")
        hm = re.fullmatch(r"\[(.+)\]\(\s*(\S+?)\s*\)", head.strip())
        title, url = (hm.group(1), hm.group(2)) if hm else (head.strip(), "")
        if not title:
            continue
        fields: dict[str, str] = {}
        lines = rest.split("\n")
        j = 0
        while j < len(lines) and (fm := META_LINE.match(lines[j])):
            fields[fm.group(1).lower()] = fm.group(2).strip()
            j += 1
        items.append({"title": " ".join(title.split()), "url": url, "authors": fields.get("authors", ""),
                      "source": fields.get("source", ""), "note": "\n".join(lines[j:]).strip()})
    return {"date": day, "title": meta.get("title", "").strip(), "published": published,
            "summary": chunks[0].strip(), "items": items, "slug": day.isoformat()}


def has_writing(n: dict) -> bool:
    """True once you have written something of your own: a summary or a note."""
    return bool(n["summary"] or any(it["note"] for it in n["items"]))


def load_reading() -> list[dict]:
    notes = []
    for path in sorted(READING.glob("*.md")) if READING.is_dir() else []:
        try:
            n = parse_notes(path.read_text(encoding="utf-8"), path.stem)
        except ValueError as e:  # one broken file shouldn't take the whole site down
            print(f"  skipped {path.name}: {e}", file=sys.stderr)
            continue
        if n["items"] or n["summary"]:
            notes.append(n)
    return sorted(notes, key=lambda n: n["date"], reverse=True)


AUTOLINK = re.compile(r"(?<!\]\()(?<![\w/\[])(https?://[^\s<>()\[\]]*[^\s<>()\[\].,;:!?'\"])")


def md_inline(s: str) -> str:
    """Your notes' inline markdown: `code`, [links](url), bare https:// links, **bold**, *italic*."""
    out = []
    for part in re.split(r"(`[^`\n]+`)", s):
        if len(part) > 1 and part[0] == "`" and part[-1] == "`":
            out.append(f"<code>{esc(part[1:-1])}</code>")
            continue
        h = inline(AUTOLINK.sub(r"[\1](\1)", part))
        out.append(re.sub(r"(?<![*\w])\*(?![\s*])(.+?)(?<![\s*])\*(?![*\w])", r"<em>\1</em>", h))
    return "".join(out)


def md_blocks(text: str) -> str:
    """Your notes' block markdown: paragraphs, - or 1. lists, > quotes, ### small headings."""
    html_out = []
    for block in re.split(r"\n[ \t]*\n", text.strip()):
        lines = [l.rstrip() for l in block.split("\n") if l.strip()]
        if not lines:
            continue
        first = lines[0].lstrip()
        bullet = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
        if bullet.match(lines[0]):
            tag = "ol" if re.match(r"\s*\d", lines[0]) else "ul"
            lis: list[str] = []
            for l in lines:
                if bullet.match(l):
                    lis.append(bullet.sub("", l, count=1))
                elif lis:
                    lis[-1] += " " + l.strip()
            html_out.append(f"<{tag}>" + "".join(f"<li>{md_inline(x)}</li>" for x in lis) + f"</{tag}>")
        elif first.startswith(">"):
            quote = " ".join(re.sub(r"^\s*>\s?", "", l) for l in lines)
            html_out.append(f"<blockquote><p>{md_inline(quote)}</p></blockquote>")
        elif re.match(r"#{3,6}\s", first):
            html_out.append(f"<h4>{md_inline(first.lstrip('#').strip())}</h4>"
                            + (f"<p>{md_inline(' '.join(l.strip() for l in lines[1:]))}</p>" if lines[1:] else ""))
        else:
            html_out.append(f"<p>{md_inline(' '.join(l.strip() for l in lines))}</p>")
    return "".join(html_out)


def is_paper(it: dict) -> bool:
    return it["source"].lower() == "arxiv" or "arxiv.org/" in it["url"]


def count_label(items: list[dict]) -> str:
    papers = sum(is_paper(it) for it in items)
    posts = len(items) - papers
    parts = [f"{n} {w}{'' if n == 1 else 's'}" for n, w in ((papers, "paper"), (posts, "post")) if n]
    return " and ".join(parts) or "notes"


# ----------------------------------------------------------------- page chrome

SUN = ('<svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">'
       '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.2M12 19.3v2.2M4.6 4.6l1.6 1.6M17.8 17.8l1.6 1.6'
       'M2.5 12h2.2M19.3 12h2.2M4.6 19.4l1.6-1.6M17.8 6.2l1.6-1.6"/></svg>')
MOON = ('<svg class="moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">'
        '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/></svg>')
WARN = ('<svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true"><path d="M20 3 L38 35 H2 Z" fill="#f6d7a8" '
        'stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><rect x="18" y="13" width="4" height="12" rx="1" '
        'fill="currentColor"/><rect x="18" y="28" width="4" height="4" rx="1" fill="currentColor"/></svg>')
NAV = [("index.html", "Home"), ("research.html", "Research"), ("writing.html", "Writing"), ("reading.html", "Reading"),
       ("cv.html", "CV")]


def win(title: str, inner: str, cls: str = "", attrs: str = "", tag: str = "section") -> str:
    return (f'<{tag} class="win {cls}"{attrs}><div class="tb"><span class="box"></span>'
            f'<h2>{esc(title)}</h2></div>{inner}</{tag}>')


class Site:
    def __init__(self, cfg: dict, resume: dict, posts: list[dict], preview: bool, reading: list[dict] | None = None):
        self.cfg, self.r, self.posts, self.preview = cfg, resume, posts, preview
        self.reading = reading or []
        self.nav = [(p, t) for p, t in NAV if p != "reading.html" or self.reading]
        self.url = cfg["url"].rstrip("/")
        self.base = "" if preview else "/"
        self.projects = {p["id"]: p for p in resume["projects"]}
        files = (HERE / "assets/style.css").read_bytes() + (HERE / "assets/site.js").read_bytes()
        self.v = hashlib.sha1(files).hexdigest()[:8]
        self.today = dt.date.today()

    def href(self, path: str) -> str:
        if path == "index.html":
            return self.base + "index.html" if self.preview else "/"
        return self.base + path

    def at_depth(self, depth: int) -> None:
        """Pages in a subfolder (reading/...) need ../ for relative links in the preview build."""
        self.base = "../" * depth if self.preview else "/"

    def link(self, label: str) -> dict:
        return next(l for l in self.cfg["links"] if l["label"] == label)

    # ------------------------------------------------------------- chrome

    def page(self, path: str, title: str, body: str, desc: str | None = None, search: str = "") -> str:
        c = self.cfg
        desc = desc or c["description"]
        full_title = c["name"] if path == "index.html" else f"{title} | {c['name']}"
        canonical = self.url + "/" + ("" if path == "index.html" else path)
        section = "reading.html" if path.startswith("reading/") else path
        nav = "".join(f'<a href="{self.href(p)}"{" aria-current=page" if p == section else ""}>{esc(t)}</a>'
                      for p, t in self.nav)
        reading_feed = (f'\n<link rel="alternate" type="application/rss+xml" title="{esc(self.reading_feed_title())}" '
                        f'href="{self.url}/reading.xml">') if self.reading else ""
        claude_meta = f'\n<meta name="claude:search" content="{esc(search)}">' if self.preview and search else ""
        b = self.base
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{esc(full_title)}</title>{claude_meta}
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(canonical)}">
<link rel="alternate" type="application/rss+xml" title="{esc(c.get('feed', {}).get('title') or c['name'])}" href="{self.url}/feed.xml">{reading_feed}
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:image" content="{self.url}/assets/photo.jpg">
<link rel="icon" href="{b}assets/favicon.svg" type="image/svg+xml">
<link rel="preload" href="{b}assets/fonts/comic-neue-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="{b}assets/fonts/fredoka-latin-600-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{b}assets/style.css?v={self.v}">
<script>try{{var t=localStorage.getItem("theme");if(t==="light"||t==="dark")document.documentElement.dataset.color=t}}catch(e){{}}</script>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="top"><div class="in">
<a class="brand" href="{self.href('index.html')}">✿ shreshtha modi</a>
<nav class="nav" aria-label="Main">{nav}<a href="{self.href('rss.html')}"{" aria-current=page" if path == "rss.html" else ""}>RSS</a>
<button class="btn toggle" id="theme-toggle" type="button" aria-pressed="false" title="Switch theme">{SUN}{MOON}<span class="label">Dark mode</span></button>
</nav>
</div></header>
<main id="main" class="page">
{body}
{self.footer()}
</main>
<script src="{b}assets/site.js?v={self.v}" defer></script>
</body>
</html>
"""

    def footer(self) -> str:
        b = self.base
        badges = [("rss feed", self.href("rss.html")), ("lesswrong", self.link("LessWrong")["url"]),
                  ("hashnode", self.link("Hashnode")["url"]), ("github", self.link("GitHub")["url"]),
                  ("email me", self.link("Email")["url"])]
        links = "".join(f'<a class="b88" href="{esc(u)}">{esc(t)}</a>' for t, u in badges)
        return (f'<footer class="foot"><div class="btns">{links}</div>'
                f'<span class="lbl">last updated {self.today.day} {self.today:%b %Y}</span></footer>')

    def page_title(self, title: str, intro: str, extra: str = "") -> str:
        return (f'<div class="row" style="align-items:flex-end;justify-content:space-between">'
                f'<div class="page-title"><h1><span class="hl">{esc(title)}</span></h1><p>{esc(intro)}</p></div>{extra}</div>')

    # ------------------------------------------------------------- pieces

    def proj_links(self, pid: str) -> str:
        pr = self.projects[pid]
        links = self.cfg.get("extra_project_links", {}).get(pid, []) + list(pr.get("links", []))
        def label(l):
            t = l["text"]
            return "Code" if "github.com" in t else ("Blog post" if t == "Blog" else t)
        return "".join(f'<a href="{esc(l["url"])}">{esc(label(l))}</a>' for l in links)

    def title_of(self, pid: str) -> str:
        return self.cfg.get("titles", {}).get(pid) or self.projects[pid]["title"]

    def post_label(self, p: dict, year: bool = True) -> str:
        d = p["_d"]
        return f"{d.day} {d:%b}".lower() + (f" {d.year}, {p['source'].lower()}" if year else "")

    # ------------------------------------------------------------- pages

    def index(self) -> str:
        c, b = self.cfg, self.base
        btns = (f'<a class="btn r" href="{b}assets/Shreshtha_Modi.pdf">CV.pdf</a>'
                + "".join(f'<a class="btn" href="{esc(self.link(l)["url"])}">{l}</a>'
                          for l in ("GitHub", "LessWrong", "Hashnode", "Email")))
        bio = "".join(f"<p>{inline(x.replace('](/', '](' + b))}</p>" for x in c["about"]["paragraphs"])
        about = win("about_me.txt", f"""<div class="me">
<div class="polaroid"><img src="{b}assets/photo.jpg" alt="Shreshtha Modi" width="172" height="172"></div>
<div class="txt"><h1><span class="hl">{esc(c['name'])}</span></h1>
{bio}
<div class="btns">{btns}</div></div></div>""", "grow")
        now = c.get("now")
        alert = win("now.txt", f'<div class="now"><div class="lbl">{esc(now.get("label", "currently"))}</div>'
                    f'<p>{inline(now["text"])}</p></div>', "", "", "aside") if now else ""
        feats = "".join(f"""<article class="feat"><div class="lbl">{esc(c['labels'].get(i, ''))}</div>
<h3>{esc(self.title_of(i))}</h3><p>{inline(c['short'][i])}</p><div class="links">{self.proj_links(i)}</div></article>"""
                        for i in c["featured"] if i in self.projects)
        feat = win("research/featured", f'<div class="body">{feats}<a class="btn" href="{self.href("research.html")}">All research and projects</a></div>', "grow")
        latest = "".join(f'<div><div class="lbl">{esc(self.post_label(p))}</div><a href="{esc(p["url"])}">{esc(p["title"])}</a></div>'
                         for p in self.posts[:3])
        lat = win("writing/latest", f'<div class="latest">{latest}<a class="btn" href="{self.href("writing.html")}">All {len(self.posts)} posts</a></div>',
                  "", "", "aside")
        body = f'<div class="row">{about}<div class="side">{alert}</div></div>\n<div class="row">{feat}<div class="side">{lat}</div></div>'
        return self.page("index.html", "Home", body, search=(
            "A personal academic homepage styled like an old desktop: paper windows with pink pinstriped title bars on a dotted desk, "
            "a polaroid photo, an alert pop-up, featured research and the latest posts. Comic fonts, with a light and dark mode."))

    def research(self) -> str:
        c = self.cfg
        items = "".join(f"""<article class="it"><div class="lbl">{esc(c['labels'].get(i, ''))}</div>
<h3>{esc(self.title_of(i))}</h3><ul>{"".join(f"<li>{inline(x)}</li>" for x in self.projects[i]["bullets"])}</ul>
<div class="links">{self.proj_links(i)}</div></article>""" for i in c["research"] if i in self.projects)
        others = "".join(f"""<article><div class="lbl">{esc(c['labels'].get(i, ''))}</div><h3>{esc(self.title_of(i))}</h3>
<p>{inline(c['short'].get(i) or plain(self.projects[i]['bullets'][0]))}</p><div class="links">{self.proj_links(i)}</div></article>"""
                         for i in c["other_projects"] if i in self.projects)
        def name(e):
            return f'<a href="{esc(e["url"])}">{esc(e["title"])}</a>' if e.get("url") else esc(e["title"])
        earlier = "".join(f'<div><b>{name(e)}</b><br>{esc(e["text"])}</div>' for e in c.get("earlier_projects", []))
        body = (self.page_title("Research", c["research_intro"])
                + win("research/", f'<div class="body">{items}</div>')
                + win("other_projects/", f'<div class="grid2">{others}</div>')
                + (win("earlier/", f'<div class="grid3">{earlier}</div>') if earlier else ""))
        return self.page("research.html", "Research", body, desc="Research and projects by Shreshtha Modi.",
                         search="A research page listing AI safety projects with results and links, then other and earlier projects, in paper windows.")

    def writing(self) -> str:
        c = self.cfg
        feed = f"{self.url}/feed.xml"
        sub = win("subscribe.exe", f"""<div class="subscribe"><p>{esc(c.get("feed", {}).get("description", ""))} Paste this address into any feed reader:</p>
<div class="feedurl"><code>{esc(feed.replace('https://', ''))}</code><button class="btn" type="button" data-copy="{esc(feed)}">Copy</button></div></div>""",
                  "", ' style="flex:0 1 430px"', "aside")
        years: dict[int, list] = {}
        for p in self.posts:
            years.setdefault(p["_d"].year, []).append(p)
        blocks = ""
        for y, ps in years.items():
            rows = "".join(f"""<div class="post"><span class="lbl">{esc(self.post_label(p, year=False))}</span><span>
<a class="t" href="{esc(p['url'])}">{esc(p['title'])}</a><span class="src">{esc(p['source'])}</span>
{f'<p>{esc(one_line(p["summary"]))}</p>' if p.get('summary') else ''}</span></div>""" for p in ps)
            blocks += f'<div class="yr"><h2>{y}</h2><div class="posts">{rows}</div></div>'
        body = (self.page_title("Writing", c["writing_intro"], sub)
                + win(f"writing/ ({len(self.posts)} posts)", f'<div class="body">{blocks}</div>'))
        return self.page("writing.html", "Writing", body, desc="Posts by Shreshtha Modi on LessWrong and Hashnode, with an RSS feed.",
                         search="A list of blog posts grouped by year with their source, and an RSS feed address to copy.")

    def cv(self) -> str:
        c, r, b = self.cfg, self.r, self.base
        jobs = ""
        for e in r["experience"]:
            if e.get("hidden"):
                continue
            org, _, rest = e["org"].partition(",")
            note = ", ".join(x for x in (rest.strip(), e.get("location", "")) if x)
            jobs += (f'<div class="job"><div class="head"><h3>{esc(e["title"])}, {esc(org)}</h3>'
                     f'<span class="lbl">{esc(lower_dates(e["date"]))}</span></div>'
                     + (f'<div style="color:var(--muted);font-size:15.5px">{esc(note)}</div>' if note else "")
                     + f'<ul>{"".join(f"<li>{inline(x)}</li>" for x in e["bullets"])}</ul></div>')
        edu = ""
        for e in r["education"]:
            school, _, degree = e["title"].partition(" - ")
            cpi = re.search(r"CPI:\s*([\d.]+)", e.get("details", ""))
            edu += (f'<p><b>{esc(degree)}</b><br>{esc(school)}<br><span class="lbl">{esc(lower_dates(e["date"]))}'
                    f'{", cpi " + cpi.group(1) if cpi else ""}</span></p>')
        certs = "".join(f"<p>{inline(x['text'])}</p>" for x in r["certifications"])
        ach = "".join(f"<p>{inline(x['text'])}</p>" for x in r["achievements"])
        skills = "".join(f"<p><b>{esc(s['label'])}:</b> {esc(s['text'])}</p>" for s in r["skills"])
        side = "".join(win(t, f'<div class="card-body">{x}</div>', "", "", "aside") for t, x in
                       (("education/", edu), ("certificates/", certs), ("achievements/", ach), ("skills/", skills)) if x)
        body = (self.page_title("CV", c["cv_intro"], f'<a class="btn r" href="{b}assets/Shreshtha_Modi.pdf">Download the PDF</a>')
                + f'<div class="row">{win("experience.log", f"<div class=body>{jobs}</div>", "grow")}<div class="side">{side}</div></div>')
        return self.page("cv.html", "CV", body, desc="CV of Shreshtha Modi.",
                         search="A CV page with work experience in a window, and education, certificates, achievements and skills beside it.")

    # ------------------------------------------------------------- reading notes

    def reading_feed_title(self) -> str:
        return self.cfg.get("reading_feed", {}).get("title") or f"{self.cfg['name']}: reading notes"

    def day_title(self, n: dict, long: bool = True) -> str:
        if n["title"]:
            return n["title"]
        d = n["date"]
        return f"Reading notes, {d.day} {d:%B %Y}" if long else f"Notes on {count_label(n['items'])}"

    def day_html(self, n: dict, heading: str = "h3") -> str:
        """A day's summary and papers with your notes; used on the day's page and in the feed."""
        parts = [f'<div class="daysum">{md_blocks(n["summary"])}</div>'] if n["summary"] else []
        for i, it in enumerate(n["items"], 1):
            title = (f'<a href="{esc(it["url"])}">{esc(it["title"])}</a>' if it["url"] else esc(it["title"]))
            src = f'<div class="lbl">{esc(it["source"].lower())}</div>' if it["source"] else ""
            by = f'<p class="by">{esc(it["authors"])}</p>' if it["authors"] else ""
            note = f'<div class="note">{md_blocks(it["note"])}</div>' if it["note"] else ""
            parts.append(f'<article class="rd" id="p{i}">{src}<{heading}>{title}</{heading}>{by}{note}</article>')
        return "".join(parts)

    def reading_index(self) -> str:
        c = self.cfg
        self.at_depth(0)
        feed = f"{self.url}/reading.xml"
        rf = c.get("reading_feed", {})
        sub = win("subscribe.exe", f"""<div class="subscribe"><p>{esc(rf.get("description", ""))} Paste this address into any feed reader:</p>
<div class="feedurl"><code>{esc(feed.replace('https://', ''))}</code><button class="btn" type="button" data-copy="{esc(feed)}">Copy</button></div></div>""",
                  "", ' style="flex:0 1 430px"', "aside")
        months: dict[tuple[int, int], list[dict]] = {}
        for n in self.reading:
            months.setdefault((n["date"].year, n["date"].month), []).append(n)
        blocks = ""
        for (y, mo), days in months.items():
            rows = ""
            for n in days:
                d = n["date"]
                first = re.split(r"\n[ \t]*\n", n["summary"])[0] if n["summary"] else ""
                page = f"{self.base}reading/{n['slug']}.html"
                lis = "".join(
                    (f'<li><a href="{esc(it["url"])}">{esc(it["title"])}</a>' if it["url"] else f'<li>{esc(it["title"])}')
                    + (f' <span class="src">{esc(it["source"])}</span>' if it["source"] else "")
                    + (f' <a class="mynote" href="{page}#p{i}">my note</a>' if it["note"] else "") + "</li>"
                    for i, it in enumerate(n["items"], 1))
                rows += (f'<div class="post day" id="d{n["slug"]}"><span class="lbl">{d.day} {d:%b}</span><span>'
                         f'<a class="t" href="{page}">{esc(self.day_title(n, long=False))}</a>'
                         + (f'<p>{md_inline(first_sentences(first.replace(chr(10), " "), 300))}</p>' if first else "")
                         + (f'<ul class="papers">{lis}</ul>' if lis else "") + "</span></div>")
            month = dt.date(y, mo, 1)
            blocks += (f'<div class="yr"><div class="mon"><h2>{month:%b}</h2><span class="lbl">{y}</span></div>'
                       f'<div class="posts">{rows}</div></div>')
        total = sum(len(n["items"]) for n in self.reading)
        days = f"{len(self.reading)} day{'' if len(self.reading) == 1 else 's'}"
        body = (self.page_title("Reading", c.get("reading_intro", ""), sub)
                + win(f"reading/ ({days}, {total} read)", f'<div class="body">{blocks}</div>'))
        return self.page("reading.html", "Reading", body, desc=rf.get("description") or "Reading notes by " + c["name"] + ".",
                         search="A reading log: days grouped by month, each with a short summary and the papers read that day.")

    def reading_day(self, i: int) -> str:
        n = self.reading[i]
        self.at_depth(1)
        newer = self.reading[i - 1] if i > 0 else None
        older = self.reading[i + 1] if i + 1 < len(self.reading) else None
        d = n["date"]

        def go(m: dict | None, arrow_first: bool) -> str:
            if not m:
                return "<span></span>"
            when = f"{m['date'].day} {m['date']:%b}"
            label = f"← {when}" if arrow_first else f"{when} →"
            return f'<a class="btn" href="{self.base}reading/{m["slug"]}.html">{label}</a>'
        pager = (f'<div class="pager">{go(older, True)}'
                 f'<a class="btn" href="{self.href("reading.html")}">All reading notes</a>{go(newer, False)}</div>')
        body = (self.page_title(self.day_title(n), f"{d:%A} {d.day} {d:%B %Y} · {count_label(n['items'])}")
                + win(f"notes/{n['slug']}.md", f'<div class="body">{self.day_html(n)}</div>')
                + pager)
        desc = first_sentences(re.sub(r"\s+", " ", n["summary"]), 200) if n["summary"] else (
            f"{self.cfg['name']}'s notes on {count_label(n['items'])} read on {d.day} {d:%B %Y}.")
        html_page = self.page(f"reading/{n['slug']}.html", self.day_title(n), body, desc=plain(desc),
                              search="One day of reading notes: a summary of the day, then each paper with its authors and a note.")
        self.at_depth(0)
        return html_page

    def reading_feed(self) -> str:
        c = self.cfg
        rf = c.get("reading_feed", {})
        items = []
        for n in self.reading[:60]:
            link = f"{self.url}/reading/{n['slug']}.html"
            when = n["published"] or dt.datetime.combine(n["date"], dt.time(12), dt.timezone.utc)
            items.append(f"""  <item>
    <title>{xml_escape(self.day_title(n))}</title>
    <link>{xml_escape(link)}</link>
    <guid isPermaLink="true">{xml_escape(link)}</guid>
    <pubDate>{format_datetime(when)}</pubDate>
    <dc:creator>{xml_escape(c['name'])}</dc:creator>
    <description>{xml_escape(self.day_html(n, heading="h4"))}</description>
  </item>""")
        newest = max((n["published"] or dt.datetime.combine(n["date"], dt.time(12), dt.timezone.utc)
                      for n in self.reading), default=dt.datetime.now(dt.timezone.utc))
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel>
  <title>{xml_escape(self.reading_feed_title())}</title>
  <link>{self.url}/reading.html</link>
  <description>{xml_escape(rf.get('description') or 'Reading notes by ' + c['name'])}</description>
  <language>en</language>
  <lastBuildDate>{format_datetime(newest)}</lastBuildDate>
  <atom:link href="{self.url}/reading.xml" rel="self" type="application/rss+xml"/>
  <image><url>{self.url}/assets/photo.jpg</url><title>{xml_escape(c['name'])}</title><link>{self.url}/</link></image>
{chr(10).join(items)}
</channel>
</rss>
"""

    def not_found(self) -> str:
        body = win("error.exe", f"""<div class="alert">{WARN}<div><p><b>This page isn't on the desk.</b>
It may have moved when the site did.</p><div class="btns"><a class="btn r" href="/">Go home</a>
<a class="btn" href="/writing.html">See all writing</a></div></div></div>""")
        return self.page("404.html", "Page not found", f'<div class="row"><div style="flex:0 1 520px">{body}</div></div>')

    def feed(self) -> str:
        c = self.cfg
        src_url = {"LessWrong": f"https://www.lesswrong.com/feed.xml?userId={c['sources']['lesswrong_user_id']}",
                   "Hashnode": c["sources"]["hashnode_rss"]}
        items = []
        for p in self.posts[:50]:
            cats = "".join(f"<category>{xml_escape(t)}</category>" for t in p.get("tags", []))
            src = (f'<source url="{xml_escape(src_url[p["source"]])}">{xml_escape(p["source"])}</source>'
                   if p["source"] in src_url else "")
            items.append(f"""  <item>
    <title>{xml_escape(p['title'])}</title>
    <link>{xml_escape(p['url'])}</link>
    <guid isPermaLink="true">{xml_escape(p['url'])}</guid>
    <pubDate>{format_datetime(p['_d'])}</pubDate>
    <dc:creator>{xml_escape(c['name'])}</dc:creator>
    <description>{xml_escape(p.get('summary') or '')}</description>
    {cats}{src}
  </item>""")
        newest = self.posts[0]["_d"] if self.posts else dt.datetime.now(dt.timezone.utc)
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel>
  <title>{xml_escape(c.get('feed', {}).get('title') or c['name'])}</title>
  <link>{self.url}/</link>
  <description>{xml_escape(c.get('feed', {}).get('description') or 'Writing by ' + c['name'])}</description>
  <language>en</language>
  <lastBuildDate>{format_datetime(newest)}</lastBuildDate>
  <atom:link href="{self.url}/feed.xml" rel="self" type="application/rss+xml"/>
  <image><url>{self.url}/assets/photo.jpg</url><title>{xml_escape(c['name'])}</title><link>{self.url}/</link></image>
{chr(10).join(items)}
</channel>
</rss>
"""

    def rss(self) -> str:
        c = self.cfg
        self.at_depth(0)
        feeds = [("feed.xml", c.get("feed", {}).get("title") or c["name"], c.get("feed", {}).get("description", ""),
                  [(p["_d"], p["title"], p["url"]) for p in self.posts[:3]])]
        if self.reading:
            rf = c.get("reading_feed", {})
            feeds.append(("reading.xml", self.reading_feed_title(), rf.get("description", ""),
                          [(n["date"], self.day_title(n, long=False), f"{self.base}reading/{n['slug']}.html") for n in self.reading[:3]]))
        wins = ""
        for name, title, desc, latest in feeds:
            url = f"{self.url}/{name}"
            items = "".join(f'<li><span class="lbl">{d.day} {d:%b %Y}</span> <a href="{esc(u)}">{esc(t)}</a></li>' for d, t, u in latest)
            wins += win(name, f"""<div class="body"><h3 style="margin:18px 0 4px">{esc(title)}</h3><p>{esc(desc)}</p>
<div class="feedurl"><code>{esc(url.replace('https://', ''))}</code><button class="btn" type="button" data-copy="{esc(url)}">Copy</button></div>
{f'<p class="lbl" style="margin:20px 0 6px">latest</p><ul class="latest-list">{items}</ul>' if items else ''}</div>""")
        intro = ("Follow along in a feed reader. Copy an address below into any feed reader "
                 "(Feedly, Inoreader, NetNewsWire or Thunderbird all work) and new posts show up there by themselves.")
        body = self.page_title("RSS", c.get("rss_intro") or intro) + wins
        return self.page("rss.html", "RSS", body, desc=f"RSS feeds for {c['name']}'s writing.",
                         search="A page listing the site's RSS feeds with addresses to copy into a feed reader and the latest items in each.")

    def sitemap(self) -> str:
        paths = [p for p, _ in self.nav] + ["rss.html"] + [f"reading/{n['slug']}.html" for n in self.reading]
        urls = "".join(f"<url><loc>{self.url}/{'' if p == 'index.html' else p}</loc></url>" for p in paths)
        return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'


# ----------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="don't fetch posts; use data/posts.json")
    ap.add_argument("--out", default="_site", help="output folder (default: _site)")
    ap.add_argument("--preview", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()

    cfg = load("site.json")
    resume = {k: load(f"data/resume/{k}.json", []) for k in
              ("basics", "education", "experience", "projects", "certifications", "achievements", "skills")}
    print("Posts:")
    posts = gather_posts(cfg, a.offline)
    reading = load_reading()
    print(f"Reading notes: {len(reading)} days")
    site = Site(cfg, resume, posts, a.preview, reading)

    out = (HERE / a.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(HERE / "assets", out / "assets")
    pages = {
        "index.html": site.index(), "research.html": site.research(), "writing.html": site.writing(),
        "cv.html": site.cv(), "404.html": site.not_found(), "feed.xml": site.feed(),
        "sitemap.xml": site.sitemap(), ".nojekyll": "",
    }
    pages["rss.html"] = site.rss()
    if reading:
        pages["reading.html"] = site.reading_index()
        pages["reading.xml"] = site.reading_feed()
        for i, n in enumerate(reading):
            pages[f"reading/{n['slug']}.html"] = site.reading_day(i)
    for name, text in pages.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(text, encoding="utf-8")
    print(f"Built {len(pages)} files, {len(posts)} posts and {len(reading)} days of reading notes into {out}")


if __name__ == "__main__":
    main()
