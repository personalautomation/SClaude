#!/usr/bin/env python3
"""Build the slide decks from src/ into self-contained HTML pages, and
the process map from sclaude/lib/flow/process.py.

Each deck is src/head.html + the deck's slides + src/tail.html. The decks
link to each other: by default through their sibling file names, so the
pages work from a checkout; --stack-url and --sclaude-url replace those
links when the pages are published somewhere else. A screenshot a deck
shows is src/img/<name>, written {{IMG:<name>}} and inlined as a data URI;
the fonts, src/fonts/, are inlined the same way where head.html says {{FONTS}}.
The full story, one deck picked from all three, is put together by
full_story.py. It is a build product, linked from nowhere and not shared:
the three decks are the sources.

    python3 docs/presentations/build.py
    python3 docs/presentations/build.py --out ~/decks --stack-url URL --sclaude-url URL
"""

import argparse
import base64
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
sys.path.insert(0, str(HERE.parent.parent / "sclaude" / "lib"))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
import process  # noqa: E402
import process_configs  # noqa: E402 — beside this script

# The process map: drawn from the model the code is checked against, so it is
# rebuilt here rather than edited (tests/process.py fails on a stale copy).
PROCESS = "bpmn_diagrams.html"

# The site's visit counter, as on every page of the site (FOOT in
# site/build.py). Added here, not in process_doc.py: that module also writes
# a product's own map, which must not report to this site's counter.
BEACON = ("<!-- Cloudflare Web Analytics: no cookies, no personal data -->"
          "<script type=\"module\" src=\"https://static.cloudflareinsights.com/beacon.min.js\" "
          "data-cf-beacon='{\"token\": \"1551c540e6a543ad8bde221e63195df3\"}'></script>\n")


# Where the site serves this folder: a deck's canonical address.
HOME = "https://sclaude.dev/presentations/"


def published(page, name=None):
    """The page with the counter before </body>, or at its end without one,
    and, given its file name, its canonical address after the description."""
    if name:
        page, n = re.subn(r'<meta name="description" content="[^"]*">\n',
                          lambda m: m.group(0) + f'<link rel="canonical" href="{HOME}{name}">\n', page, count=1)
        assert n, f"{name}: no meta description to put the canonical address after"
    i = page.rfind("</body>")
    return page + BEACON if i < 0 else page[:i] + BEACON + page[i:]

DECKS = [
    # file, title (50-60 characters: search engines flag a short one), the mark
    # at the foot of each slide, the link to another deck (empty for a deck that
    # stands on its own), what search results show
    ("sclaude_in_details.html", "SClaude in depth: gates, hooks and AI review — slide deck", "sclaude · in depth",
     '<a href="{{STACK}}" target="_blank" rel="noopener">&larr; stack deck</a>',
     "SClaude in depth: the fixed path, gates on evidence, rules in hooks, feedback loops and AI review."),
    ("sclaude_instruments.html", "AI stack for a PoC or MVP, run from a phone — SClaude deck", "AI stack for PoC & MVP",
     '<a href="{{SCLAUDE}}" target="_blank" rel="noopener">sclaude deck &rarr;</a>',
     "The stack for a PoC or an MVP — Next.js, Supabase, Vercel, GitHub — and running AI development from a phone."),
    ("vibe_coding_story.html", "Why a team needs a harness for AI coding: the deck — SClaude", "why sclaude exists", "",
     "Why a team needs a harness for AI coding: from a zoo of homemade tools to one shared tool in the company's git."),
]


FONT_NOTICE = ("/* Bricolage Grotesque: Copyright 2022 The Bricolage Grotesque Project Authors. "
               "IBM Plex: Copyright 2017 IBM Corp., with Reserved Font Name \"Plex\". "
               "Licensed under the SIL Open Font License 1.1, https://openfontlicense.org */\n")


def data_uri(path, mime):
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def inline_assets(page):
    """The page with its screenshots and fonts in it as data URIs."""
    # The notes for whoever edits fonts.css stay there; a deck carries the
    # licence notice the fonts' OFL asks every copy to keep.
    css = re.sub(r"/\*.*?\*/\s*", "", (SRC / "fonts" / "fonts.css").read_text(), flags=re.S)
    fonts = FONT_NOTICE + re.sub(r"url\(([\w.-]+\.woff2)\)",
                                 lambda m: f"url({data_uri(SRC / 'fonts' / m.group(1), 'font/woff2')})", css)
    return re.sub(r"\{\{IMG:([\w.-]+\.webp)\}\}", lambda m: data_uri(SRC / "img" / m.group(1), "image/webp"),
                  page).replace("{{FONTS}}", fonts)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=HERE)
    ap.add_argument("--stack-url", default="sclaude_instruments.html")
    ap.add_argument("--sclaude-url", default="sclaude_in_details.html")
    args = ap.parse_args()

    head = (SRC / "head.html").read_text()
    tail = (SRC / "tail.html").read_text()
    links = {"{{STACK}}": args.stack_url, "{{SCLAUDE}}": args.sclaude_url}
    args.out.mkdir(parents=True, exist_ok=True)
    for name, title, mark, other, desc in DECKS:
        page = (head.replace("{{TITLE}}", title).replace("{{DESC}}", desc)
                + (SRC / name).read_text()
                + tail.replace("{{MARK}}", mark).replace("{{OTHER}}", other))
        for key, url in links.items():
            page = page.replace(key, url)
        page = inline_assets(page)
        (args.out / name).write_text(published(page, name))
        print(args.out / name)
    import full_story  # picks its slides from the decks above
    full_story.write(args.out / full_story.NAME)
    print(args.out / full_story.NAME)
    (args.out / PROCESS).write_text(published(process.doc(), PROCESS))
    print(args.out / PROCESS)
    (args.out / process_configs.NAME).write_text(process_configs.text())
    print(args.out / process_configs.NAME)


if __name__ == "__main__":
    main()
