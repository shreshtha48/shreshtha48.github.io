#!/usr/bin/env python3
"""Publish your reading notes to the site. Double-click publish.bat, or:

    python publish.py               publish every draft you have written in
    python publish.py 2026-12-19    publish only that day
    python publish.py --no-push     save and commit, but don't upload yet

For each draft in reading/drafts/ with something you wrote (a summary or a note), this:
  1. removes the hint comments (the digest's TL;DRs too) and saves it as reading/<date>.md,
  2. checks that the site still builds,
  3. commits only the reading/ folder and pushes it, so it's on the site a minute or two later.

Drafts you haven't written in yet are left where they are. To change a day that's already
published, edit reading/<date>.md and run this again: it uploads the change.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import subprocess
import sys
from pathlib import Path

import build

HERE = Path(__file__).resolve().parent
READING = HERE / "reading"
DRAFTS = READING / "drafts"


def clean(text: str, now: dt.datetime) -> str:
    """The draft without hint comments and extra blank lines, with the time it was published."""
    text = build.strip_comments(text.replace("\r\n", "\n").lstrip("\ufeff"))
    lines = [l.rstrip() for l in text.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"
    stamp = now.isoformat(timespec="minutes")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return f"---\npublished: {stamp}\n---\n\n{text}"
    head = [l for l in m.group(1).split("\n") if not re.match(r"\s*published\s*:", l, re.I)]
    head = [l for l in head if not re.fullmatch(r"\s*title\s*:\s*", l)]  # an empty title line
    return "---\n" + "\n".join(head + [f"published: {stamp}"]) + "\n---\n\n" + text[m.end():].lstrip("\n")


def git(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True, check=check)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("days", nargs="*", help="only these days (YYYY-MM-DD); default every draft")
    ap.add_argument("--no-push", action="store_true", help="commit, but don't push to GitHub yet")
    a = ap.parse_args()

    drafts = sorted(DRAFTS.glob("*.md")) if DRAFTS.is_dir() else []
    if a.days:
        drafts = [p for p in drafts if p.stem in a.days]
        for d in set(a.days) - {p.stem for p in drafts}:
            print(f"No draft for {d} in {DRAFTS}")
    now = dt.datetime.now().astimezone()
    published: list[str] = []
    for path in drafts:
        day = path.stem
        try:
            text = clean(path.read_text(encoding="utf-8"), now)
            n = build.parse_notes(text, day)
        except ValueError as e:
            print(f"Not published, please fix this first: {e}")
            continue
        if not build.has_writing(n):
            print(f"{day}: nothing written yet, left as a draft")
            continue
        target = READING / f"{day}.md"
        if target.exists():
            print(f"{day}: already published. Edit {target.relative_to(HERE)} instead; the draft was left alone.")
            continue
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        path.unlink()
        notes = sum(1 for it in n["items"] if it["note"])
        print(f"{day}: saved as reading/{day}.md ({len(n['items'])} items, {notes} with your notes"
              f"{', and a summary' if n['summary'] else ''})")
        published.append(day)

    # The site must still build before anything goes up.
    r = subprocess.run([sys.executable, "build.py", "--offline"], cwd=HERE, capture_output=True, text=True)
    if r.returncode != 0:
        print("\nThe site didn't build, so nothing was uploaded:\n" + (r.stderr or r.stdout)[-2000:])
        return 1
    for line in (r.stderr or "").splitlines():
        if "skipped" in line:
            print("Warning, a published day is " + line.strip())

    if not shutil.which("git") or git("rev-parse", "--is-inside-work-tree").returncode != 0:
        if published:
            print("\nSaved. This folder isn't connected to GitHub yet, so nothing was uploaded; "
                  "your notes go up with the rest of the site when you put it live.")
        else:
            print("\nNothing new to publish.")
        return 0

    git("add", "--", "reading")
    if git("diff", "--cached", "--quiet", "--", "reading").returncode != 0:
        msg = ("Reading notes: " + ", ".join(published)) if published else "Update reading notes"
        c = git("commit", "-m", msg, "--", "reading")
        if c.returncode != 0:
            print("\nCouldn't commit:\n" + (c.stderr or c.stdout))
            return 1
        print(f"\nCommitted: {msg}")
    if a.no_push:
        print("Not uploaded yet (--no-push). Run publish.bat again when you're ready.")
        return 0
    ahead = git("rev-list", "--count", "@{u}..HEAD")
    if ahead.returncode == 0 and ahead.stdout.strip() == "0":
        print("\nNothing new to publish.")
        return 0
    p = subprocess.run(["git", "push"], cwd=HERE, text=True)
    if p.returncode != 0:
        print("\nCouldn't push (see above). Your notes are committed; run publish.bat again once that's fixed.")
        return 1
    site = build.load("site.json", {}).get("url", "").rstrip("/")
    print(f"\nUploaded. The site rebuilds in a minute or two: {site}/reading.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
