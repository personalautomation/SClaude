#!/usr/bin/env python3
"""The AI SDLC guide as a PDF: docs/media/ai-sdlc-guide.pdf.

The guide, site/guide/ai-sdlc-guide.html, is what every material says,
once, in one place. It is no page of the site: the AI SDLC article offers
it, and this script prints it as a book to download: a
cover, the contents, the chapters, page numbers. A link to another material
becomes its address on sclaude.dev, since the file is read away from the site.

    python3 site/guide_pdf.py

It needs a Chromium: CHROME names one, else the newest Playwright keeps, else
one on PATH. It writes the PDF and, beside the guide, the sha256 of the guide
it printed (ai-sdlc-guide.sha256), which tests/site.py compares with the
guide: a guide changed and not printed again fails it. When a new material is
published, what it adds goes into the guide (site/README.md, "The guide and
its PDF"), and this runs again.
"""
import glob
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SOURCE = os.path.join(HERE, "guide", "ai-sdlc-guide.html")
STAMP = os.path.join(HERE, "ai-sdlc-guide.sha256")
OUT = os.path.join(ROOT, "docs", "media", "ai-sdlc-guide.pdf")
FONTS = os.path.join(ROOT, "docs", "fonts", "fonts.css")
SITE = "https://sclaude.dev/"


def source_hash():
    with open(SOURCE, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def chrome():
    if os.environ.get("CHROME"):
        return os.environ["CHROME"]
    found = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-*/chrome")),
                   key=lambda p: int(re.search(r"chromium-(\d+)", p).group(1)))
    if found:
        return found[-1]
    for name in ("chromium", "chromium-browser", "google-chrome"):
        if shutil.which(name):
            return shutil.which(name)
    sys.exit("guide_pdf.py: no Chromium found; set CHROME to one")


def absolute(body):
    """Links to other pages of the site, as addresses on sclaude.dev."""
    def fix(m):
        href = m.group(1)
        if re.match(r"[a-z]+:|#", href):
            return m.group(0)
        if href.startswith("../"):
            return 'href="%s%s"' % (SITE, href[3:])
        return 'href="%smaterials/%s"' % (SITE, href)
    return re.sub(r'href="([^"]*)"', fix, body)


CSS = """
@page { size: A4; margin: 22mm 20mm 22mm 20mm;
  @bottom-center { content: counter(page); font: 9pt Inter, sans-serif; color: #5F6779; }
  @top-right { content: "The AI SDLC guide · sclaude.dev"; font: 8pt Inter, sans-serif; color: #9AA4B8; } }
@page :first { margin: 0; @bottom-center { content: none; } @top-right { content: none; } }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font: 10pt/1.6 Inter, sans-serif; color: #121826; margin: 0; }
.cover { height: 297mm; box-sizing: border-box; padding: 48mm 24mm 24mm; background: #081321; color: #EEF1F6;
  display: flex; flex-direction: column; page-break-after: always; }
.cover .eyebrow { font: 600 9pt Inter, sans-serif; letter-spacing: .14em; text-transform: uppercase; color: #00F0C8; }
.cover h1 { font: 400 46pt/1.02 "Instrument Serif", Georgia, serif; margin: 10mm 0 8mm; letter-spacing: -.01em; }
.cover .lede { font: 13pt/1.5 Inter, sans-serif; color: #C9D1DE; max-width: 140mm; }
.cover .foot { margin-top: auto; font: 10pt Inter, sans-serif; color: #9AA4B8; }
.cover .foot b { color: #EEF1F6; font-weight: 600; }
.toc { page-break-after: always; }
.toc h2 { margin-top: 0; }
.toc ol { list-style: none; padding: 0; font: 11pt/1.9 Inter, sans-serif; }
.toc .intro { color: #3A4356; margin-bottom: 8mm; }
.toc a { color: #121826; text-decoration: none; }
h2 { font: 400 25pt/1.1 "Instrument Serif", Georgia, serif; margin: 0 0 6mm; page-break-before: always; color: #121826; }
.toc h2, .intro h2 { page-break-before: auto; }
h3 { font: 600 12.5pt/1.3 Inter, sans-serif; margin: 7mm 0 2mm; page-break-after: avoid; }
p, li { orphans: 3; widows: 3; }
a { color: #0F766E; }
code { font: 8.8pt "JetBrains Mono", monospace; background: #F0EDE6; padding: 0 2px; border-radius: 3px; }
pre { background: #F0EDE6; padding: 3mm; border-radius: 2mm; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; font: 9pt/1.4 Inter, sans-serif; margin: 3mm 0 4mm; page-break-inside: avoid; }
th, td { border-bottom: .4pt solid #E2DED5; padding: 1.6mm 2mm; text-align: left; vertical-align: top; }
th { background: #F0EDE6; font-weight: 600; }
aside { border-left: 2pt solid #0F766E; background: #DDF0EC; padding: 2.5mm 4mm; margin: 4mm 0; page-break-inside: avoid; }
aside h4 { font: 700 8pt Inter, sans-serif; letter-spacing: .1em; text-transform: uppercase; color: #0B5C56; margin: 0 0 1mm; }
aside p { margin: 0; }
aside.note { background: #F8E6DA; border-color: #A44A1B; font-size: 12pt; }
.read-more { font: 9pt Inter, sans-serif; color: #5F6779; border-top: .4pt solid #E2DED5; padding-top: 2mm; margin-top: 6mm; }
.back { page-break-before: always; font: 11pt/1.6 Inter, sans-serif; }
.back p { margin: 0 0 5mm; }
.faq summary { font: 600 11pt/1.4 Inter, sans-serif; margin-top: 5mm; list-style: none; }
.faq summary::-webkit-details-marker { display: none; }
.faq p { margin-top: 1.5mm; }
"""


def page(meta, body):
    chapters = re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', body)
    # What comes before the first chapter introduces the guide: on the
    # contents page, not a page of its own.
    first = body.index("<h2")
    intro, body = body[:first], body[first:]
    toc = "".join('<li><a href="#%s">%s</a></li>' % (i, t) for i, t in chapters)
    return """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>%(title)s</title><link rel="stylesheet" href="file://%(fonts)s"><style>%(css)s</style></head><body>
<section class="cover"><span class="eyebrow">SClaude · free guide</span><h1>%(cover)s</h1>
<p class="lede">%(lede)s</p>
<p class="foot"><b>sclaude.dev</b> · edition of %(date)s · free to use and to pass on</p></section>
<section class="toc"><div class="intro">%(intro)s</div><h2>Contents</h2><ol>%(toc)s</ol></section>
%(body)s
<section class="back"><h2>Use it your way</h2>
<p><b>Take it as it is.</b> SClaude, the harness this guide describes, is open source under MIT:
<a href="https://github.com/personalautomation/SClaude">github.com/personalautomation/SClaude</a>.
Install it and run your next feature through the whole cycle.</p>
<p><b>Take the idea.</b> Everything here is free to use and to pass on. Build your own harness
around your tools, step by step; each chapter's articles on
<a href="%(site)smaterials.html">sclaude.dev/materials</a> go deeper.</p>
<p><b>Take us with it.</b> We adapt the harness to your team's process, stack and rules in a
13-week pilot, with the numbers before and after:
<a href="%(site)sroadmap.html">sclaude.dev/roadmap</a> ·
<a href="%(site)scontact.html">sclaude.dev/contact</a>.</p></section>
</body></html>""" % {"title": html.escape(meta["title"]), "fonts": FONTS, "css": CSS,
                     "cover": html.escape(meta.get("cover") or meta["short"]),
                     "lede": html.escape(meta["lede"]), "date": date.today().strftime("%B %Y"),
                     "toc": toc, "intro": absolute(intro), "body": absolute(body), "site": SITE}


def main():
    with open(SOURCE, encoding="utf-8") as fh:
        text = fh.read()
    m = re.match(r"<!--(\{.*?\})-->\n", text, re.S)
    meta, body = json.loads(m.group(1)), text[m.end():]
    # The page's own download button is no use inside the file it downloads.
    body = re.sub(r'<p class="get-pdf">.*?</p>\n', "", body, flags=re.S)
    # Paper has no clicks: every question is printed open.
    body = body.replace('<details class="faq">', '<details class="faq" open>')
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "guide.html")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(page(meta, body))
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        subprocess.run([chrome(), "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                        "--user-data-dir=" + os.path.join(tmp, "profile"),
                        "--print-to-pdf=" + OUT, "file://" + src],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    with open(STAMP, "w") as fh:
        fh.write(source_hash() + "\n")
    print("%s (%d KB)" % (os.path.relpath(OUT, ROOT), os.path.getsize(OUT) // 1024))


if __name__ == "__main__":
    main()
