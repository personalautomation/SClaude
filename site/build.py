#!/usr/bin/env python3
"""Build the site's pages beside the landing page.

    python3 site/build.py           write docs/roadmap.html, docs/materials.html,
                                    docs/materials/<slug>.html, docs/sitemap.xml and
                                    the pilot's sheet in docs/tools/ (pilot_sheet.py)
    python3 site/build.py --check   write nothing; exit 1 when a built file is
                                    not what the sources write (tests/site.py)
    python3 site/build.py --published-today
                                    write nothing; print the address of each
                                    material whose day is today, for the
                                    deploy's IndexNow ping

`docs/schema/config.json` — the schema a product's .sclaude/config.json names in
"$schema" — is what sclaude/lib/core/config_schema.py writes.

`docs/help/index.html` — sclaude.dev/help/, which lines sclaude prints link to
by an entry's anchor — is built from the guide `docs/troubleshooting.md` (help_page()).

The sources are `site/roadmap.html` and `site/materials/<slug>.html`, each an
HTML comment holding a JSON header followed by the body; site/README.md spells
the format out; `docs/team.html` is built from `site/team.json` (team_page.py). index.html and contact.html are written by hand and carry the
same navigation; keep NAV in step with theirs. The build only stamps the
glossary's version into their script tag.
"""
import datetime
import functools
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_sheet  # noqa: E402
import md_out  # noqa: E402
import team_page  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sclaude", "lib", "core"))
import config_schema  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "site")
DOCS = os.path.join(ROOT, "docs")
BASE = "https://sclaude.dev/"
GLOSSARY_VERSION = ""  # set by outputs(): a hash of docs/glossary.js for its address
UPDATED = "2026-12-03"  # a material's date when its header names none
AUTHOR = {"@type": "Person", "name": "Ilia Poliakov",
          "url": "https://www.linkedin.com/in/poliakovilia/",
          "worksFor": {"@type": "Organization", "name": "SClaude", "url": BASE}}
REPO = "https://github.com/personalautomation/SClaude"
# SClaude's releases, read from GitHub by the deploy (--releases): a page each
# under docs/releases/, a section at the foot of the hub, and at most one card
# among the hub's latest. Without the file the site has none of them.
RELEASES = "Release notes"

GROUPS = [
    ("Adoption", "How to roll AI out in a team: the plan, the pilot, the policy, the templates."),
    ("Approach", "The ideas an AI-driven development process is built on."),
    ("Practices", "Files, rules and checks to put into a repository this week."),
    ("Metrics", "Did it pay off: delivery speed, quality, cost and ROI."),
    ("Notes", "Short pieces from practice: what worked, what broke, and what we kept."),
    ("Decks", "Slides to page through or to show your team."),
]

HUB_ASKS = [
    ("Rolling AI out?", "adoption-plan", "The 13-week plan"),
    ("Proving it paid off?", "ai-impact-metrics", "Measuring the effect"),
    ("Where does your team stand?", "ai-sdlc", "The maturity levels"),
]

TOOLS = [
    ("media/ai-sdlc-guide.pdf", "📘", "The AI SDLC guide, as a PDF",
     "Every material here in one book, each idea once: the process, the harness, specs, review, security, cost, audit, metrics and adoption. Free to pass on."),
    ("https://github.com/personalautomation/SClaude", "🧩", "SClaude",
     "The open-source harness behind all of this: a feature from issue to production on one scripted path, Claude Code doing the work, people deciding at the checkpoints. MIT."),
    ("tools/git-baseline.py", "🐍", "git-baseline.py",
     "Delivery numbers from git history — releases, lead time, change size, reverts — before and after a date, straight into the pilot's table. Read-only, standard library."),
    ("tools/pilot-baseline.html", "🧮", "The pilot's baseline sheet",
     "Fill it in the browser: each number before the pilot, at week 6 and at the end, the change coloured as you type. Loads what git-baseline.py writes."),
    ("tools/pilot-baseline.xlsx", "📊", "pilot-baseline.xlsx",
     "The same sheet for Excel or Google Sheets: the changes worked out by formulas, an invented example, how to use it. Also as CSV."),
]

# A page title is "<tab> — SClaude", 65 characters at most.
TAB_MAX = 55

HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{tab} — SClaude</title>
<meta name="description" content="{description}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:image" content="{image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:image" content="{image}">
<meta property="og:url" content="{url}">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="SClaude">
<meta name="twitter:card" content="summary_large_image">
<link rel="canonical" href="{url}">
<link rel="alternate" type="application/atom+xml" title="SClaude: materials and releases" href="{base}feed.xml">
{extra}<meta name="theme-color" content="#081321">
<script>document.documentElement.classList.add("js")</script>
{ld}<link rel="icon" href="{up}media/brand/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{up}media/brand/apple-touch-icon.png">
<link rel="preload" href="{up}fonts/Inter-normal-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="{up}fonts/InstrumentSerif-normal-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{up}fonts/fonts.css">
<link rel="stylesheet" href="{up}pages.css?v={css}">
</head>
<body class="{theme}">
"""

# The first page button reads "Your transformation" as an invitation; the
# page it opens, and every other link to it, is "Your roadmap" (the user's
# decision, 2026-12-04).
NAV = """<nav class="nav">
  <div class="wrap">
    <a class="brand" aria-label="SClaude" href="{up}./"><img src="{up}media/brand/mark.svg" alt="SClaude" width="34" height="32"><span><b>S</b>Claude</span></a>
    <ul>
      <li><a href="{up}./#problem">Why</a></li>
      <li><a href="{up}./#solves">What it solves</a></li>
      <li><a href="{up}./#path">How it works</a></li>
      <li><a href="{up}./#safety">Safety</a></li>
      <li><a href="{up}./#learning">Metrics</a></li>
    </ul>
    <div class="nav-pages">
      <a class="nav-go go-road" href="{up}roadmap.html"{road} aria-label="Your transformation"><i aria-hidden="true">🧭</i><span>Your transformation</span></a>
      <a class="nav-go go-mat" href="{up}materials.html"{mat} aria-label="Materials"><i aria-hidden="true">📚</i><span>Materials</span></a>
    </div>
    <button class="nav-info" type="button" data-glossary hidden aria-label="AI SDLC in plain words" title="AI SDLC in plain words">i</button>
    <a class="nav-link nav-about" href="{up}media/cv/Ilia_Poliakov_CV.pdf" data-about>Ilia Poliakov</a>
    <a class="nav-link" href="{up}contact.html">Contact</a>
  </div>
</nav>
"""

FOOT = """<footer>
  <div class="wrap">
    <span class="foot-brand"><a class="foot-home" href="{up}./" aria-label="SClaude, the main page"><picture><source srcset="{up}media/brand/mark.svg" media="(prefers-color-scheme: dark)"><img src="{up}media/brand/mark-ink.svg" alt="SClaude" width="26" height="24"></picture></a><span><a class="foot-home" href="{up}./">SClaude</a> · open source under the <a href="https://github.com/personalautomation/SClaude/blob/main/LICENSE">MIT licence</a></span></span>
    <span><a href="{up}./">Main</a> · <a href="{up}roadmap.html">Your roadmap</a> · <a href="{up}materials.html">Materials</a> · <a href="{up}glossary.html">Glossary</a> · <a href="{up}contact.html">Contact</a></span>
    <span class="foot-social"><a href="https://github.com/personalautomation/SClaude">GitHub</a><a href="https://www.linkedin.com/company/sclaude">LinkedIn</a></span>
  </div>
</footer>
<script src="{up}about.js" defer></script>
<script src="{up}glossary.js?v={gl}" defer></script>
<!-- Cloudflare Web Analytics: no cookies, no personal data --><script type="module" src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon='{{"token": "1551c540e6a543ad8bde221e63195df3"}}'></script>
</body>
</html>
"""

# The hub's "new materials by email": sent through Web3Forms like the
# contact form (contact.html explains the key), so a new material can be
# announced to the people who asked.
SUBSCRIBE = """<section class="alt subscribe"><div class="wrap">
<div><p class="kicker">New materials</p><h2>Get the next guide <em>by email</em>.</h2>
<p class="sub">A short note when a new material or template goes up — no more than that. Unsubscribe by replying "stop".</p></div>
<form id="subscribe" novalidate>
<input name="email" type="email" required maxlength="200" placeholder="you@company.com" aria-label="Your email" autocomplete="email">
<div class="trap" aria-hidden="true"><input name="botcheck" tabindex="-1" autocomplete="off"></div>
<button class="btn btn-primary" type="submit">Subscribe</button>
<p class="sub-status" role="status" hidden></p>
</form>
</div></section>
<script>
(function(){
  var KEY='2dd7912f-34b4-4a2e-895e-24174c4f3adc', f=document.getElementById('subscribe'),
      b=f.querySelector('button'), st=f.querySelector('.sub-status');
  // In pieces: Cloudflare hides an address in the page's HTML from harvesters, not one in a script.
  var ADDR='hello'+'@'+'sclaude.dev', MAIL='<a href="mailto:'+ADDR+'">'+ADDR+'</a>';
  // Every message is a constant written here, so it may carry markup (the mail link).
  function say(t,ok){ st.innerHTML=t; st.className='sub-status '+(ok?'ok':'err'); st.hidden=false; }
  f.addEventListener('submit',function(e){
    e.preventDefault();
    var email=f.email.value.trim();
    if(!/^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(email)){ say('Please enter an email address.'); f.email.focus(); return; }
    var d=new FormData();
    [['access_key',KEY],['subject','SClaude site: subscribe to new materials — '+email],['from_name','SClaude site'],
     ['email',email],['message','Please send me new materials.'],['botcheck',f.botcheck.value]].forEach(function(kv){ d.append(kv[0],kv[1]); });
    b.disabled=true;
    fetch('https://api.web3forms.com/submit',{method:'POST',headers:{Accept:'application/json'},body:d})
      .then(function(r){ return r.json().catch(function(){ return {}; }).then(function(j){ return r.ok && j.success; }); })
      .then(function(ok){ if(ok){ f.reset(); say('Thank you — you will hear when the next one is out.',true); } else say('That did not go through. Please try again in a minute, or write to '+MAIL+'.'); })
      .catch(function(){ say('No connection. Please try again, or write to '+MAIL+'.'); })
      .then(function(){ b.disabled=false; });
  });
})();
</script>
"""

HEADER = re.compile(r"\A\s*<!--(\{.*?\})-->\s*", re.S)
H2 = re.compile(r"<h2>(.*?)</h2>", re.S)
FAQ = re.compile(r'<details class="faq">\s*<summary>(.*?)</summary>(.*?)</details>', re.S)
TAGS = re.compile(r"<[^>]+>")


def text_of(fragment):
    return html.unescape(re.sub(r"\s+", " ", TAGS.sub("", fragment))).strip()


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def read_source(path):
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    m = HEADER.match(raw)
    if not m:
        sys.exit(f"{path}: no JSON header comment at the top")
    try:
        meta = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        sys.exit(f"{path}: the header is not JSON: {e}")
    return meta, raw[m.end():].rstrip() + "\n"


def ld_script(*objects):
    return "".join('<script type="application/ld+json">%s</script>\n'
                   % json.dumps(o, ensure_ascii=False).replace("</", "<\\/") for o in objects)


def og_image(url):
    """The page's own share card (site/og.mjs draws them), else the site's."""
    slug = url.rsplit("/", 1)[-1].removesuffix(".html")
    if os.path.exists(os.path.join(DOCS, "media", "og", slug + ".jpg")):
        return f"{BASE}media/og/{slug}.jpg"
    return BASE + "media/og.jpg"


def head(title, description, url, up, ld="", og_type="article", theme="mat", extra="", tab=""):
    if len(description) > 160:  # search results and share cards cut it mid-word
        sys.exit(f"{title}: the description is {len(description)} characters, over 160")
    # the tab's text, shorter than the heading where the heading is long
    return HEAD.format(title=html.escape(title), tab=html.escape(tab or title), description=html.escape(description),
                       url=url, base=BASE, up=up, ld=ld, extra=extra, og_type=og_type, theme=theme, image=og_image(url), css=pilot_sheet.version("pages.css"))


def nav(up, current=""):
    mark = ' aria-current="page"'
    return NAV.format(up=up, road=mark if current == "road" else "",
                      mat=mark if current == "mat" else "")


def length(meta):
    """How long a material is: "7 min read", or its own words ("17 slides",
    "7 min video")."""
    return meta.get("length") or "%d min read" % meta["minutes"]


def shown_date(day):
    return datetime.date.fromisoformat(day).strftime("%-d %b %Y")


# What a card of a material with "star" in its header carries before its name.
# The page says nowhere what it means, by decision: it is there to draw the eye.
STAR = '<i class="star" role="img" aria-label="Recommended" title="Recommended">★</i> '


def card(slug, meta, prefix):
    prefix = prefix.replace("materials/", "releases/") if meta["group"] == RELEASES else prefix
    return ('<a class="mcard" href="%s%s.html"><small>%s · %s · <time datetime="%s">%s</time></small><h3>%s%s</h3><p>%s</p></a>'
            % (prefix, slug, html.escape(meta["group"]), html.escape(length(meta)),
               updated_of(meta), shown_date(updated_of(meta)),
               STAR if meta.get("star") else "",
               html.escape(meta.get("short") or meta["title"]), html.escape(meta["description"])))


def sections(body, used=()):
    """(body, contents): every <h2> given an id from its text, unique on the
    page (`used`, ids taken already), and the table of contents of them."""
    used = set(used)

    def anchor(m):
        ident = base = slugify(text_of(m.group(1))) or "section"
        n = 2
        while ident in used:
            ident, n = f"{base}-{n}", n + 1
        used.add(ident)
        return f'<h2 id="{ident}">{m.group(1)}</h2>'

    body = H2.sub(anchor, body)
    toc = "".join('<li><a href="#%s">%s</a></li>' % (i, html.escape(text_of(t)))
                  for i, t in re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', body, re.S))
    return body, toc


def updated_of(meta):
    return meta.get("updated", UPDATED)


def published_of(meta):
    """A material's first date: what decides whether it is out yet."""
    return meta.get("published", updated_of(meta))


def in_group(materials, name):
    """The slugs of one group of the hub, in their order."""
    return [s for _, s in sorted((m["order"], s) for s, (m, _) in materials.items() if m["group"] == name)]


def faq_ld(pairs):
    """The FAQPage object of a page's (question, answer) fragments, None for none."""
    faqs = [{"@type": "Question", "name": text_of(q), "acceptedAnswer": {"@type": "Answer", "text": text_of(a)}}
            for q, a in pairs]
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": faqs} if faqs else None


def toc_box(toc):
    return '<nav class="toc" aria-label="Contents"><b>Contents</b><ol>%s</ol></nav>\n' % toc if toc else ""


def newyear_decor():
    """The string lights, the snow and the snowdrift of a New Year header."""
    lights = "".join('<path class="wire" d="M%d 4q80 44 160 0"/>' % x for x in range(0, 3840, 160))
    for colour in range(4):  # the bulbs of a colour blink as one
        t = (colour + .5) / 4
        lights += '<g class="bulb c%d">%s</g>' % (colour, "".join(
            '<ellipse cx="%d" cy="%.1f" rx="5" ry="7.5"/>' % (x, 12 + 88 * t * (1 - t))
            for x in range(colour * 40 + 20, 3840, 160)))
    # Spread by fixed steps, not at random: the same page from every build.
    flakes = ""
    for n in range(42):
        seconds = 11 + n * 7 % 10
        flakes += '<i style="--x:%d%%;--y:%d;--s:%dpx;--o:.%d;--t:%ds;--d:-%ds"></i>' % (
            n * 37 % 100, n * 53 % 100, 3 + n % 4, 4 + n % 5, seconds, n * 5 % seconds)
    return ('<div class="ny-snow" aria-hidden="true">%s</div>\n'
            '<div class="ny-lights" aria-hidden="true"><svg viewBox="0 0 3840 46">%s</svg></div>\n'
            '<svg class="ny-drift" viewBox="0 0 1200 44" preserveAspectRatio="none" aria-hidden="true">'
            '<path class="back" d="M0 26Q150 2 330 20T680 14T980 18T1200 8V44H0Z"/>'
            '<path class="front" d="M0 34Q200 12 420 30T820 26T1200 30V44H0Z"/></svg>\n' % (flakes, lights))


# A release whose page is dressed for an occasion: what is laid over its
# material's header, its video's poster, and the stylesheet of its own
# (docs/<theme>.css). site/releases/<tag>.html, where there is one, goes under the video. Its share card is a picture made by hand, docs/media/og/<tag>.jpg.
DRESSED = {
    "v1.13.1": {
        "theme": "newyear", "decor": newyear_decor(), "poster": "media/newyear-2027-poster.webp",
        "lede": "2027 is a prime number. Nothing divides it, and nothing divides a team that loves to argue.",
        "description": "A New Year cartoon about Mister Skip, who steals what a team knows, retold in simple words. "
                       "And two fixes in the code review.",
        "art": "media/newyear-2027.webp", "artSize": [1000, 562],
        "artAlt": "Midnight, 1 January 2027: four developers in Santa hats and a robot cheer beside a conveyor, "
                  "with fireworks in the window.",
    },
}


def article(slug, meta, body, materials, folder="materials"):
    body, toc = sections(body)
    url = f"{BASE}{folder}/{slug}.html"
    alt = ('<link rel="alternate" type="text/markdown" href="%s.md">\n' % slug) if folder == "materials" else ""
    if meta.get("theme"):
        css = meta["theme"] + ".css"
        alt += '<link rel="stylesheet" href="../%s?v=%s">\n' % (css, pilot_sheet.version(css))
    objects = [{"@context": "https://schema.org", "@type": "TechArticle",
                "headline": meta["title"], "description": meta["description"],
                "url": url, "author": AUTHOR, "inLanguage": "en", "image": og_image(url),
                "dateModified": updated_of(meta),
                "datePublished": published_of(meta),
                "isPartOf": {"@type": "WebSite", "name": "SClaude", "url": BASE}},
               {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                   {"@type": "ListItem", "position": 1, "name": "SClaude", "item": BASE},
                   {"@type": "ListItem", "position": 2, "name": "Materials", "item": BASE + "materials.html"},
                   {"@type": "ListItem", "position": 3, "name": meta.get("short") or meta["title"], "item": url}]}]
    faqs = faq_ld(FAQ.findall(body))
    if faqs:
        objects.append(faqs)
    related = [s for s in meta.get("related", []) if s in materials]
    rel = ""
    if related:
        rel = ('<div class="related"><h3>Read next</h3><div class="cards">%s</div></div>'
               % "".join(card(s, materials[s][0], "") for s in related))
    return (head(meta["title"], meta["description"], url, "../", ld_script(*objects), extra=alt,
                 tab=meta.get("tab", ""), theme="mat " + meta["theme"] if meta.get("theme") else "mat")
            + nav("../", "mat")
            # A material may name a picture for its header ("art": a path
            # under docs/, with "artAlt" and "artSize": [width, height]);
            # it stands beside the title, and under it on a narrow screen.
            + '<header class="phero mat%s">%s<div class="wrap">\n' % (
                " has-art" if meta.get("art") else "", meta.get("decor", ""))
            + ('<div class="phero-text">\n' if meta.get("art") else "")
            + '<p class="crumbs"><a href="../materials.html">Materials</a> / %s</p>\n' % html.escape(meta["group"])
            + "<h1>%s</h1>\n" % html.escape(meta["title"])
            + '<p class="lede">%s</p>\n' % meta["lede"]
            + '<p class="meta"><span>%s</span><span>%s</span><span>Ilia Poliakov</span></p>\n'
            % (html.escape(length(meta)), shown_date(updated_of(meta)))
            + ('</div>\n<img class="phero-art" src="../%s" alt="%s" width="%d" height="%d">\n'
               % (html.escape(meta["art"]), html.escape(meta.get("artAlt", "")), *meta["artSize"])
               if meta.get("art") else "")
            + "</div></header>\n"
            + '<div class="wrap article%s">\n%s' % ("" if toc else " no-toc", toc_box(toc))
            + '<main class="prose">\n' + body
            + ('<p class="first-posted">First posted on <a href="%s">LinkedIn →</a></p>\n' % html.escape(meta["linkedin"])
               if meta.get("linkedin") else "")
            + ('<p class="first-posted">The release <a href="%s">on GitHub →</a></p>\n' % html.escape(meta["github"])
               if meta.get("github") else "")
            + '<div class="next">\n<div class="go-box"><h3>Take your team there, step by step</h3>'
            + "<p>A 13-week pilot on one team: a baseline, a harness built around your process, real backlog tasks through the whole cycle, and the numbers before and after.</p>"
            + '<div class="cta"><a class="btn btn-primary" href="../roadmap.html">Your roadmap →</a>'
            + '<a class="btn btn-ghost" href="../contact.html">Talk it through</a></div>'
            + '<p class="go-more">Or start with <a href="../">SClaude — the open-source AI SDLC for Claude Code teams</a>, free under MIT →</p></div>\n'
            + rel + "\n</div>\n</main>\n</div>\n"
            # The address follows the section in view (docs/sections.js).
            + '<script src="../sections.js" defer></script>\n'
            # A deck that loads once the reader moves (docs/deck-frame.js).
            + ('<script src="../deck-frame.js" defer></script>\n' if "data-deck=" in body else "")
            + FOOT.format(up="../", gl=GLOSSARY_VERSION))


def newest(items):
    return sorted(items, key=lambda s: (updated_of(items[s][0]), items[s][0].get("time", ""), s), reverse=True)


def latest(materials, releases):
    """The hub's newest three by date, of which at most one is a release."""
    entries = {s: materials[s] for s in newest(materials)[:3]}
    if releases:
        tag = newest(releases)[0]
        entries[tag] = releases[tag]
    return [(s, entries[s][0]) for s in newest(entries)[:3]]


def hub(materials, releases=None):
    releases = releases or {}
    url = BASE + "materials.html"
    parts = []
    # The newest three (one row), by date, above the groups.
    parts.append('<div><div class="group-head"><h2>Latest</h2><p>The newest materials, notes and decks.</p></div><div class="cards">%s</div></div>'
                 % "".join(card(s, m, "materials/") for s, m in latest(materials, releases)))
    for name, blurb in GROUPS:
        items = in_group(materials, name)
        if not items:
            continue
        parts.append('<div><div class="group-head"><h2>%s</h2><p>%s</p></div><div class="cards">%s</div></div>'
                     % (name, html.escape(blurb),
                        "".join(card(s, materials[s][0], "materials/") for s in items)))
    tools = "".join('<a href="%s"%s><i aria-hidden="true">%s</i><div><b>%s</b><span>%s</span></div></a>'
                    % (href, "" if href.endswith(".html") or href.startswith("http") else " download",
                       icon, name, html.escape(text))
                    for href, icon, name, text in TOOLS)
    ld = ld_script({"@context": "https://schema.org", "@type": "CollectionPage", "name": "Materials — SClaude",
                    "url": url, "hasPart": [{"@type": "TechArticle", "headline": m["title"],
                                             "url": f"{BASE}materials/{s}.html"}
                                            for s, (m, _) in sorted(materials.items())]})
    # Ways in by the question a reader brings; a material not out yet is left out.
    asks = [f'{q} <a href="materials/{slug}.html">{name}</a>.' for q, slug, name in HUB_ASKS if slug in materials]
    return (head("Materials: moving a development team to AI SDLC agents",
                 "Practical guides for engineering leaders: a 13-week adoption plan, harness engineering, specs, AGENTS.md and CLAUDE.md, AI code review, DORA and AI metrics.",
                 url, "", ld, "website")
            + nav("", "mat")
            + '<header class="phero mat hub"><div class="wrap">\n'
            + open(os.path.join(SRC, "hub-art.svg"), encoding="utf-8").read()  # the landed rocket
            + '<span class="eyebrow"><i></i>Materials</span>\n'
            + "<h1>How teams move to agents — <em>written down</em>.</h1>\n"
            + '<p class="lede">What an AI-driven development process is made of, how to bring it into a team without a big bang, and how to tell whether it paid off. <strong>%d guides, notes and decks, and the tools</strong>, free to use and to pass on.</p>\n' % len(materials)
            + ('<p class="lede">%s</p>\n' % " ".join(asks) if asks else "")
            + '<div class="cta"><a class="btn btn-primary" href="materials/adoption-plan.html">Start with the 13-week plan</a>'
            + '<a class="btn btn-ghost" href="media/ai-sdlc-guide.pdf" download>The AI SDLC guide (free PDF)</a>'
            + '<a class="btn btn-ghost" href="roadmap.html#plan">Your roadmap →</a></div>\n'
            + "</div></header>\n"
            + '<section><div class="wrap groups">\n' + "\n".join(parts)
            + '\n<div><div class="group-head"><h2>Tools</h2><p>SClaude itself, and what to run on your own repository — or fill the sheet right here.</p></div><div class="tools">%s</div></div>\n' % tools
            + (('<div><div class="group-head"><h2>%s</h2><p>What each new version of SClaude brings, newest first.</p></div><div class="cards">%s</div>'
                '<p class="all-releases"><a href="%s/releases">Every release on GitHub →</a></p></div>\n')
               % (RELEASES, "".join(card(s, releases[s][0], "releases/") for s in newest(releases)[:6]), REPO)
               if releases else "")
            + "</div></section>\n" + SUBSCRIBE
            + FOOT.format(up="", gl=GLOSSARY_VERSION))


def roadmap():
    meta, body = read_source(os.path.join(SRC, "roadmap.html"))
    url = BASE + "roadmap.html"
    faqs = faq_ld(re.findall(r"<details>\s*<summary>(.*?)</summary>(.*?)</details>", body, re.S))
    objects = [{"@context": "https://schema.org", "@type": "Service", "name": meta["title"],
                "description": meta["description"], "url": url, "provider": AUTHOR,
                "serviceType": "AI software development lifecycle adoption"}]
    if faqs:
        objects.append(faqs)
    return (head(meta["title"], meta["description"], url, "", ld_script(*objects), "website", "road")
            + nav("", "road") + dots(body) + "<main>\n" + body + "</main>\n"
            + '<script src="screens.js" defer></script>\n' + FOOT.format(up="", gl=GLOSSARY_VERSION))


def dots(body):
    """The roadmap read screen by screen, like the landing page: a dot per
    screen on the right (docs/screens.js lights it and puts its id into the
    address). A section is named by its kicker."""
    items = [("top", "Start")]
    for sid, kicker in re.findall(r'<section id="([^"]+)"[^>]*><div class="wrap">\s*<p class="kicker">(.*?)</p>', body):
        items.append((sid, text_of(kicker)))
    if 'id="talk"' in body:
        items.append(("talk", "Let's talk"))
    links = "".join(f'<li><a href="#{i}"><span>{html.escape(t)}</span></a></li>' for i, t in items)
    return f'<ul class="dots" aria-label="Sections">{links}</ul>\n'


# --- the help page: docs/troubleshooting.md for sclaude.dev/help/ ----------------
#
# The guide stays the source, read on GitHub and in the wiki as before; the
# page is it in the site's dress, so a line sclaude prints can end with an
# address a person opens in one click
# (`what to do: https://sclaude.dev/help/#<code>`). An entry
# such a line names opens with `<a id="<code>"></a>` in the guide, which the
# page turns into the paragraph's id; tests/help-links.py checks that every
# code a line names has its entry, and that every entry is named.
GUIDES = "https://github.com/personalautomation/SClaude/blob/main/docs/"
ANCHOR = re.compile(r'\A<a id="([a-z0-9-]+)"></a>')


def md_inline(text):
    """One paragraph of the guide's Markdown: `code`, **bold**, *italic* and
    [links]; a link to a sibling guide goes to it on GitHub."""
    text = text.replace("\\`", "\x00")  # an escaped backtick stays one, in code too
    codes = []

    def keep(m):
        codes.append("<code>%s</code>" % html.escape(m.group(1).replace("\x00", "`"), quote=False))
        return "\x01%d\x01" % (len(codes) - 1)

    text = re.sub(r"`([^`]+)`", keep, text)
    text = html.escape(text.replace("\x00", "`"))

    def link(m):
        href = m.group(2)
        if not re.match(r"https?:|#", href):
            href = GUIDES + href
        return '<a href="%s">%s</a>' % (href, m.group(1))  # escaped with the text

    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<em>\1</em>", text)
    return re.sub(r"\x01(\d+)\x01", lambda m: codes[int(m.group(1))], text)


def md_blocks(source):
    """(title, lede, body html, entries) of a guide — entries maps each
    paragraph's `<a id>` to its Markdown text: `#` the title, the first
    paragraph the lede, `##` the sections, paragraphs and `-` lists below them.
    Nothing else is read: a fence, a table or a nested list comes out as a
    paragraph."""
    title, lede, out, used, headings = "", "", [], {}, set()
    for block in re.split(r"\n\s*\n", source.strip()):
        lines = block.strip().splitlines()
        first = lines[0]
        if first.startswith("# "):
            title = first[2:].strip()
        elif first.startswith("## "):
            heading = md_inline(first[3:].strip())
            headings.add(slugify(text_of(heading)))
            out.append("<h2>%s</h2>" % heading)
        elif first.startswith("- "):
            items = re.split(r"\n- ", "\n" + block.strip())[1:]
            out.append("<ul>%s</ul>" % "".join("<li>%s</li>" % md_inline(" ".join(i.split()))
                                              for i in items))
        else:
            text = " ".join(" ".join(lines).split())
            m = ANCHOR.match(text)
            ident = ""
            if m:
                ident, text = m.group(1), text[m.end():]
                if ident in used:
                    sys.exit(f"docs/troubleshooting.md: the anchor {ident!r} twice")
                used[ident] = text
            if not lede and not out:
                lede = md_inline(text)
                continue
            out.append('<p%s>%s</p>' % (' id="%s" class="entry"' % ident if ident else "", md_inline(text)))
    if used.keys() & headings:  # sections() would rename the section, and its links land on the entry
        sys.exit(f"docs/troubleshooting.md: the anchor {sorted(used.keys() & headings)[0]!r} is a section's id")
    return title, lede, "\n".join(out) + "\n", used


@functools.cache
def help_guide():
    """md_blocks() of docs/troubleshooting.md: the help page and the agents' index."""
    with open(os.path.join(DOCS, "troubleshooting.md"), encoding="utf-8") as f:
        return md_blocks(f.read())


def help_page():
    title, lede, body, anchors = help_guide()
    body, toc = sections(body, anchors)
    url = BASE + "help/"
    description = ("What a line sclaude prints means and what to do about it: the machine, updates, the "
                   "config, the review, QA, Docker and the bot.")
    ld = ld_script({"@context": "https://schema.org", "@type": "TechArticle", "headline": title,
                    "description": description, "url": url, "author": AUTHOR, "inLanguage": "en",
                    "isPartOf": {"@type": "WebSite", "name": "SClaude", "url": BASE}})
    return (head(title, description, url, "../", ld)
            + nav("../")
            + '<header class="phero mat"><div class="wrap">\n'
            + '<p class="crumbs"><a href="../">SClaude</a> / Help</p>\n'
            + "<h1>%s</h1>\n" % html.escape(title)
            + '<p class="lede">%s</p>\n' % lede
            + "</div></header>\n"
            + '<div class="wrap article">\n' + toc_box(toc)
            + '<main class="prose help">\n' + body
            + '<p class="first-posted">The same guide <a href="%stroubleshooting.md">on GitHub →</a>; '
              'missing a message? <a href="https://github.com/personalautomation/SClaude/issues">Open an issue</a>.</p>\n' % GUIDES
            + "</main>\n</div>\n"
            + FOOT.format(up="../", gl=GLOSSARY_VERSION))


def team():
    """docs/team.html. Only a direct link leads to it, by the user's decision
    (2026-12-14): no page, sitemap or llms.txt names it, and it is noindex."""
    data = team_page.load(os.path.join(SRC, "team.json"))
    url = BASE + "team.html"

    ld = ld_script({"@context": "https://schema.org", "@type": "AboutPage", "name": data["title"], "url": url,
                    "mainEntity": {"@type": "Organization", "name": "SClaude", "url": BASE, "employee": [
                        {"@type": "Person", "name": p["name"], "jobTitle": p["role"], "url": p["linkedin"]}
                        for p in data["people"]]}})
    return (head(data["title"], data["description"], url, "", ld, "website", "team",
                 extra='<meta name="robots" content="noindex">\n<link rel="stylesheet" href="team.css?v=%s">\n' % pilot_sheet.version("team.css"))
            + nav("") + team_page.body(data)
            + '<script src="team.js?v=%s" defer></script>\n' % pilot_sheet.version("team.js")
            + '<script src="sections.js?v=%s" defer></script>\n' % pilot_sheet.version("sections.js") + FOOT.format(up="", gl=GLOSSARY_VERSION))


def sitemap(materials, releases=None):
    releases = releases or {}
    rows = [("", "weekly", "1.0"), ("roadmap.html", "monthly", "0.9"), ("materials.html", "weekly", "0.8")]
    rows += [(f"materials/{s}.html", "monthly", "0.7") for s in sorted(materials)]
    rows += [(f"releases/{s}.html", None, "0.5") for s in newest(releases)]
    rows += [("glossary.html", "monthly", "0.6")]
    # Google reads only lastmod: a material's date, and the hub's newest.
    when = {f"materials/{s}.html": updated_of(materials[s][0]) for s in materials}
    when.update({f"releases/{s}.html": releases[s][0]["updated"] for s in releases})
    when["materials.html"] = max(when.values())
    rows += [("tools/pilot-baseline.html", "monthly", "0.6"), ("help/", "monthly", "0.5")]
    rows += [("presentations/vibe_coding_story.html", None, "0.7"),
             ("presentations/sclaude_in_details.html", None, "0.7"),
             ("presentations/sclaude_instruments.html", None, "0.7"),
             ("presentations/bpmn_diagrams.html", None, "0.5"),
             ("contact.html", None, "0.4")]
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, freq, prio in rows:
        f = f"<changefreq>{freq}</changefreq>" if freq else ""
        m = f"<lastmod>{when[path]}</lastmod>" if path in when else ""
        lines.append(f"  <url><loc>{BASE}{path}</loc>{m}{f}<priority>{prio}</priority></url>")
    return "\n".join(lines + ["</urlset>", ""])


def llms_txt(materials, releases=None):
    """llms.txt (llmstxt.org): what the site is and its pages, for AI search."""
    lines = ["# SClaude", "",
             "> An open-source AI SDLC for teams on Claude Code: one fixed path from issue"
             " to production (spec, code, review, QA, deploy), with guardrails, metrics and"
             " retrospectives. MIT license.", "",
             f"- [Main page]({BASE}): what SClaude solves, how it works, safety, metrics",
             f"- [Your roadmap]({BASE}roadmap.html): moving a team to AI agents",
             f"- [Glossary]({BASE}glossary.html): the terms of an AI SDLC in plain words",
             f"- [Safety]({BASE}#safety): each feature in its own tree and dev server, with a database of its own where the product runs one locally; per-step"
             " permissions and keys through a broker; hooks refuse forbidden commands; steps close on evidence",
             f"- [Privacy]({BASE}#privacy): no telemetry; the work goes to the team's own services"
             " (Anthropic, GitHub, the deploy target, its Telegram bot); from the public SClaude repository it takes"
             f" updates, and sends back to it only the fixes it is set to send; the full account is {REPO}/blob/main/docs/privacy.md",
             f"- [Source code]({REPO})",
             f"- [Full text of the materials]({BASE}llms-full.txt); each material also as Markdown, its address ending in .md",
             f"- [MCP server]({BASE}mcp): search and read these materials and sclaude's help from an agent"
             f" (Streamable HTTP; tools search, fetch, list_materials, ask); its card is {BASE}mcp/server-card",
             f"- [Ask in plain words]({BASE}ask): NLWeb; any page comes as Markdown when asked for with"
             " Accept: text/markdown", ""]
    for name, _ in GROUPS:
        items = in_group(materials, name)
        if items:
            lines += [f"## {name}", ""]
            lines += [f"- [{materials[s][0]['title']}]({BASE}materials/{s}.html): {materials[s][0]['description']}"
                      for s in items]
            lines.append("")
    if releases:
        lines += [f"## {RELEASES}", ""]
        lines += [f"- [{releases[s][0]['title']}]({BASE}releases/{s}.html): {releases[s][0]['description']}"
                  for s in newest(releases)[:10]]
        lines.append("")
    return "\n".join(lines)


def md_link(href):
    if re.match(r"[a-z]+:|#", href):
        return href
    if href.startswith("../"):
        return BASE + href[3:]
    return BASE + "materials/" + href


def material_md(slug, meta, body):
    """docs/materials/<slug>.md: the material as Markdown, for AI search."""
    return (f"# {meta['title']}\n\n{BASE}materials/{slug}.html · updated {meta.get('updated', UPDATED)}\n\n"
            f"{text_of(meta['lede'])}\n\n" + md_out.markdown(body, md_link))


def llms_full(materials, mds):
    """llms-full.txt: every material's text in one file."""
    parts = ["# SClaude: the full text of the materials\n\nAn open-source AI SDLC for teams on Claude Code. "
             f"The index is {BASE}llms.txt.\n"]
    for name, _ in GROUPS:
        parts += [mds[s] for s in in_group(materials, name)]
    return "\n---\n\n".join(parts)


def agents_index(materials, mds):
    """docs/agents/index.json: what the agents' endpoints (site/agents/worker.js)
    search and hand out — every material with its Markdown, and every entry of
    the help guide that has an address."""
    items = []
    for name, _ in GROUPS:
        for s in in_group(materials, name):
            m = materials[s][0]
            items.append({"id": s, "title": m["title"], "description": m["description"], "group": name,
                          "url": f"{BASE}materials/{s}.html", "markdown": f"{BASE}materials/{s}.md",
                          "published": published_of(m), "updated": updated_of(m),
                          "text": mds[s]})
    entries = help_guide()[3]
    help_items = [{"id": f"help:{code}", "code": code, "title": f"Help: {code}", "url": f"{BASE}help/#{code}",
                   "description": re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"\*\*|`|\*", "", text.replace("\\`", "`")))[:200],
                   "text": text}
                  for code, text in entries.items()]
    data = {"site": BASE, "name": "SClaude",
            "description": "An open-source AI SDLC for teams on Claude Code: materials on bringing AI agents "
                           "into development, and the help for the messages sclaude prints.",
            "materials": items, "help": help_items}
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def feed(materials, releases=None):
    """feed.xml: an Atom feed of the newest materials and releases."""
    items = [(updated_of(m), f"{BASE}materials/{s}.html", m) for s, (m, _) in materials.items()]
    items += [(m["updated"], f"{BASE}releases/{s}.html", m) for s, (m, _) in (releases or {}).items()]
    items.sort(key=lambda i: (i[0], i[1]), reverse=True)
    items = items[:30]
    esc = lambda t: html.escape(t, quote=False)  # noqa: E731
    out = ['<?xml version="1.0" encoding="utf-8"?>',
           '<feed xmlns="http://www.w3.org/2005/Atom">',
           "  <title>SClaude: materials and releases</title>",
           f'  <link href="{BASE}materials.html"/>',
           f'  <link rel="self" href="{BASE}feed.xml"/>',
           f"  <id>{BASE}</id>",
           f"  <updated>{items[0][0]}T00:00:00Z</updated>",
           "  <author><name>Ilia Poliakov</name></author>"]
    for day, url, m in items:
        out += ["  <entry>", f"    <title>{esc(m['title'])}</title>", f'    <link href="{url}"/>',
                f"    <id>{url}</id>", f"    <updated>{day}T00:00:00Z</updated>",
                f"    <summary>{esc(m['description'])}</summary>", f"    <category term=\"{esc(m['group'])}\"/>",
                "  </entry>"]
    return "\n".join(out + ["</feed>", ""])


TERM = r'<dt id="term-([^"]+)" data-match="([^"]+)">(.*?)</dt>\s*<dd>(.*?)</dd>'


def glossary_source():
    with open(os.path.join(SRC, "glossary.html"), encoding="utf-8") as f:
        return re.sub(r"<!--.*?-->", "", f.read(), flags=re.S)


def glossary_terms():
    return [(i, name, dd) for i, _, name, dd in re.findall(TERM, glossary_source(), re.S)]


def glossary_page():
    """docs/glossary.html: the glossary's terms as a page, for search; on
    other pages they live in the i panel, which only a script shows."""
    terms = glossary_terms()
    url = BASE + "glossary.html"
    description = "The terms of an AI-driven development process in plain words: AI SDLC, harness, spec, AGENTS.md, quality gates, DORA metrics and more."
    ld = ld_script({"@context": "https://schema.org", "@type": "DefinedTermSet", "name": "SClaude glossary",
                    "url": url, "hasDefinedTerm": [
                        {"@type": "DefinedTerm", "name": text_of(name), "description": text_of(dd),
                         "url": f"{url}#term-{ident}"} for ident, name, dd in terms]})
    body = "".join('<h2 id="term-%s">%s</h2>\n<p>%s</p>\n' % (ident, name, dd.strip()) for ident, name, dd in terms)
    used = {f"term-{ident}" for ident, _, _ in terms}
    body, toc = sections(body, used)
    return (head("Glossary: an AI SDLC in plain words", description, url, "", ld, "website")
            + nav("")
            + '<header class="phero mat"><div class="wrap">\n'
            + '<p class="crumbs"><a href="./">SClaude</a> / Glossary</p>\n'
            + "<h1>Glossary</h1>\n"
            + '<p class="lede">The terms of an AI-driven development process, in plain words.</p>\n'
            + "</div></header>\n"
            + '<div class="wrap article">\n' + toc_box(toc)
            + '<main class="prose">\n' + body + "</main>\n</div>\n"
            + FOOT.format(up="", gl=GLOSSARY_VERSION))


def cut(text, limit=160):
    if len(text) <= limit:
        return text
    return text[:limit - 1].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"


# A video attached to a release is its address alone on a line.
VIDEO = re.compile(r"<p>(https://github\.com/user-attachments/assets/[\w-]+)</p>")


def read_releases(path):
    """{tag: (meta, body)} from the JSON GitHub's releases API answers."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    out = {}
    for r in data:
        if r.get("draft") or r.get("prerelease"):
            continue
        tag, day = r["tag_name"], r["published_at"][:10]
        name = (r.get("name") or "").strip()
        if not name or name == tag:
            name = "a new version"
        notes = (r.get("body") or "").replace("\r\n", "\n").strip()
        notes = re.sub(r"(?m)^(?!- )(.+)\n(?=- )", r"\1\n\n", notes)  # a list right under a line
        # A quoted first paragraph (`> `, an editor's note such as "Updated: …") is set
        # apart as a note, and the lede is the first paragraph of the notes proper.
        paras = re.split(r"\n\s*\n", notes)
        quoted = paras[:1] if paras[0].lstrip().startswith(">") else []  # a leading one only: later `>` quote output
        notes = "\n\n".join(paras[len(quoted):])
        asides = "".join('<aside class="note"><p>%s</p></aside>\n'
                         % md_inline(" ".join(re.sub(r"(?m)^\s*>\s?", "", p).split())) for p in quoted)
        _, lede, body, _ = md_blocks(notes) if notes else ("", "", "", set())
        dress = DRESSED.get(tag, {})
        if dress and lede:  # the dress has its own, so the notes' opening paragraph stays in the text
            body = f"<p>{lede}</p>\n{body}"
        body = asides + body
        body = VIDEO.sub(r'<figure><video controls preload="none" playsinline width="1280" height="720" src="\1"></video></figure>', body)
        if dress:
            lede = html.escape(dress["lede"])
            body = body.replace("<video controls", '<video controls poster="../%s"' % dress["poster"], 1)
        lede = lede or html.escape(name)
        words = len(text_of(lede + body).split())
        under = os.path.join(SRC, "releases", tag + ".html")
        if os.path.exists(under):  # folded, so not in the reading time
            with open(under, encoding="utf-8") as f:
                body = body.replace("</figure>", "</figure>\n" + re.sub(r"<!--.*?-->\s*", "", f.read(), flags=re.S), 1)
        # The tab, under the page's " — SClaude", is the version and the name cut to
        # TAB_MAX: a release is named after its first commit, often a long line.
        out[tag] = ({**dress, "title": f"SClaude {tag}: {name}", "short": f"{tag}: {name}",
                     "tab": cut(f"{tag}: {name}", TAB_MAX),
                     "description": cut(dress.get("description") or text_of(lede)), "group": RELEASES, "order": 0,
                     "minutes": max(1, round(words / 200)), "lede": lede,
                     "updated": day, "published": day, "time": r["published_at"], "github": r["html_url"]}, body)
    return out


def scheduled(materials, today):
    """The materials out by `today`, and the bodies' links to the rest unwrapped.

    A material whose `published` lies ahead is a scheduled one: no page, card,
    sitemap, feed or llms entry until its day, and a link to it from another
    material stays its text. The deploy runs every morning, so it goes out by
    itself on the day."""
    later = {s for s, (m, _) in materials.items() if published_of(m) > today}
    if not later:
        return materials
    link = re.compile(r'<a\b[^>]*\bhref="(?:%s)\.(?:html|md)(?:#[^"]*)?"[^>]*>(.*?)</a>'
                      % "|".join(map(re.escape, sorted(later))), re.S)
    return {s: (m, link.sub(r"\1", b)) for s, (m, b) in materials.items() if s not in later}


def check_day(materials):
    """The day the committed pages were built for: the newest `published` of
    a material whose page is there. --check builds for that day, so a material
    going out on its own date does not leave the check red until somebody
    rebuilds; the deploy builds for the real day. Never later than today: a
    page committed before its date would otherwise approve itself."""
    built = os.path.join(DOCS, "materials")
    have = {n[:-5] for n in os.listdir(built) if n.endswith(".html")} if os.path.isdir(built) else set()
    days = [published_of(m) for s, (m, _) in materials.items() if s in have]
    return min(max(days) if days else UPDATED, datetime.date.today().isoformat())


def sources():
    folder = os.path.join(SRC, "materials")
    return {name[:-5]: read_source(os.path.join(folder, name))
            for name in sorted(os.listdir(folder)) if name.endswith(".html")}


def outputs(releases=None, today=None):
    global GLOSSARY_VERSION
    releases = releases or {}
    GLOSSARY_VERSION = pilot_sheet.short_hash(glossary().encode("utf-8"))
    materials = sources()
    for slug, (meta, _) in materials.items():
        missing = {"title", "description", "group", "order", "minutes", "lede"} - set(meta)
        if missing:
            sys.exit(f"site/materials/{slug}.html: the header lacks {', '.join(sorted(missing))}")
        tab = meta.get("tab") or meta["title"]
        if len(tab) > TAB_MAX:  # search results cut a longer title, and Bing warns of it
            sys.exit(f"site/materials/{slug}.html: the title is {len(tab)} characters in the tab, "
                     f"over {TAB_MAX}; give the header a shorter \"tab\"")
        if meta["group"] not in dict(GROUPS):
            sys.exit(f"site/materials/{slug}.html: group {meta['group']!r} is none of {', '.join(dict(GROUPS))}")
    if today == "check":
        today = check_day(materials)
    materials = scheduled(materials, today or datetime.date.today().isoformat())
    out = {os.path.join(DOCS, "materials", f"{s}.html"): article(s, m, b, materials)
           for s, (m, b) in materials.items()}
    for s, (m, b) in materials.items():
        out[os.path.join(DOCS, "materials", f"{s}.md")] = material_md(s, m, b)
    for s, (m, b) in releases.items():
        out[os.path.join(DOCS, "releases", f"{s}.html")] = article(s, m, b, materials, "releases")
    out[os.path.join(DOCS, "materials.html")] = hub(materials, releases)
    out[os.path.join(DOCS, "roadmap.html")] = roadmap()
    out[os.path.join(DOCS, "team.html")] = team()
    out[os.path.join(DOCS, "sitemap.xml")] = sitemap(materials, releases)
    out[os.path.join(DOCS, "llms.txt")] = llms_txt(materials, releases)
    mds = {s: out[os.path.join(DOCS, "materials", f"{s}.md")] for s in materials}
    out[os.path.join(DOCS, "llms-full.txt")] = llms_full(materials, mds)
    out[os.path.join(DOCS, "agents", "index.json")] = agents_index(materials, mds)
    out[os.path.join(DOCS, "feed.xml")] = feed(materials, releases)
    out[os.path.join(DOCS, "glossary.html")] = glossary_page()
    out[os.path.join(DOCS, "glossary.js")] = glossary()
    out[os.path.join(DOCS, "help", "index.html")] = help_page()
    out[os.path.join(DOCS, "schema", "config.json")] = config_schema.text()
    tools = os.path.join(DOCS, "tools")
    out[os.path.join(tools, "pilot-baseline.csv")] = pilot_sheet.csv_text()
    out[os.path.join(tools, "pilot-baseline.xlsx")] = pilot_sheet.xlsx_bytes()
    out[os.path.join(tools, "pilot-baseline.html")] = sheet_page()
    # The hand-written pages load the glossary by its version too, or a
    # browser keeps showing the copy it cached; only that address changes.
    for page in ("index.html", "contact.html"):
        path = os.path.join(DOCS, page)
        with open(path, encoding="utf-8") as f:
            out[path] = re.sub(r'src="glossary\.js(\?v=[0-9a-f]+)?"', 'src="glossary.js?v=%s"' % GLOSSARY_VERSION, f.read())
        if releases:  # the footer names the newest release
            tag = newest(releases)[0]
            out[path] = re.sub(r'releases/tag/v[\d.]+">v[\d.]+ release', f'releases/tag/{tag}">{tag} release', out[path])
    return out


@functools.cache
def glossary():
    """docs/glossary.js: site/glossary.js with site/glossary.html's panel and
    terms put in at its /*GLOSSARY*/ marker."""
    text = glossary_source()
    panel = re.search(r"<div data-panel>\n(.*?)\n</div>", text, re.S).group(1)
    toc = [[i, text_of(t)] for i, t in re.findall(r'<h3 id="([^"]+)">(.*?)</h3>', panel)]
    terms = []
    for ident, match, name, dd in re.findall(TERM, text, re.S):
        links = re.findall(r'<a href="([^"]+)">(.*?)</a>', dd)
        href, title = links[-1] if links else ("", "")
        terms.append({"id": ident, "match": html.unescape(match), "name": name, "html": dd.strip(),
                      "href": href, "title": text_of(title)})
    if len(terms) != text.count("<dt "):
        sys.exit("site/glossary.html: a term is not written as <dt id=\"term-…\" data-match=\"…\">…</dt><dd>…</dd>")
    with open(os.path.join(SRC, "glossary.js"), encoding="utf-8") as f:
        code = f.read()
    data = json.dumps({"panel": panel, "toc": toc, "terms": terms}, ensure_ascii=False)
    return code.replace("/*GLOSSARY*/null", data)


def sheet_page():
    url = BASE + "tools/pilot-baseline.html"
    description = ("The baseline sheet for an AI agents pilot, in the browser: each number before, at week 6 "
                   "and at the end, the change worked out as you type. Nothing leaves it.")
    ld = ld_script({"@context": "https://schema.org", "@type": "WebApplication", "name": "The pilot's baseline sheet",
                    "description": description, "url": url, "applicationCategory": "BusinessApplication",
                    "operatingSystem": "Any", "offers": {"@type": "Offer", "price": "0"}, "author": AUTHOR})
    return (head("The pilot's baseline sheet", description, url, "../", ld, "website")
            + nav("../", "mat") + pilot_sheet.page_body() + FOOT.format(up="../", gl=GLOSSARY_VERSION))


def main():
    args = sys.argv[1:]
    if "--published-today" in args:
        today = datetime.date.today().isoformat()
        for slug, (meta, _) in sources().items():
            if published_of(meta) == today:
                print(f"{BASE}materials/{slug}.html")
        return
    check = "--check" in args
    releases = read_releases(args[args.index("--releases") + 1]) if "--releases" in args else None
    # --preview builds the scheduled materials too, to read them locally;
    # a plain build before the commit takes them out again.
    out = outputs(releases, "check" if check else "9999-12-31" if "--preview" in args else None)
    stale = []
    for path, text in out.items():
        data = text if isinstance(text, bytes) else text.encode("utf-8")
        try:
            with open(path, "rb") as f:
                same = f.read() == data
        except FileNotFoundError:
            same = False
        if same:
            continue
        stale.append(os.path.relpath(path, ROOT))
        if not check:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
    built = os.path.join(DOCS, "materials")
    extra = sorted({n for n in os.listdir(built) if n.endswith((".html", ".md"))}
                   - {os.path.basename(p) for p in out if os.path.dirname(p) == built}) if os.path.isdir(built) else []
    if check:
        if stale or extra:
            for p in stale:
                print(f"stale: {p} — run python3 site/build.py")
            for p in extra:
                print(f"not built (no source, or scheduled later): docs/materials/{p}")
            return 1
        return 0
    for p in stale:
        print(f"wrote {p}")
    for p in extra:  # every page and twin there is built: one left over is gone, or not out yet
        os.remove(os.path.join(built, p))
        print(f"removed docs/materials/{p} (no source, or scheduled later)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
