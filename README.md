# shreshtha48.github.io

My personal website: <https://shreshtha48.github.io>

Four pages (Home, Research, Writing, CV) plus an RSS feed at `/feed.xml` that collects my posts from LessWrong and Hashnode. The RSS link in the menu goes to `/rss.html`, a page that lists the feeds with addresses to copy (browsers no longer style raw feed files). A GitHub Action rebuilds the site on every push and once a day, so new posts show up on the Writing page and in the feed without me doing anything.

There's also a Reading page with my daily reading notes (see [Reading notes](#reading-notes) below).

## Changing things

| To change | Edit |
| --- | --- |
| Bio on the home page (one entry per paragraph), the `now.txt` window, the RSS feed's title and description, page intros | `site.json` (`about.paragraphs`, `now`, `feed`, `research_intro`, `writing_intro`, `cv_intro`) |
| Which projects are featured on the home page, and their one-liners and labels | `site.json` (`featured`, `short`, `labels`, `titles`) |
| Projects on the Research page, experience, education, skills | `data/resume/*.json` (copied from my resume folder; the Research page uses the same bullets as the resume) |
| Resume PDF | replace `assets/Shreshtha_Modi.pdf` |
| Photo | replace `assets/photo.jpg` (square) |
| A post published somewhere other than LessWrong or Hashnode | add it to `data/extra_posts.json` (same fields as `data/posts.json`) |
| Reading notes | `reading/<date>.md`, one file per day (see below) |
| Reading page intro, reading feed's title and description | `site.json` (`reading_intro`, `reading_feed`) |
| Colours, fonts, layout | `assets/style.css` |

Text in the JSON files can use `**bold**` and `[link text](https://...)`.

After updating the resume: copy the files from the resume folder's `data/` into `data/resume/` and the new PDF into `assets/`.

## Reading notes

The Reading page (`/reading.html`), a page for each day (`/reading/2026-12-19.html`) and a separate feed (`/reading.xml`) are built from the files in `reading/`, one per day. The Reading link appears in the menu once there's at least one day.

Each morning the AI safety digest drafts that day's file in `reading/drafts/`, listing the papers it wrote up. To publish a day:

1. Open the draft. Running `scripts\write_notes.bat` in the digest folder opens the latest one.
2. Write a few lines about the day at the top, and a note under any paper you read. Delete the section of any paper you don't want on the site; a paper you keep without a note is listed by title only. Anything between `<!--` and `-->` is never published: that's where the digest's TL;DRs and the day's shorter mentions are.
3. Double-click `publish.bat`. It saves the day as `reading/<date>.md` without the hidden comments, checks that the site builds, then commits only the `reading/` folder and pushes it. The site updates a minute or two later.

Drafts you haven't written in are left alone, and `reading/drafts/` is in `.gitignore`, so drafts never reach GitHub. To change a day that's already up, edit `reading/<date>.md` and run `publish.bat` again.

A day's file looks like this (you can also write one by hand):

```markdown
---
date: 2026-12-19
title: an optional headline for the day
---

A few lines about the day.

## [Paper title](https://arxiv.org/abs/2612.00001)
authors: A. Author, B. Author et al.
source: arXiv

My note on it.
```

Notes can use paragraphs, `- ` lists, `> ` quotes, `**bold**`, `*italic*`, `` `code` ``, `[links](https://...)` and plain links.

## Building on my computer

Needs Python 3.12 or newer, nothing to install.

```
python build.py              # fetches posts, writes the site to _site/
python build.py --offline    # uses the saved posts in data/posts.json
python -m http.server -d _site 8000
python publish.py            # publish reading notes (what publish.bat runs)
```

Then open <http://localhost:8000>.

## Deploying

Pushing to `main` deploys. In the repository's Settings → Pages, "Source" must be set to **GitHub Actions** (one-time setup). To rebuild without a change (for example right after publishing a post), open the Actions tab → "Build and deploy" → "Run workflow".

## Credits

Fonts: Comic Neue, Fredoka and Silkscreen, all under the SIL Open Font License (see `assets/fonts/LICENSE.txt`).
