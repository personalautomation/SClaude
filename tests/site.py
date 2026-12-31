#!/usr/bin/env python3
"""The site's built pages: current, linked and in step with the landing page.

- docs/roadmap.html, docs/materials.html, docs/materials/*.html,
  docs/team.html (named by nothing else the site serves), docs/help/index.html and docs/sitemap.xml are what `python3 site/build.py`
  writes from site/ (the help page from docs/troubleshooting.md);
- every relative link and anchor in the built pages points at a file (and an
  id) that exists, so a renamed material or section is caught;
- index.html and contact.html carry the same two page buttons the built
  pages do (their nav is written by hand);
- every material has its share card (site/og.mjs);
- The glossary's links lead to the site's files; every page loads it.
- Every page loads the Cloudflare Web Analytics beacon, the decks and the
  process map too (docs/presentations/build.py).
- Every page has one h1, a meta description of at most 160 characters and
  a title of at most 65.
- The releases the deploy hands the build (--releases, GitHub's answer):
  a page each, a section at the hub's foot, at most one card among its
  latest, in the sitemap, the feed and llms.txt, and the landing footer
  naming the newest; the Markdown twins and llms-full.txt carry the text.
- git-baseline.py runs on a small repository of its own: one period, --compare,
  and --format sheet, whose rows must be pilot-baseline.csv's; the workbook
  and the page of the same sheet are whole.
"""
import csv
import datetime
import glob
import html
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import fail, finish  # noqa: E402
import benchlib  # noqa: E402
if not benchlib.SITE_HERE:
    print("site: skipped — the site is not checked out here")
    sys.exit(0)
DOCS = os.path.join(ROOT, "docs")


run = subprocess.run([sys.executable, os.path.join(ROOT, "site", "build.py"), "--check"],
                     capture_output=True, text=True)
if run.returncode != 0:
    fail("site/build.py --check:\n" + run.stdout + run.stderr)

# security.txt (RFC 9116) goes stale on its Expires date, and scanners then
# ignore its contacts: a month ahead, renew it.
with open(os.path.join(DOCS, ".well-known", "security.txt")) as f:
    expires = next((line.split(":", 1)[1].strip() for line in f if line.startswith("Expires:")), None)
if not expires:
    fail("docs/.well-known/security.txt: no Expires line")
elif datetime.datetime.fromisoformat(expires.replace("Z", "+00:00")) < \
        datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30):
    fail(f"docs/.well-known/security.txt: expires {expires} — move it a year ahead")

built = [os.path.join(DOCS, "roadmap.html"), os.path.join(DOCS, "team.html"), os.path.join(DOCS, "materials.html"),
         os.path.join(DOCS, "tools", "pilot-baseline.html"), os.path.join(DOCS, "help", "index.html"),
         os.path.join(DOCS, "glossary.html")]
built += [os.path.join(DOCS, "materials", n) for n in sorted(os.listdir(os.path.join(DOCS, "materials")))
          if n.endswith(".html")]
linked = built + [os.path.join(DOCS, "index.html"), os.path.join(DOCS, "contact.html")]
ids = {}
for path in linked:
    with open(path, encoding="utf-8") as f:
        ids[os.path.normpath(path)] = set(re.findall(r'\bid="([^"]+)"', f.read()))

for path in linked:
    with open(path, encoding="utf-8") as f:
        text = f.read()
    rel = os.path.relpath(path, ROOT)
    for href in re.findall(r'href="([^"]+)"', text):
        if re.match(r"^(https?:|mailto:|#$)", href):
            continue
        target, _, anchor = href.partition("#")
        target = target.split("?")[0]
        dest = os.path.normpath(os.path.join(os.path.dirname(path), target)) if target else os.path.normpath(path)
        if target.endswith("/") or target in ("./", "../"):
            dest = os.path.join(dest, "index.html")
        if os.path.isdir(dest):
            dest = os.path.join(dest, "index.html")
        if not os.path.exists(dest):
            fail(f"{rel}: link to {href} — no such file")
        elif anchor and dest in ids and anchor not in ids[dest]:
            fail(f"{rel}: link to {href} — no id {anchor!r} there")

# Only a direct link leads to the team page: nothing else the site serves names it.
for folder, _, names in os.walk(DOCS):
    for name in names:
        path = os.path.join(folder, name)
        if name.endswith((".html", ".js", ".css", ".json", ".xml", ".txt", ".md")) and path not in (
                os.path.join(DOCS, "team.html"), os.path.join(DOCS, "team.css"), os.path.join(DOCS, "team.js")):
            with open(path, encoding="utf-8") as f:
                if re.search(r"\bteam\.(html|css|js|json)\b", f.read()):
                    fail(f"{os.path.relpath(path, ROOT)}: names the team page, which only a direct link"
                         " leads to (site/README.md, \"The team page\")")

for name in sorted(os.listdir(os.path.join(ROOT, "site", "materials"))):
    slug = name[:-5]
    if name.endswith(".html") and not os.path.exists(os.path.join(DOCS, "media", "og", slug + ".jpg")):
        fail(f"docs/media/og/{slug}.jpg: no share card for the material — run node site/og.mjs")

for page in ("index.html", "contact.html"):
    with open(os.path.join(DOCS, page), encoding="utf-8") as f:
        text = f.read()
    if not re.search(r'<script src="glossary\.js\?v=[0-9a-f]+" defer></script>', text):
        fail(f"docs/{page}: does not load glossary.js by its version")
    for button in ('class="nav-go go-road" href="roadmap.html"', 'class="nav-go go-mat" href="materials.html"',
                   'class="nav-info" type="button" data-glossary'):
        if button not in text:
            fail(f"docs/{page}: the nav lacks {button}")

# Every page counts its visits with the same Cloudflare beacon (FOOT in
# build.py, by hand in index.html and contact.html, published() in
# docs/presentations/build.py for the decks and the process map).
BEACON = 'data-cf-beacon=\'{"token": "1551c540e6a543ad8bde221e63195df3"}\''
DECKS = [os.path.join(DOCS, "presentations", n) for n in sorted(os.listdir(os.path.join(DOCS, "presentations")))
         if n.endswith(".html")]
for path in built + DECKS + [os.path.join(DOCS, "index.html"), os.path.join(DOCS, "contact.html")]:
    with open(path, encoding="utf-8") as f:
        if BEACON not in f.read():
            fail(f"{os.path.relpath(path, ROOT)}: no Cloudflare Web Analytics beacon")

# What search engines read on every page (Bing's site audit flags each):
# one h1, a meta description of at most 160 characters, and a title of at
# most 65. The build refuses a material over the limits; this holds the
# hand-written pages, the decks and the process map to them too.
TITLE_MAX = 65


def title_fault(text):
    """What is wrong with a page's <title>, or None."""
    m = re.search(r"<title>(.*?)</title>", text, re.S)
    title = html.unescape(m.group(1).strip()) if m else ""
    if not title:
        return "no <title>"
    return f"the title is {len(title)} characters, over {TITLE_MAX}" if len(title) > TITLE_MAX else None


# The materials that are about the deck they show.
DECK_PAGES = {"laptop-to-phone.html", "vibe-coding-story.html"}
# The slide each deck's picture is taken of (docs/couplings.md).
with open(os.path.join(ROOT, "site", "deck_posters.mjs"), encoding="utf-8") as f:
    SHOTS = dict(re.findall(r'name: "([^"]+)", deck: "([^"]+)"', f.read()))
PAGES = sorted(p for p in glob.glob(os.path.join(DOCS, "**", "*.html"), recursive=True)
               if os.sep + os.path.join("presentations", "src") + os.sep not in p)
for path in PAGES:
    with open(path, encoding="utf-8") as f:
        text = f.read()
    rel = os.path.relpath(path, ROOT)
    h1 = len(re.findall(r"<h1[\s>]", text))
    if h1 != 1:
        fail(f"{rel}: {h1} <h1> elements — a page has one (a later heading set like it: <h2 class=\"h1\">)")
    m = re.search(r'<meta name="description" content="([^"]*)"', text)
    if not m or not m.group(1).strip():
        fail(f"{rel}: no meta description")
    elif len(html.unescape(m.group(1))) > 160:
        fail(f"{rel}: the meta description is {len(html.unescape(m.group(1)))} characters, over 160")
    # A frame's text is read as the page's own (docs/deck-frame.js), so only
    # a page about its deck loads it at once.
    if re.search(r"<iframe[^>]*\ssrc=", text) and os.path.basename(path) not in DECK_PAGES:
        fail(f"{rel}: an <iframe src> — a deck here takes data-deck and a picture (site/README.md)")
    if "data-deck=" in text and "deck-frame.js" not in text:
        fail(f"{rel}: a data-deck frame without deck-frame.js")
    for tag in re.findall(r"<iframe[^>]* data-deck=[^>]*>", text):
        if ' loading="lazy"' not in tag:
            fail(f"{rel}: a data-deck frame without loading=\"lazy\" loads at the reader's first move, however far it is")
    pictured = re.findall(r'data-deck="[^"]*presentations/([^"]+)".*?class="deck-poster" src="[^"]*decks/([^"]+)\.jpg"', text, re.S)
    if len(pictured) != text.count(" data-deck="):
        fail(f"{rel}: a data-deck frame whose picture this test cannot read")
    for deck, picture in pictured:
        if SHOTS.get(picture) != deck:
            fail(f"{rel}: shows {deck}, but its picture {picture} is of {SHOTS.get(picture)} (SHOTS in site/deck_posters.mjs)")
        if 'class="dk on"' in text and f'class="dk on" data-src="presentations/{deck}"' not in text:
            fail(f"{rel}: opens on {deck}, not the first button's slide")
    for poster in re.findall(r'(?:src|srcset)="([^"]*media/decks/[^"]*)"', text):
        if not os.path.isfile(os.path.join(os.path.dirname(path), poster)):
            fail(f"{rel}: no {poster} — run node site/deck_posters.mjs")
    for tag in re.findall(r"<(?:video|img)\b[^>]*>", re.sub(r"<script\b.*?</script>", "", text, flags=re.S)):
        if path not in DECKS and not (" width=" in tag and " height=" in tag):
            fail(f"{rel}: no width and height, so the page moves as it loads: {tag[:90]}")
    if path in DECKS and "noindex" not in text:
        address = f'<link rel="canonical" href="https://sclaude.dev/presentations/{os.path.basename(path)}">'
        if address not in text:
            fail(f"{rel}: no canonical address")
    fault = title_fault(text)
    if fault:
        fail(f"{rel}: {fault}")

with tempfile.TemporaryDirectory() as tmp:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")

    def git(*args, when=None):
        e = dict(env)
        if when:
            e["GIT_AUTHOR_DATE"] = e["GIT_COMMITTER_DATE"] = when
        subprocess.run(["git", "-C", tmp, *args], check=True, capture_output=True, env=e)

    git("init", "-q", "-b", "main")
    for day, name in ((1, "a"), (2, "b"), (4, "c")):
        with open(os.path.join(tmp, name + ".txt"), "w") as f:
            f.write("line\n" * day)
        git("add", ".")
        git("commit", "-q", "-m", f"add {name}", when=f"2026-11-0{day}T12:00:00Z")
        git("tag", "-a", "-m", "release", f"v0.{day}", when=f"2026-11-0{day}T18:00:00Z")
    out = subprocess.run([sys.executable, os.path.join(DOCS, "tools", "git-baseline.py"), "--repo", tmp,
                          "--days", "10", "--end", "2026-11-05", "--format", "json"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        fail("git-baseline.py failed:\n" + out.stderr)
    else:
        r = json.loads(out.stdout)
        if r["release_source"] != "tags" or r["releases"] != 3:
            fail(f"git-baseline.py: expected 3 tag releases, got {r['release_source']} {r['releases']}")
        if r["lead_time_hours_median"] != 6:
            fail(f"git-baseline.py: lead time median should be 6 h, got {r['lead_time_hours_median']}")

    tool = [sys.executable, os.path.join(DOCS, "tools", "git-baseline.py"), "--repo", tmp]
    # --compare: before the 3rd against from it on; the same release kind both sides.
    out = subprocess.run(tool + ["--days", "5", "--end", "2026-11-05", "--compare", "2026-11-03", "--format", "json"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        fail("git-baseline.py --compare failed:\n" + out.stderr)
    else:
        r = json.loads(out.stdout)
        if (r["before"]["releases"], r["after"]["releases"]) != (2, 1) or r["after"]["release_source"] != "tags":
            fail(f"git-baseline.py --compare: expected 2 then 1 tag releases, got {r['before']['releases']} {r['after']['releases']} {r['after']['release_source']}")
    # --format sheet: the table's rows, Start filled; --into keeps the rest.
    started = os.path.join(tmp, "pilot.csv")
    with open(os.path.join(DOCS, "tools", "pilot-baseline.csv"), encoding="utf-8") as f:
        table = list(csv.reader(f))
    table[-1][7] = "kept"
    with open(started, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(table)
    out = subprocess.run(tool + ["--days", "10", "--end", "2026-11-05", "--format", "sheet", "--column", "week6", "--into", started],
                         capture_output=True, text=True)
    rows = list(csv.reader(out.stdout.splitlines()))
    if out.returncode != 0 or [r[:4] for r in rows] != [r[:4] for r in table]:
        fail("git-baseline.py --format sheet: its rows differ from docs/tools/pilot-baseline.csv\n" + out.stderr)
    elif rows[1][5] != "6.0" or rows[-1][7] != "kept":
        fail(f"git-baseline.py --format sheet --into: expected Week 6 lead time 6.0 and the comment kept, got {rows[1][5]!r} {rows[-1][7]!r}")
    # The page's "Save as CSV" writes the same header, by a copy in its script.
    with open(os.path.join(DOCS, "tools", "pilot-baseline.js"), encoding="utf-8") as f:
        head = re.search(r"HEAD=(\[[^\]]*\])", f.read())
    if not head or json.loads(head[1].replace("'", '"')) != table[0]:
        fail("docs/tools/pilot-baseline.js: HEAD is not pilot-baseline.csv's header")

# The workbook and the page are written from the script's rows too: the
# workbook opens as one, its formulas and example in place.
with zipfile.ZipFile(os.path.join(DOCS, "tools", "pilot-baseline.xlsx")) as z:
    names = set(z.namelist())
    for part in ("xl/workbook.xml", "xl/styles.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"):
        if part not in names:
            fail(f"docs/tools/pilot-baseline.xlsx: no {part}")
    if "xl/worksheets/sheet1.xml" in names:
        sheet1 = z.read("xl/worksheets/sheet1.xml").decode()
        if sheet1.count("<f>") != 2 * 13 or "conditionalFormatting" not in sheet1:
            fail("docs/tools/pilot-baseline.xlsx: the change formulas or their colours are missing")
    if "Example (invented numbers)" not in z.read("xl/workbook.xml").decode():
        fail("docs/tools/pilot-baseline.xlsx: the example sheet must say its numbers are invented")
with open(os.path.join(DOCS, "tools", "pilot-baseline.html"), encoding="utf-8") as f:
    page = f.read()
for needed in ('src="pilot-baseline.js?v=', "Example — invented numbers", "data-rows="):
    if needed not in page:
        fail(f"docs/tools/pilot-baseline.html: lacks {needed}")
# Its rows are in the page, one per metric, for the script to take over:
# three inputs and a comment each, in that order.
sheet = re.findall(r'<tr data-row="(\d+)">(.*?)</tr>', page, re.S)
if sorted(int(i) for i, _ in sheet) != list(range(len(json.loads(html.unescape(re.search(r"data-rows='([^']*)'", page)[1]))))):
    fail("docs/tools/pilot-baseline.html: not a row in the page for every metric")
if any(re.findall(r'class="sp-in[^"]*"><(\w+)', row) != ["input"] * 3 + ["textarea"] for _, row in sheet):
    fail("docs/tools/pilot-baseline.html: a row's fields are not what draw() in pilot-baseline.js takes")

# The emulator's map holds its height by one class (docs/couplings.md).
for name, needed in (("process-emulator.js", "'emu-map waits'"), ("pages.css", ".emu-map.waits{")):
    with open(os.path.join(DOCS, name), encoding="utf-8") as f:
        if needed not in f.read():
            fail(f"docs/{name}: no {needed}, which holds the emulator's height until its map is in")

# The glossary: every link in it leads to a file of the site, and every
# term's expression compiles.
with open(os.path.join(ROOT, "site", "glossary.html"), encoding="utf-8") as f:
    source = re.sub(r"<!--.*?-->", "", f.read(), flags=re.S)
for href in re.findall(r'href="([^"#]+)"', source):
    if not href.startswith("http") and not os.path.exists(os.path.join(DOCS, href)):
        fail(f"site/glossary.html: link to {href}, which is not in docs/")
for match in re.findall(r'data-match="([^"]+)"', source):
    try:
        re.compile(match)
    except re.error as e:
        fail(f"site/glossary.html: data-match {match!r}: {e}")

# The releases, as the deploy builds them: two of them newer than every
# material, so the latest row could take both and must take one.
sys.path.insert(0, os.path.join(ROOT, "site"))
import build  # noqa: E402
with tempfile.TemporaryDirectory() as tmp:
    fixture = os.path.join(tmp, "releases.json")
    with open(fixture, "w") as f:
        json.dump([{"tag_name": "v9.1", "name": "Older thing", "published_at": "2099-01-01T10:00:00Z",
                    "html_url": "https://github.com/x/y/releases/tag/v9.1",
                    "body": "**Older.** It does one thing.\n\n- a point\n- another"},
                   {"tag_name": "v9.2", "name": "Newest thing", "published_at": "2099-02-01T10:00:00Z",
                    "html_url": "https://github.com/x/y/releases/tag/v9.2",
                    "body": "> **Updated:** an editor's note.\n\nFirst paragraph of the newest release.\n\n## A section\n\nMore `code` here."},
                   {"tag_name": "v9.10", "name": "Same day, later", "published_at": "2099-02-01T12:00:00Z",
                    "html_url": "https://github.com/x/y/releases/tag/v9.10",
                    "body": "It escapes `</script>` in a deck."},
                   {"tag_name": "v9.4", "name": "A release named after a commit subject far longer than a search result shows",
                    "published_at": "2099-01-15T10:00:00Z", "html_url": "https://github.com/x/y/releases/tag/v9.4",
                    "body": "Its title is cut in the tab."},
                   {"tag_name": "v1.13.1", "name": "Dressed", "published_at": "2026-12-31T07:45:18Z",
                    "html_url": "https://github.com/x/y/releases/tag/v1.13.1",
                    "body": "## Hello\n\nhttps://github.com/user-attachments/assets/ab-1\n\nMore."},
                   {"tag_name": "v9.3", "name": "Draft", "published_at": "2099-03-01T10:00:00Z", "draft": True,
                    "html_url": "", "body": ""}], f)
    releases = build.read_releases(fixture)
    out = build.outputs(releases)
if set(releases) != {"v1.13.1", "v9.1", "v9.2", "v9.4", "v9.10"}:
    fail(f"site/build.py --releases: read {sorted(releases)}, not the five published releases")
for tag in releases:  # built only in the deploy, so the title check above never sees them
    fault = title_fault(out.get(os.path.join(DOCS, "releases", tag + ".html"), ""))
    if fault:
        fail(f"docs/releases/{tag}.html (built from a release): {fault}")
page = out.get(os.path.join(DOCS, "releases", "v9.2.html"), "")
for needed in ("SClaude v9.2: Newest thing", '<p class="lede">First paragraph of the newest release.',
               '<aside class="note"><p><strong>Updated:</strong>', "<h2", "on GitHub"):
    if needed not in page:
        fail(f"docs/releases/v9.2.html (built from a release): lacks {needed!r}")
# A release dressed for an occasion (DRESSED), and no other, carries its look.
dressed = out.get(os.path.join(DOCS, "releases", "v1.13.1.html"), "")
for needed in ("../newyear.css?v=", 'class="mat newyear"', 'class="ny-snow"', 'src="../media/newyear-2027.jpg"',
               'poster="../media/newyear-2027-poster.jpg"', '<details class="ny-scenes">'):
    if needed not in dressed:
        fail(f"docs/releases/v1.13.1.html (dressed for the New Year): lacks {needed!r}")
    if needed in page:
        fail(f"docs/releases/v9.2.html: has {needed!r}, which is a dressed release's alone")
for name in ("newyear.css", "media/newyear-2027.jpg", "media/newyear-2027-poster.jpg", "media/og/v1.13.1.jpg"):
    if not os.path.exists(os.path.join(DOCS, name)):
        fail(f"docs/{name}: missing, and the dressed release's page names it")
for name in re.findall(r'src="\.\./(media/newyear/[^"]+)"', dressed):
    if not os.path.exists(os.path.join(DOCS, name)):
        fail(f"docs/{name}: missing, and the dressed release's page shows it")
short = out.get(os.path.join(DOCS, "releases", "v9.10.html"), "")
if 'class="wrap article no-toc"' not in short or 'class="toc"' in short:
    fail("docs/releases/v9.10.html: a page without sections must drop the contents column")
for ld in re.findall(r'<script type="application/ld\+json">(.*?)</script>', short, re.S):
    try:
        json.loads(ld)
    except ValueError:
        fail("docs/releases/v9.10.html: </script> in a release's text breaks its structured data")
hub_page = out[os.path.join(DOCS, "materials.html")]
latest_row = hub_page.split("<h2>Latest</h2>", 1)[1].split("</div></div>", 1)[0]
if latest_row.count('href="releases/') != 1 or 'href="releases/v9.10.html"' not in latest_row:
    fail("docs/materials.html: the latest row must hold exactly one release, the newest (v9.10, later the same day)")
if build.RELEASES not in hub_page or 'href="releases/v9.1.html"' not in hub_page:
    fail("docs/materials.html: no release notes section listing every release")
for name, needed in (("sitemap.xml", "releases/v9.1.html"), ("feed.xml", "releases/v9.2.html"),
                     ("llms.txt", "releases/v9.2.html"), ("index.html", 'releases/tag/v9.10">v9.10 release')):
    if needed not in out[os.path.join(DOCS, name)]:
        fail(f"docs/{name}, built with releases: lacks {needed}")
for name in os.listdir(os.path.join(DOCS, "materials")):
    if name.endswith(".html") and not os.path.exists(os.path.join(DOCS, "materials", name[:-5] + ".md")):
        fail(f"docs/materials/{name[:-5]}.md: no Markdown twin")

# A material dated later is out of every list and page until its day, and a
# link to it from a material out already stays its text. Built for a day
# before most of the materials: they must all be missing, and nothing link to them.
early = build.outputs(today="2026-06-01")
early_pages = {os.path.basename(p)[:-5] for p in early if os.path.dirname(p) == os.path.join(DOCS, "materials") and p.endswith(".html")}
if "ai-sdlc" in early_pages or "transformation-without-a-program" not in early_pages:
    fail("site/build.py: a material dated later than the build's day is built, or one dated earlier is not")
hand_linked = {"index.html", "contact.html", "roadmap.html", "glossary.html", "glossary.js"}  # links written by hand: the link check above guards them
for path, text in early.items():
    if isinstance(text, str) and os.path.basename(path) not in hand_linked and re.search(r'materials/ai-sdlc\.(html|md)|href="ai-sdlc\.(html|md)', text):
        fail(f"{os.path.relpath(path, ROOT)}, built before ai-sdlc's date: still names it")
with open(os.path.join(DOCS, "llms-full.txt"), encoding="utf-8") as f:
    full = f.read()
if "## Who checks what" not in full or "<p>" in full:
    fail("docs/llms-full.txt: the materials' text is missing, or still HTML")

# Nothing a reader sees is in Russian or speaks of it (CLAUDE.md, "Nothing in
# Russian where a reader looks"). The pictures are for whoever adds them to read.
# The guide's PDF is printed from the guide (site/guide_pdf.py), which keeps
# the hash of what it printed: a guide changed and not printed again leaves the
# download behind the page.
GUIDE = os.path.join(ROOT, "site", "guide", "ai-sdlc-guide.html")
STAMP = os.path.join(ROOT, "site", "ai-sdlc-guide.sha256")
if os.path.exists(GUIDE):
    with open(GUIDE, "rb") as f:
        printed = hashlib.sha256(f.read()).hexdigest()
    stamp = open(STAMP).read().strip() if os.path.exists(STAMP) else ""
    if stamp != printed or not os.path.exists(os.path.join(DOCS, "media", "ai-sdlc-guide.pdf")):
        fail("docs/media/ai-sdlc-guide.pdf is not the guide as it stands: run python3 site/guide_pdf.py")
NO_RUSSIAN = re.compile(r"[\u0400-\u04ff]|\bRussian?\b|\bru[-_]RU\b|[\"'/]ru[\"'/]", re.I)
READ = [os.path.join(ROOT, "README.md")]
for top in ("docs", "site", os.path.join("wiki", "pages")):
    for ext in ("html", "md", "txt", "xml", "json", "js", "css", "svg"):
        READ += glob.glob(os.path.join(ROOT, top, "**", "*." + ext), recursive=True)
for path in READ:
    if os.path.relpath(path, ROOT) == os.path.join("site", "README.md"):
        continue  # it names the rule
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, start=1):
            found = NO_RUSSIAN.search(line)
            if found:
                fail(f"{os.path.relpath(path, ROOT)}:{n}: {found.group(0)!r} where a reader looks (CLAUDE.md)")

finish()
