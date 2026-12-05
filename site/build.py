#!/usr/bin/env python3
"""Build the site's pages beside the landing page.

    python3 site/build.py           write docs/roadmap.html, docs/materials.html,
                                    docs/materials/<slug>.html, docs/sitemap.xml and
                                    the pilot's sheet in docs/tools/ (pilot_sheet.py)
    python3 site/build.py --check   write nothing; exit 1 when a built file is
                                    not what the sources write (tests/site.py)

`docs/schema/config.json` — the schema a product's .sclaude/config.json names in
"$schema" — is what sclaude/lib/core/config_schema.py writes.

`docs/help/index.html` — sclaude.dev/help/, which lines sclaude prints link to
by an entry's anchor — is built from the guide `docs/troubleshooting.md` (help_page()).

The sources are `site/roadmap.html` and `site/materials/<slug>.html`, each an
HTML comment holding a JSON header followed by the body; site/README.md spells
the format out. index.html and contact.html are written by hand and carry the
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
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sclaude", "lib", "core"))
import config_schema  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "site")
DOCS = os.path.join(ROOT, "docs")
BASE = "https://sclaude.dev/"
GLOSSARY_VERSION = ""  # set by outputs(): a hash of docs/glossary.js for its address
UPDATED = "2026-12-03"  # a material's date when its header names none
AUTHOR = {"@type": "Person", "name": "Ilia Poliakov",
          "url": "https://www.linkedin.com/in/poliakovilia/"}

GROUPS = [
    ("Adoption", "How to bring agents into a team: the plan, the pilot, the templates."),
    ("Approach", "The ideas an AI-driven development process is built on."),
    ("Practices", "Files, rules and checks to put into a repository this week."),
    ("Metrics", "How to tell whether it worked: speed, stability, cost."),
    ("Notes", "Short pieces from practice: what worked, what broke, and what we kept."),
    ("Decks", "Slides and the process map, to page through or to show your team."),
]

TOOLS = [
    ("https://github.com/personalautomation/SClaude", "🧩", "SClaude",
     "The open-source harness behind all of this: a feature from issue to production on one scripted path, Claude Code doing the work, people deciding at the checkpoints. MIT."),
    ("tools/git-baseline.py", "🐍", "git-baseline.py",
     "Delivery numbers from git history — releases, lead time, change size, reverts — before and after a date, straight into the pilot's table. Read-only, standard library."),
    ("tools/pilot-baseline.html", "🧮", "The pilot's baseline sheet",
     "Fill it in the browser: each number before the pilot, at week 6 and at the end, the change coloured as you type. Loads what git-baseline.py writes."),
    ("tools/pilot-baseline.xlsx", "📊", "pilot-baseline.xlsx",
     "The same sheet for Excel or Google Sheets: the changes worked out by formulas, an invented example, how to use it. Also as CSV."),
]

HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} — SClaude</title>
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
<meta name="theme-color" content="#081321">
<script>document.documentElement.classList.add("js")</script>
{ld}<link rel="icon" href="{up}media/brand/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{up}media/brand/apple-touch-icon.png">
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
    <a class="brand" href="{up}./"><img src="{up}media/brand/mark.svg" alt="" width="34" height="32"><span><b>S</b>Claude</span></a>
    <ul>
      <li><a href="{up}./#problem">Why</a></li>
      <li><a href="{up}./#solves">What it solves</a></li>
      <li><a href="{up}./#path">How it works</a></li>
      <li><a href="{up}./#safety">Safety</a></li>
      <li><a href="{up}./#learning">Metrics</a></li>
    </ul>
    <div class="nav-pages">
      <a class="nav-go go-road" href="{up}roadmap.html"{road}><i aria-hidden="true">🧭</i><span>Your transformation</span></a>
      <a class="nav-go go-mat" href="{up}materials.html"{mat}><i aria-hidden="true">📚</i><span>Materials</span></a>
    </div>
    <button class="nav-info" type="button" data-glossary hidden aria-label="AI SDLC in plain words" title="AI SDLC in plain words">i</button>
    <a class="nav-link nav-about" href="{up}media/cv/Ilia_Poliakov_CV.pdf" data-about>Ilia Poliakov</a>
    <a class="nav-link" href="{up}contact.html">Contact</a>
  </div>
</nav>
"""

FOOT = """<footer>
  <div class="wrap">
    <span class="foot-brand"><a class="foot-home" href="{up}./" aria-label="SClaude, the main page"><picture><source srcset="{up}media/brand/mark.svg" media="(prefers-color-scheme: dark)"><img src="{up}media/brand/mark-ink.svg" alt="" width="26" height="24"></picture></a><span><a class="foot-home" href="{up}./">SClaude</a> · open source under the <a href="https://github.com/personalautomation/SClaude/blob/main/LICENSE">MIT licence</a></span></span>
    <span><a href="{up}./">Main</a> · <a href="{up}roadmap.html">Your roadmap</a> · <a href="{up}materials.html">Materials</a> · <a href="{up}contact.html">Contact</a></span>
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
  var MAIL='<a href="mailto:hello@sclaude.dev">hello@sclaude.dev</a>';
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
                   % json.dumps(o, ensure_ascii=False) for o in objects)


@functools.cache
def css_version():
    with open(os.path.join(DOCS, "pages.css"), "rb") as f:
        return pilot_sheet.short_hash(f.read())


def og_image(url):
    """The page's own share card (site/og.mjs draws them), else the site's."""
    slug = url.rsplit("/", 1)[-1].removesuffix(".html")
    if os.path.exists(os.path.join(DOCS, "media", "og", slug + ".jpg")):
        return f"{BASE}media/og/{slug}.jpg"
    return BASE + "media/og.jpg"


def head(title, description, url, up, ld="", og_type="article", theme="mat"):
    if len(description) > 160:  # search results and share cards cut it mid-word
        sys.exit(f"{title}: the description is {len(description)} characters, over 160")
    return HEAD.format(title=html.escape(title), description=html.escape(description),
                       url=url, base=BASE, up=up, ld=ld, og_type=og_type, theme=theme, image=og_image(url), css=css_version())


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


def card(slug, meta, prefix):
    return ('<a class="mcard" href="%s%s.html"><small>%s · %s · <time datetime="%s">%s</time></small><h3>%s</h3><p>%s</p></a>'
            % (prefix, slug, html.escape(meta["group"]), html.escape(length(meta)),
               meta.get("updated", UPDATED), shown_date(meta.get("updated", UPDATED)),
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


def article(slug, meta, body, materials):
    body, toc = sections(body)
    url = f"{BASE}materials/{slug}.html"
    faqs = [{"@type": "Question", "name": text_of(q),
             "acceptedAnswer": {"@type": "Answer", "text": text_of(a)}}
            for q, a in FAQ.findall(body)]
    objects = [{"@context": "https://schema.org", "@type": "TechArticle",
                "headline": meta["title"], "description": meta["description"],
                "url": url, "author": AUTHOR, "inLanguage": "en",
                "dateModified": meta.get("updated", UPDATED),
                "isPartOf": {"@type": "WebSite", "name": "SClaude", "url": BASE}},
               {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                   {"@type": "ListItem", "position": 1, "name": "SClaude", "item": BASE},
                   {"@type": "ListItem", "position": 2, "name": "Materials", "item": BASE + "materials.html"},
                   {"@type": "ListItem", "position": 3, "name": meta.get("short") or meta["title"], "item": url}]}]
    if faqs:
        objects.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": faqs})
    related = [s for s in meta.get("related", []) if s in materials]
    rel = ""
    if related:
        rel = ('<div class="related"><h3>Read next</h3><div class="cards">%s</div></div>'
               % "".join(card(s, materials[s][0], "") for s in related))
    return (head(meta["title"], meta["description"], url, "../", ld_script(*objects))
            + nav("../", "mat")
            + '<header class="phero mat"><div class="wrap">\n'
            + '<p class="crumbs"><a href="../materials.html">Materials</a> / %s</p>\n' % html.escape(meta["group"])
            + "<h1>%s</h1>\n" % html.escape(meta["title"])
            + '<p class="lede">%s</p>\n' % meta["lede"]
            + '<p class="meta"><span>%s</span><span>%s</span><span>Ilia Poliakov</span></p>\n'
            % (html.escape(length(meta)), shown_date(meta.get("updated", UPDATED)))
            + "</div></header>\n"
            + '<div class="wrap article">\n<nav class="toc" aria-label="Contents"><b>Contents</b><ol>%s</ol></nav>\n' % toc
            + '<main class="prose">\n' + body
            + ('<p class="first-posted">First posted on <a href="%s">LinkedIn →</a></p>\n' % html.escape(meta["linkedin"])
               if meta.get("linkedin") else "")
            + '<div class="next">\n<div class="go-box"><h3>Take your team there, step by step</h3>'
            + "<p>A 13-week pilot on one team: a baseline, a harness built around your process, real backlog tasks through the whole cycle, and the numbers before and after.</p>"
            + '<div class="cta"><a class="btn btn-primary" href="../roadmap.html">Your roadmap →</a>'
            + '<a class="btn btn-ghost" href="../contact.html">Talk it through</a></div></div>\n'
            + rel + "\n</div>\n</main>\n</div>\n"
            + FOOT.format(up="../", gl=GLOSSARY_VERSION))


def hub(materials):
    url = BASE + "materials.html"
    parts = []
    # The newest three (one row), by date, above the groups.
    latest = sorted(materials, key=lambda s: (materials[s][0].get("updated", UPDATED), s), reverse=True)[:3]
    parts.append('<div><div class="group-head"><h2>Latest</h2><p>The newest materials, notes and decks.</p></div><div class="cards">%s</div></div>'
                 % "".join(card(s, materials[s][0], "materials/") for s in latest))
    for name, blurb in GROUPS:
        items = sorted(((m["order"], s) for s, (m, _) in materials.items() if m["group"] == name))
        if not items:
            continue
        parts.append('<div><div class="group-head"><h2>%s</h2><p>%s</p></div><div class="cards">%s</div></div>'
                     % (name, html.escape(blurb),
                        "".join(card(s, materials[s][0], "materials/") for _, s in items)))
    tools = "".join('<a href="%s"%s><i aria-hidden="true">%s</i><div><b>%s</b><span>%s</span></div></a>'
                    % (href, "" if href.endswith(".html") or href.startswith("http") else " download",
                       icon, name, html.escape(text))
                    for href, icon, name, text in TOOLS)
    ld = ld_script({"@context": "https://schema.org", "@type": "CollectionPage", "name": "Materials — SClaude",
                    "url": url, "hasPart": [{"@type": "TechArticle", "headline": m["title"],
                                             "url": f"{BASE}materials/{s}.html"}
                                            for s, (m, _) in sorted(materials.items())]})
    return (head("Materials: moving a development team to AI agents",
                 "Practical guides for engineering leaders: a 13-week adoption plan, harness engineering, specs, AGENTS.md and CLAUDE.md, AI code review, DORA and AI metrics.",
                 url, "", ld, "website")
            + nav("", "mat")
            + '<header class="phero mat hub"><div class="wrap">\n'
            + open(os.path.join(SRC, "hub-art.svg"), encoding="utf-8").read()  # the landed rocket
            + '<span class="eyebrow"><i></i>Materials</span>\n'
            + "<h1>How teams move to agents — <em>written down</em>.</h1>\n"
            + '<p class="lede">What an AI-driven development process is made of, how to bring it into a team without a big bang, and how to tell whether it paid off. <strong>%d guides, notes and decks, and the tools</strong>, free to use and to pass on.</p>\n' % len(materials)
            + '<div class="cta"><a class="btn btn-primary" href="materials/adoption-plan.html">Start with the 13-week plan</a>'
            + '<a class="btn btn-ghost" href="roadmap.html#plan">Your roadmap →</a></div>\n'
            + "</div></header>\n"
            + '<section><div class="wrap groups">\n' + "\n".join(parts)
            + '\n<div><div class="group-head"><h2>Tools</h2><p>SClaude itself, and what to run on your own repository — or fill the sheet right here.</p></div><div class="tools">%s</div></div>\n' % tools
            + "</div></section>\n" + SUBSCRIBE
            + FOOT.format(up="", gl=GLOSSARY_VERSION))


def roadmap():
    meta, body = read_source(os.path.join(SRC, "roadmap.html"))
    url = BASE + "roadmap.html"
    faqs = [{"@type": "Question", "name": text_of(q),
             "acceptedAnswer": {"@type": "Answer", "text": text_of(a)}}
            for q, a in re.findall(r"<details>\s*<summary>(.*?)</summary>(.*?)</details>", body, re.S)]
    objects = [{"@context": "https://schema.org", "@type": "Service", "name": meta["title"],
                "description": meta["description"], "url": url, "provider": AUTHOR,
                "serviceType": "AI software development lifecycle adoption"}]
    if faqs:
        objects.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": faqs})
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
    """(title, lede, body html, anchors) of a guide: `#` the title, the first
    paragraph the lede, `##` the sections, paragraphs and `-` lists below them.
    Nothing else is read: a fence, a table or a nested list comes out as a
    paragraph."""
    title, lede, out, used, headings = "", "", [], set(), set()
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
                used.add(ident)
            if not lede and not out:
                lede = md_inline(text)
                continue
            out.append('<p%s>%s</p>' % (' id="%s" class="entry"' % ident if ident else "", md_inline(text)))
    if used & headings:  # sections() would rename the section, and its links land on the entry
        sys.exit(f"docs/troubleshooting.md: the anchor {sorted(used & headings)[0]!r} is a section's id")
    return title, lede, "\n".join(out) + "\n", used


def help_page():
    with open(os.path.join(DOCS, "troubleshooting.md"), encoding="utf-8") as f:
        title, lede, body, anchors = md_blocks(f.read())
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
            + '<div class="wrap article">\n<nav class="toc" aria-label="Contents"><b>Contents</b><ol>%s</ol></nav>\n' % toc
            + '<main class="prose help">\n' + body
            + '<p class="first-posted">The same guide <a href="%stroubleshooting.md">on GitHub →</a>; '
              'missing a message? <a href="https://github.com/personalautomation/SClaude/issues">Open an issue</a>.</p>\n' % GUIDES
            + "</main>\n</div>\n"
            + FOOT.format(up="../", gl=GLOSSARY_VERSION))


def sitemap(materials):
    rows = [("", "weekly", "1.0"), ("roadmap.html", "monthly", "0.9"), ("materials.html", "weekly", "0.8")]
    rows += [(f"materials/{s}.html", "monthly", "0.7") for s in sorted(materials)]
    # Google reads only lastmod: a material's date, and the hub's newest.
    when = {f"materials/{s}.html": materials[s][0].get("updated", UPDATED) for s in materials}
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


def outputs():
    global GLOSSARY_VERSION
    GLOSSARY_VERSION = pilot_sheet.short_hash(glossary().encode("utf-8"))
    folder = os.path.join(SRC, "materials")
    materials = {}
    for name in sorted(os.listdir(folder)):
        if name.endswith(".html"):
            materials[name[:-5]] = read_source(os.path.join(folder, name))
    for slug, (meta, _) in materials.items():
        missing = {"title", "description", "group", "order", "minutes", "lede"} - set(meta)
        if missing:
            sys.exit(f"site/materials/{slug}.html: the header lacks {', '.join(sorted(missing))}")
        if meta["group"] not in dict(GROUPS):
            sys.exit(f"site/materials/{slug}.html: group {meta['group']!r} is none of {', '.join(dict(GROUPS))}")
    out = {os.path.join(DOCS, "materials", f"{s}.html"): article(s, m, b, materials)
           for s, (m, b) in materials.items()}
    out[os.path.join(DOCS, "materials.html")] = hub(materials)
    out[os.path.join(DOCS, "roadmap.html")] = roadmap()
    out[os.path.join(DOCS, "sitemap.xml")] = sitemap(materials)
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
    return out


@functools.cache
def glossary():
    """docs/glossary.js: site/glossary.js with site/glossary.html's panel and
    terms put in at its /*GLOSSARY*/ marker."""
    with open(os.path.join(SRC, "glossary.html"), encoding="utf-8") as f:
        text = re.sub(r"<!--.*?-->", "", f.read(), flags=re.S)
    panel = re.search(r"<div data-panel>\n(.*?)\n</div>", text, re.S).group(1)
    toc = [[i, text_of(t)] for i, t in re.findall(r'<h3 id="([^"]+)">(.*?)</h3>', panel)]
    terms = []
    for ident, match, name, dd in re.findall(
            r'<dt id="term-([^"]+)" data-match="([^"]+)">(.*?)</dt>\s*<dd>(.*?)</dd>', text, re.S):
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
    check = "--check" in sys.argv[1:]
    out = outputs()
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
    extra = sorted(set(os.listdir(built)) - {os.path.basename(p) for p in out}) if os.path.isdir(built) else []
    if check:
        if stale or extra:
            for p in stale:
                print(f"stale: {p} — run python3 site/build.py")
            for p in extra:
                print(f"no source: docs/materials/{p}")
            return 1
        return 0
    for p in stale:
        print(f"wrote {p}")
    for p in extra:
        print(f"no source for docs/materials/{p} — remove it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
