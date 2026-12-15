"""docs/team.html: the people, why choose them, the implementations and the
certificates, built from site/team.json (site/README.md, "The team page").
build.py gives the head, the nav and the footer; the page's own look and
behaviour are the hand-written docs/team.css and docs/team.js."""
import html
import json
import os
import sys

AI = "AI"  # the area of a certificate counted by its own name, not by the area
THEMES = ("teal", "amber", "violet", "blue", "rose", "orchid")  # .tm-<theme> in docs/team.css
LINKEDIN = ('<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="currentColor"><path d="M20.45 20.45h-3.56v-5.57c0-1.33-.02-3.04-1.85-3.04-1.85 0-2.14 1.45-2.14 2.94v5.67H9.35V9h3.41v1.56h.05c.48-.9 1.64-1.85 3.37-1.85 3.6 0 4.27 2.37 4.27 5.46v6.28zM5.34 7.43a2.06 2.06 0 110-4.13 2.06 2.06 0 010 4.13zM7.12 20.45H3.56V9h3.56v11.45zM22.22 0H1.77C.79 0 0 .77 0 1.73v20.54C0 23.23.79 24 1.77 24h20.45c.98 0 1.78-.77 1.78-1.73V1.73C24 .77 23.2 0 22.22 0z"/></svg>')
MAIL = ('<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.5 7l8.5 6 8.5-6"/></svg>')

# The reasons to choose the team, a card each; the outcome-based terms below them are STEPS.
WHY = [
    ("AI is our daily work", "Agents, RAG chats over a company's own data, AI labs, and an AI development process we build in the open and use every day."),
    ("10+ projects delivered", "More than ten completed projects. We know where an AI rollout gets stuck, and we plan for it from the first week."),
    # Hidden for now by the user's decision (2026-12-14); uncomment to show it.
    # ("Partnership with Anthropic and OpenAI", "We work with both stacks, so the model is chosen for your task and your security rules, not for our convenience."),
    ("An experienced, certified team", 'The people you talk to are the people who do the work. Their skills are confirmed by <a href="#certificates">certificates</a>.'),
    ("From $40 an hour", "A clear hourly rate, agreed before we start. You see what the hours went into."),
]
STEPS = [
    ("Agree on success", "We measure where you are today and write down, together, what result makes the project worth paying for."),
    ("Build and run it", "We put the solution into your real work, with your people and your data rules."),
    ("Pay for the outcome", "We compare the result with what we agreed. We are paid only if the solution has proved its value to your company."),
]
TALK = "contact.html"
# the page's sections, each an address the reader's place in the page goes to (docs/sections.js)
SECTIONS = ("team", "why", "implementations", "certificates", "talk")


def place(slug):
    """The id and mark of a place whose address docs/sections.js follows; a section must be in SECTIONS."""
    return 'id="%s" data-place' % esc(slug)


def ext(url, text):
    """A link that opens another site in a new tab; text is already escaped."""
    return '<a href="%s" target="_blank" rel="noopener">%s</a>' % (esc(url), text)


def load(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for p in data["people"]:
        missing = {"slug", "name", "role", "line", "email", "linkedin"} - set(p)
        if missing:
            sys.exit(f"{path}: {p.get('name', 'a person')} lacks {', '.join(sorted(missing))}")
        if p.setdefault("theme", THEMES[0]) not in THEMES:
            sys.exit(f"{path}: {p['name']}: theme {p['theme']!r} is none of {', '.join(THEMES)}")
        for c in p.get("certificates", []):
            if not (c.get("name") and c.get("area")):
                sys.exit(f"{path}: {p['name']}: a certificate needs a name and an area: {c}")
    # every place has an address of its own: a section, a profile, a case
    seen = set(SECTIONS)
    for slug in [p["slug"] for p in data["people"]] + [i.get("slug", "") for i in data.get("implementations", [])]:
        if not slug or slug in seen:
            sys.exit(f"{path}: {slug!r} is missing or already the address of another place on the page")
        seen.add(slug)
    return data


esc = html.escape


def portrait(p):
    """The person's photo, or their initials until there is one."""
    if p.get("photo"):
        return '<span class="tm-face"><img src="%s" alt="%s" width="240" height="240"></span>' % (
            esc(p["photo"]), esc(p["name"]))
    return '<span class="tm-face" aria-hidden="true"><b>%s</b></span>' % esc("".join(w[0] for w in p["name"].split()[:2]))


def linkedin(p):
    return ('<a class="tm-in" href="%s" target="_blank" rel="noopener" aria-label="%s on LinkedIn">%s</a>'
            % (esc(p["linkedin"]), esc(p["name"]), LINKEDIN))


def mail(p):
    """The person's address, on the card alone; on a phone only its envelope shows."""
    return '<a class="tm-mail" href="mailto:%s" aria-label="Email %s">%s<span>%s</span></a>' % (
        esc(p["email"]), esc(p["name"]), MAIL, esc(p["email"]))


def person_card(p):
    return ('<article class="tm-card tm-%s">%s<div class="tm-who"><p class="tm-role">%s</p>'
            '<h2><button type="button" data-person="%s" aria-haspopup="dialog">%s</button></h2></div><p class="tm-line">%s</p><div class="tm-reach">%s%s</div></article>'
            % (p["theme"], portrait(p), esc(p["role"]), esc(p["slug"]), esc(p["name"]), esc(p["line"]),
               mail(p), linkedin(p)))


def certificate_name(c):
    """The certificate's name: a link to check it, when there is one."""
    name = esc(c["name"])
    return ext(c["url"], name) if c.get("url") else name


def tiles(pairs):
    """A list of (name, how many people) with a tick before each."""
    return '<ul class="tm-certs">%s</ul>' % "".join(
        "<li><b>%s</b><span>%s</span></li>" % (esc(name), count) for name, count in pairs)


def counted(held):
    """[(what, how many people)] of (what, person) pairs, the most held first."""
    who = {}
    for what, person in held:
        who.setdefault(what, set()).add(person)
    return [(what, "1 person" if len(people) == 1 else f"{len(people)} people")
            for what, people in sorted(who.items(), key=lambda kv: -len(kv[1]))]


def certificates(people):
    """The page's section: the AI certificates and the delivery areas, each with
    how many people hold one; who holds what is in the folded table."""
    held = [(c, p) for p in people for c in p.get("certificates", [])]
    if not held:
        return ""
    ai = counted((c["name"], p["slug"]) for c, p in held if c["area"] == AI)
    rest = counted((c["area"], p["slug"]) for c, p in held if c["area"] != AI)
    walls = "".join("<div><h3>%s</h3>%s</div>" % (title, tiles(found))
                    for title, found in ((AI, ai), ("Delivery and management", rest)) if found)
    table = [("Person", [esc(p["name"]) for _, p in held]), ("Certificate", [certificate_name(c) for c, _ in held]),
             ("Area", [esc(c["area"]) for c, _ in held]), ("Issued by", [esc(c.get("issuer", "")) for c, _ in held]),
             ("Date", [esc(c.get("date", "")) for c, _ in held])]
    table = [(title, cells) for title, cells in table if any(cells)]  # no column of blanks
    titles = "".join("<th>%s</th>" % title for title, _ in table)
    rows = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % cell for cell in row) for row in zip(*(cells for _, cells in table)))
    return ('<section %s><div class="wrap">\n<p class="kicker">Certificates</p>\n<h2>Skills, <em>confirmed</em>.</h2>\n'
            '<p class="sub">AI changes every few months, so we keep studying and keep getting certified.</p>\n'
            '<div class="tm-wall">%s</div>\n'
            '<details class="tm-all"><summary>Every certificate, by person</summary><div><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div></details>\n</div></section>\n' % (place("certificates"), walls, titles, rows))


def profile(p):
    """The person's dialog, the slide docs/about.js shows with the area of
    responsibility above the name and the role beside it, in the
    person's own colours; docs/team.js opens it and gives it the address #<slug>."""
    who = '<p class="tm-does">%s</p>' % esc(p["line"].rstrip("."))
    who += '<div class="tm-name"><h2 id="%s-name">%s</h2><p class="tm-role%s">%s</p></div>' % (
        esc(p["slug"]), esc(p["name"]), " tm-long" if len(p["role"]) > 4 else "", esc(p["role"]))
    if p.get("tagline"):  # may carry <em>
        who += '<p class="tm-tag">%s</p>' % p["tagline"]
    who += "".join("<p>%s</p>" % esc(t) for t in p.get("about", []))
    if p.get("stats"):
        who += '<div class="tm-stats">%s</div>' % "".join("<div><b>%s</b><span>%s</span></div>" % (esc(n), esc(t)) for n, t in p["stats"])
    if p.get("chips"):
        who += '<p class="tm-chips">%s</p>' % "".join("<span>%s</span>" % esc(c) for c in p["chips"])
    path = ""
    if p.get("path"):
        path = '<ol class="tm-path">%s</ol>' % "".join(
            "<li><i>%s</i><b>%s</b>%s</li>" % (esc(when), esc(what), "<span>%s</span>" % esc(text) if text else "")
            for when, what, text in p["path"])
    links = "".join('<a class="tm-btn" href="%s" target="_blank" rel="noopener">%s</a>' % (esc(href), esc(text))
                    for text, href in p.get("links", []))
    return ('<dialog class="tm-dlg tm-%s" id="%s" aria-labelledby="%s-name"><div class="tm-slide">'
            '<button class="tm-x" type="button" aria-label="Close">×</button><div class="tm-sheet">'
            '<div class="tm-grid%s"><div class="tm-about">%s</div>%s</div>'
            '<div class="tm-links"><a class="tm-btn tm-main" href="%s" target="_blank" rel="noopener">%sConnect on LinkedIn</a>%s'
            '<a class="tm-btn tm-talk" href="%s">Contact</a></div></div></div></dialog>'
            % (p["theme"], esc(p["slug"]), esc(p["slug"]), "" if path else " tm-alone", who, path,
               esc(p["linkedin"]), LINKEDIN, links, TALK))


def implementation(i):
    """One implementation: industry, title, what was needed, what was built
    (a text, or a list of points), the result, and the client's own words
    (`quote`, signed by `by`) where the client gave them."""
    def text(v):
        return "<ul>%s</ul>" % "".join("<li>%s</li>" % esc(x) for x in v) if isinstance(v, list) else esc(v)
    rows = "".join("<dt>%s</dt><dd>%s</dd>" % (label, text(i[key]))
                   for key, label in (("task", "The task"), ("built", "What we built"), ("result", "The result")) if i.get(key))
    quote = ('<blockquote class="tm-quote"><p>%s</p><p class="tm-by">%s</p></blockquote>' % (esc(i["quote"]), esc(i.get("by", "")))
             if i.get("quote") else "")
    client = ""
    if c := i.get("client"):  # the company, linked to its site, and the person who signed off the work
        who = [ext(c["url"], esc(c["name"])) if c.get("url") else esc(c["name"])] + ([esc(c["contact"])] if c.get("contact") else [])
        client = '<p class="tm-client">Client: %s</p>' % " · ".join(who)
    link = '<p><a href="%s">Read more →</a></p>' % esc(i["url"]) if i.get("url") else ""
    return '<article class="card tm-case" %s><p class="tm-role">%s</p><h3>%s</h3>%s%s<dl>%s</dl>%s</article>' % (
        place(i["slug"]), esc(i["industry"]), esc(i["title"]), client, quote, rows, link)


def body(data):
    people = data["people"]
    cases = data.get("implementations", [])
    return (
        '<main>\n<section class="tm-first" %s><div class="wrap">\n<h1>Our <em>team</em></h1>\n'
        '<div class="tm-people">\n%s\n</div>\n</div></section>\n' % (place("team"), "\n".join(map(person_card, people)))
        + '<div class="phero"><div class="wrap">\n'
        '<p class="phero-title">We bring AI <em>into your process</em>.</p>\n'
        '<p class="lede">We help companies move their development to AI agents, and we build the AI solutions they need on the way.</p>\n'
        '<div class="cta"><a class="btn btn-primary" href="%s">Talk to us</a><a class="btn btn-ghost" href="#why">Why choose us ↓</a></div>\n'
        "</div></div>\n" % TALK
        + '<section %s><div class="wrap">\n<p class="kicker">Why us</p>\n<h2>Why companies <em>choose us</em>.</h2>\n'
        '<div class="tm-why">%s</div>\n' % (place("why"), "".join('<div class="card"><h3>%s</h3><p>%s</p></div>' % (t, d) for t, d in WHY))
        + '<div class="tm-deal"><div class="tm-ribbon"><span>Rare on the market</span></div><p class="kicker">Outcome-based engagement</p><h3>You pay when it <em>proves its value</em>.</h3>'
        "<p>Not sure AI will pay off for you? We are ready to carry that risk. On outcome-based terms our fee is a success fee: it depends on the result, not on the hours.</p>"
        '<ol>%s</ol></div>\n</div></section>\n' % "".join("<li><b>%s</b><span>%s</span></li>" % s for s in STEPS)
        + '<section class="alt" %s><div class="wrap">\n<p class="kicker">Our implementations</p>\n<h2>What we have <em>put to work</em>.</h2>\n' % place("implementations")
        + ('<div class="tm-cases">%s</div>\n' % "".join(map(implementation, cases)) if cases else
           '<div class="tm-soon"><p><b>The case studies are being written up.</b> Each will say what the company needed, what we built and what changed. '
           'Want to hear about a project like yours now? <a href="%s">Ask us</a>.</p></div>\n' % TALK)
        + "</div></section>\n"
        + certificates(people)
        + '<section class="final" %s><div class="wrap">\n<h2>Tell us <em>what you need</em>.</h2>\n'
        "<p>A short call, no obligations: your task, whether AI fits it, and which terms suit you. Under NDA, if you prefer.</p>\n"
        '<div class="cta"><a class="btn btn-primary" href="%s">Talk to us</a></div>\n</div></section>\n</main>\n' % (place("talk"), TALK)
        + "\n".join(map(profile, people)) + "\n")
