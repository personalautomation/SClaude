#!/usr/bin/env python3
"""The site's built pages: current, linked and in step with the landing page.

- docs/roadmap.html, docs/materials.html, docs/materials/*.html,
  docs/help/index.html and docs/sitemap.xml are what `python3 site/build.py`
  writes from site/ (the help page from docs/troubleshooting.md);
- every relative link and anchor in the built pages points at a file (and an
  id) that exists, so a renamed material or section is caught;
- index.html and contact.html carry the same two page buttons the built
  pages do (their nav is written by hand);
- every material has its share card (site/og.mjs);
- The glossary's links lead to the site's files; every page loads it.
- Every page loads the Cloudflare Web Analytics beacon, the decks and the
  process map too (docs/presentations/build.py).
- git-baseline.py runs on a small repository of its own: one period, --compare,
  and --format sheet, whose rows must be pilot-baseline.csv's; the workbook
  and the page of the same sheet are whole.
"""
import csv
import json
import os
import re
import subprocess
import sys
import zipfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
failures = []


def fail(msg):
    failures.append(msg)


run = subprocess.run([sys.executable, os.path.join(ROOT, "site", "build.py"), "--check"],
                     capture_output=True, text=True)
if run.returncode != 0:
    fail("site/build.py --check:\n" + run.stdout + run.stderr)

built = [os.path.join(DOCS, "roadmap.html"), os.path.join(DOCS, "materials.html"),
         os.path.join(DOCS, "tools", "pilot-baseline.html"), os.path.join(DOCS, "help", "index.html")]
built += [os.path.join(DOCS, "materials", n) for n in sorted(os.listdir(os.path.join(DOCS, "materials")))]
ids = {}
for path in built + [os.path.join(DOCS, "index.html"), os.path.join(DOCS, "contact.html")]:
    with open(path, encoding="utf-8") as f:
        ids[os.path.normpath(path)] = set(re.findall(r'\bid="([^"]+)"', f.read()))

for path in built:
    with open(path, encoding="utf-8") as f:
        text = f.read()
    rel = os.path.relpath(path, ROOT)
    if re.search(r"[\u0400-\u04ff]", text):
        fail(f"{rel}: Cyrillic text (the site is in English)")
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

for f in failures:
    print("FAIL:", f)
print("site: %s" % ("ok" if not failures else f"{len(failures)} failure(s)"))
sys.exit(1 if failures else 0)
