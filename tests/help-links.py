#!/usr/bin/env python3
"""The help page's addresses: every line that sends a person to
https://sclaude.dev/help/#<code> finds an entry there.

- every <code> the code names (sclaude, bin, keepawake, skills, install.sh)
  is an anchor, `<a id="<code>"></a>`, of docs/troubleshooting.md, and every
  such anchor is named by some line: an entry nothing links to needs no
  anchor, and an anchor renamed alone sends the person to the page's top;
- the built page, docs/help/index.html, carries each anchor as an id (the page
  itself being current is tests/site.py's), and site/build.py writes it where
  the lines' address points.

Run it with: python3 tests/help-links.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import benchlib  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDRESS = "https://sclaude.dev/help/#"
LINK = re.compile(re.escape(ADDRESS) + r"([a-z0-9-]+)")
failures = []


def fail(msg):
    failures.append(msg)


with open(os.path.join(ROOT, "docs", "troubleshooting.md"), encoding="utf-8") as f:
    anchors = re.findall(r'^<a id="([a-z0-9-]+)"></a>', f.read(), re.M)
if len(anchors) != len(set(anchors)):
    fail("docs/troubleshooting.md: an anchor appears twice")

named = {}
paths = [os.path.join(ROOT, "install.sh")]
for top in ("sclaude", "bin", "keepawake", "skills"):
    for base, dirs, files in os.walk(os.path.join(ROOT, top)):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules")]
        paths += [os.path.join(base, n) for n in files]
for path in paths:
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        continue
    for code in LINK.findall(text):
        named.setdefault(code, os.path.relpath(path, ROOT))

if len(named) < 10:
    fail(f"only {len(named)} help link(s) found in the code: {sorted(named)}")
for code, where in sorted(named.items()):
    if code not in anchors:
        fail(f"{where}: links to {ADDRESS}{code}, which docs/troubleshooting.md has no anchor for")
for code in anchors:
    if code not in named:
        fail(f"docs/troubleshooting.md: the anchor {code!r} is linked from no line the code prints")

# The built page and its build, where the site is here (benchlib.SITE_HERE).
if benchlib.SITE_HERE:
    with open(os.path.join(ROOT, "docs", "help", "index.html"), encoding="utf-8") as f:
        page = f.read()
    for code in anchors:
        if f'id="{code}"' not in page:
            fail(f"docs/help/index.html: no id {code!r} — run python3 site/build.py")

    with open(os.path.join(ROOT, "site", "build.py"), encoding="utf-8") as f:
        build = f.read()
    if 'BASE = "https://sclaude.dev/"' not in build or 'os.path.join(DOCS, "help", "index.html")' not in build:
        fail(f"site/build.py no longer writes the page at {ADDRESS}")

for f in failures:
    print("FAIL:", f)
print("help-links: %s" % ("ok" if not failures else f"{len(failures)} failure(s)"))
sys.exit(1 if failures else 0)
