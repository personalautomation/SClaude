# The site's materials

`docs/materials.html` and `docs/materials/*.html` are built from the
fragments in `site/materials/` by `python3 site/build.py`; edit the fragment,
never the built page. `tests/site.py` fails when a built page is not what the
fragments write.

## A fragment

`site/materials/<slug>.html` — the built page is `docs/materials/<slug>.html`.
It opens with one HTML comment holding a JSON object, then the article's body:

```html
<!--{
  "title": "Harness engineering: the environment agents write code in",
  "short": "Harness engineering",
  "description": "One sentence for search results and the card on the hub (≤ 160 chars; the build refuses a longer one).",
  "group": "Approach",
  "order": 1,
  "minutes": 11,
  "lede": "Two or three sentences under the heading: what the reader gets.",
  "related": ["spec-driven-development", "ai-code-review"]
}-->
<h2>What a harness is</h2>
<p>…</p>
```

- `group` is one of `Adoption`, `Approach`, `Practices`, `Metrics`, `Notes`
  (short pieces from practice, many first posted on LinkedIn) and `Decks`;
  `order` sorts the cards inside a group. The hub's "Latest" shows the three
  newest by `updated`, which is also the date on the card and the page.
- `tab` (optional) is the title in the browser tab and search results when
  `title` is longer than 55 characters (the build refuses a longer one); the
  page's heading and its share card keep `title`.
- `star` (optional, `true`) puts a ★ before the name on the material's card
  wherever the card shows: for the few most worth reading.
- `length` (optional) replaces "N min read" on the card and the page:
  "17 slides", "3 min read · 7 min video".
- `linkedin` (optional) is the address of the post a note first appeared in;
  set, the page ends with "First posted on LinkedIn →".
- The build adds the head, the navigation, the breadcrumb, the `<h1>` (the
  title), the lede, the table of contents (from every `<h2>`, each given an id
  from its text), the "your roadmap" call to action, the related materials and
  the footer. A fragment carries none of these.
- As the reader scrolls, the address takes the id of the section in view
  (`docs/sections.js`, written by hand and loaded by every article and by
  the team page, whose sections and cases carry `data-place`), so a
  copied link opens where they were.
- A material may put a picture in its header, beside the title: `"art"` (a
  path under `docs/`), `"artAlt"` and `"artSize": [width, height]` in the
  fragment's header. The header then keeps to one screen, and the picture
  goes under the text on a narrow one (`.phero.has-art` in `pages.css`).
- `<div class="emu" data-maps="…/presentations/process_configs.json">` with
  `<script src="../process-emulator.js">` right after it (no `defer`: its controls are
  there before the page is drawn) — the config emulator:
  a project's settings, and the process map they draw. The maps are built with
  the process map, by `docs/presentations/build.py` (`process_configs.py`);
  the paragraph inside the block is what shows without JavaScript.
- `<h2>` opens a section, `<h3>` a sub-section; a sub-section a link leads to
  takes an `id` by hand. Plain `p`, `ul`, `ol`,
  `table` (with `thead`), `pre><code`, `code`, `strong`, `em`, `a`.
- `<aside class="in-sclaude"><h4>In SClaude</h4><p>…</p></aside>` — how
  SClaude already does what the section describes.
- `<aside class="note"><p>…</p></aside>` — a warning or a side remark.
- `<figure><img …> or <video controls …>…</video><figcaption>…</figcaption></figure>`
  — a picture or a video, with its `width` and `height` (a video's are its
  poster's), or the page moves as it loads; SClaude's screens are in `docs/presentations/src/img/`,
  `docs/media/` and `docs/media/notes/`. Nothing in a picture may name a
  product's details (a pull-request number, a file path): cut it out first.
  Nor may it show Cyrillic or a screen in Russian (CLAUDE.md, "Nothing in
  Russian where a reader looks"): choose another moment.
- `<iframe class="deck-frame" src="../presentations/<deck>.html" …>` and
  `<a class="btn btn-primary deck-open" …>` — a deck's page, where the page is
  about that deck. A search engine reads the whole deck as the page's own
  text, `loading="lazy"` or not. Where the page has a text of its own, the
  frame takes `data-deck` in place of `src` and `loading="lazy"`, inside `<div class="deck-live">`
  with a `.deck-poster` picture (`sclaude-in-depth.html`): the deck loads once
  the reader moves (`docs/deck-frame.js`). `node site/deck_posters.mjs` takes
  the pictures; run it again when the slide in one changes.
- `<ol class="steps"><li><b>Title</b><span>text</span></li>…</ol>` —
  numbered steps drawn as cards.
- The questions at the end: `<h2>Questions</h2>` followed by
  `<details class="faq"><summary>Question?</summary><p>Answer.</p></details>`
  — the build also writes them out as FAQ structured data.
- Links to another material: `href="<slug>.html"`; to the roadmap
  `href="../roadmap.html"`, to the contact form `href="../contact.html"`, to a
  download `href="../tools/<file>"`. External links open as they are.

## The guide and its PDF

`site/guide/ai-sdlc-guide.html` is every material in one text, each idea
once, by chapter. It is no page of the site, only the PDF's source: the AI
SDLC article (`site/materials/ai-sdlc.html`) and the hub's first screen offer
the PDF, and the hub lists it among the tools. `python3 site/guide_pdf.py` prints it into
`docs/media/ai-sdlc-guide.pdf` with a headless Chromium (a cover, the contents,
page numbers; links to the site made absolute) and keeps the hash of what it
printed in `site/ai-sdlc-guide.sha256`. `tests/site.py` fails when the guide
changed after its last print.

**A new material, or a large change to one, goes into the guide in the same
change:** what it adds goes into the chapter it belongs to (a chapter of its
own only for a new subject), as briefly as the rest and without repeating what
another chapter says; its article joins that chapter's "Read more"; then print
the PDF again. A small fix to a material needs nothing here.

## Share cards and the stylesheet

`node site/og.mjs` draws a 1200×630 share card per material (and for the
hub and the roadmap) into `docs/media/og/`; the build names it in the page's
`og:image`. Run it after adding a material, and with `--all` after a title
or a length changed. The pictures of the process map in `docs/media/process/`
are taken by hand: retake one when the part of the map it shows changes. The build links `pages.css` with a hash of its content, so an edit
to it needs a rebuild too — `tests/site.py` says so.

## The pilot's baseline sheet

`docs/tools/pilot-baseline.csv`, `.xlsx` and `.html` are built too, by
`site/pilot_sheet.py`, from the rows of `SHEET` in `docs/tools/git-baseline.py`
(the metric, its source, the script's number for it and which way is better).
Change a row there and rebuild; `tests/site.py` checks that the script's
`--format sheet` and the CSV agree. The page's behaviour is the hand-written
`docs/tools/pilot-baseline.js` (linked with a hash of its content, so an edit
to it needs a rebuild too). The example's invented numbers are `EXAMPLE` in
`pilot_sheet.py`, and the article's excerpt of them in `pilot-templates.html`.

## The team page

`docs/team.html` is built from `site/team.json` by `site/team_page.py`; its
look and behaviour are the hand-written `docs/team.css` and `docs/team.js`
(linked with a hash of their content, so an edit to either needs a rebuild).
Only a direct link leads to it, by the user's decision (2026-12-14): it carries
`noindex`, and nothing else the site serves names it or its files — no page,
script, sitemap or `llms.txt` (`tests/site.py`). So `docs/about.js` does not
say that the profiles copy its slide's look, and the author's own its text:
change the two together.

- **A person** in `people`: `slug` (the profile's address, `team.html#<slug>`),
  `name`, `role`, `line` (one sentence: what they are responsible for),
  `email` and `linkedin` are needed. `photo` is a square picture, 240×240, under `docs/media/team/`
  for the card (initials stand in without one), `theme` the person's own colours
  (`teal`, `amber`, `violet`, `blue`, `rose`, and `orchid`: the teal's text and
  buttons on a violet ground). The rest fills the profile a click
  opens, drawn like the landing page's slide about the author (`docs/about.js`):
  `tagline` (may hold `<em>`), `about`, `stats`, `chips`, `path`, `links`.
  The cards open the page, and twelve of them fit its first screen on a laptop
  and on a phone: keep `line` under about 80 characters. A profile taller
  than a laptop window is drawn smaller as a whole (`fit` in `team.js`), so
  one written much longer than the others shows as smaller text:
  `tests/team-profiles.py` opens each at laptop windows and fails on a sheet
  that scrolls or on profiles scaled more than `SPREAD` apart — shorten the
  longest.
- **A certificate**: `name` and `area`, and where known `issuer`, `date`, `url`
  (where it can be checked). The section counts people: by certificate in the
  area `AI`, by area in the others. Its folded table names who holds what.
- **An implementation** in `implementations`: `slug` (its address,
  `team.html#<slug>`, unique among the page's sections and people), `industry`, `title`, `task`,
  `built` (a text, or a list of points), `result`, `client` (`name`, `url`,
  `contact`: the person who signed off the work), `quote` and `by` for the
  client's own words, published only with the client's written yes, and
  `url` for a longer story. With none the section says
  the case studies are being written up.
- The reasons to choose the team and the outcome-based terms are `WHY` and
  `STEPS` in `team_page.py`.

## Email addresses

Cloudflare's Email Address Obfuscation is on for the zone: an address in a
page's HTML goes out encoded, and the visitor's browser puts it back. Every
address on the site stays under it (the user's decision, 2026-12-14), so no
`<!--email_off-->` around one, and an address a script writes is put together
from pieces. The encoded link answers a crawler with 404, which is why
`robots.txt` closes `/cdn-cgi/`.

## The glossary

`docs/glossary.js` is built from `site/glossary.html` (the "AI SDLC in plain
words" panel the nav's i button opens, and the terms) and `site/glossary.js` (the code
around them). The first mention of a term on a page gets a hint with its
definition. On a first visit the panel opens by itself on the main page alone
(on a phone a note under the nav offers it). A term's `data-match` is a regular
expression matched as a whole word, case ignored. Every page loads the script: the built ones through
`FOOT` in `build.py`, `index.html` and `contact.html` by hand (the build stamps the version into their tag).

## Visits

Every page loads Cloudflare Web Analytics' beacon (no cookies, no personal
data): the built ones through `FOOT` in `build.py`, `index.html` and
`contact.html` by hand, the decks and the process map through `published` in
`docs/presentations/build.py`. `tests/site.py` fails on a page without it. The
numbers are in the Cloudflare dashboard, Analytics & Logs → Web Analytics.

## For search engines

- `docs/sitemap.xml`, `docs/feed.xml` (an Atom feed of the materials and
  releases), `docs/llms.txt` (what the site is and its pages, for AI search;
  see llmstxt.org) and `docs/llms-full.txt` (every material's text) are built
  from the materials by `build.py`. So is a Markdown twin of every material,
  `docs/materials/<slug>.md` (`md_out.py`), which its page names as
  `rel="alternate"` for a client that reads the HTML; one that asks with
  `Accept: text/markdown` gets the twin from the Worker ("For AI agents").
- `docs/glossary.html` is the glossary's terms as a page: elsewhere they live
  in the i panel, which only a script shows, and AI crawlers run none.
- A fragment's `published` is its first date, for the structured data;
  `updated` is the one shown.
- A material whose `published` is still ahead is scheduled: the build leaves
  it out of every page, list and feed, and a link to it stays plain text, until
  its day; the workflow deploys every morning, so it goes out by itself.
  `build.py --preview` builds the scheduled ones too, to read them locally;
  run a plain build before committing.
- `docs/f9d28adb9cbaff8e963a6aa8ccafdf30.txt` is the site's IndexNow key: it
  proves that a ping telling Bing and Yandex about changed pages comes from
  the site's owner. Keep the file. The morning deploy pings for the materials
  whose day it is (`build.py --published-today`); after a push that adds or
  changes other pages, the ping is `curl "https://api.indexnow.org/indexnow?url=<page>&key=<key>"`.
- The landing page's structured data (`SoftwareApplication`, `WebSite`,
  `Organization`, a `VideoObject` per video) is written by hand in
  `index.html`; a video added or replaced there takes its entry too.

## For AI agents

`site/agents/worker.js` is a Cloudflare Worker in front of the addresses it
answers. `npx wrangler deploy` in `site/agents/` uploads it (`wrangler.toml`
says what the zone needs); `python3 site/agents/routes.py` sets its routes,
each failing open, so past the free plan's daily requests the pages come
straight from GitHub. An address added to `twin` or to the Worker's paths
goes into `ROUTES` there too; `tests/agents.py` fails on one left out.
A browser sees nothing of it: what it does not answer goes to GitHub Pages as
it came.

- A page asked for with `Accept: text/markdown` (named, and liked at least as
  much as HTML) gets its Markdown twin: a material's `.md`, the help's
  `troubleshooting.md`, `llms.txt` for the main page. Those pages, when
  the site has them, say `Vary: Accept` and name the twin and NLWeb in a `Link` header.
- `/mcp` is an MCP server (Streamable HTTP, stateless) with the tools
  `search`, `fetch` (the shape OpenAI's connectors read too),
  `list_materials` and `ask`; `/mcp/server-card` is its Server Card, also at
  `/.well-known/mcp/server-card.json`, named by `/.well-known/ai-catalog.json`.
- `/ask` answers NLWeb (v0.55, `conversational_search`); `/openapi.json` and
  `/.well-known/agents.json` describe it.

What it searches is `docs/agents/index.json`, built by `agents_index` in
`build.py`: the materials with their Markdown, and every entry of the help
guide that has an `<a id>`. The discovery documents live in the Worker, not
in `docs/`, so none is published before the endpoints it names.
`tests/agents.py` runs the Worker under node against the built `docs/`.

The server is listed in the official MCP Registry as `dev.sclaude/sclaude`
from `site/agents/server.json`. The registry trusts the domain by
`docs/.well-known/mcp-registry-auth`, an Ed25519 public key; its private half
is the maintainer's, kept off the repository. A new entry takes a new
`version` in `server.json` and the same `VERSION` in `worker.js` (the
Server Card repeats the entry; `tests/agents.py` compares them), then `mcp-publisher login http --domain
sclaude.dev` (the private key in `MCP_PRIVATE_KEY`) and `mcp-publisher
publish` from `site/agents/`.

## Releases

A maintainer's session makes a release after a push to `main`
(`.github/release.py`, CLAUDE.md "Releases"): `release.py pending` says what
one would hold — the next tag and the commits since the last tag that changed
sclaude itself — and `release.py publish` tags origin's `main` with the
maintainer's own `gh`. A minor version when one of the commits is a `feat`, a
patch otherwise; commits of the site, the docs, the tests or CI alone make
none. Several pushes may go into one release: what was left unreleased — a
workshop's change sclaude pushed, say — goes into the next. No workflow holds a token that may create a tag — the
repository lets only admins create tags, and a token in its secrets would
reach a workflow on any branch a collaborator pushes.
Its notes are the commits' messages without their trailers, so a commit's
body is written to be read by a user too. The workflow
(`.github/workflows/release.yml`) deploys the site on every push, every
morning, and when `publish` starts it for a new release (Pages' source is
GitHub Actions). It has no `release` trigger: Pages reports that deploy done
and serves the older site. It hands GitHub's releases to
`build.py --releases <file>`, which writes a page for each under
`docs/releases/`, a "Release notes" section at the foot of the hub, at most one
card among its latest, and their entries in the sitemap, the feed and
`llms.txt`, and points the landing footer at the newest. The release pages
exist only in the deployed site; a local build has none. To correct a
release's page, edit the release's notes on GitHub; the next deploy rebuilds
it. A release's page dressed for an occasion (v1.13.1, the New Year) is an entry
of `DRESSED` in `build.py`: a stylesheet of its own, a picture in the header,
the poster of its video, the lede and the description, with
`site/releases/<tag>.html` put under the video; its share card is made by hand,
`docs/media/og/<tag>.jpg`. `tests/release.py` runs the script, `tests/site.py` a build with releases.

## What sclaude itself reads from the site

Three addresses on sclaude.dev are part of the tool, not of the site's story:

- **`/help/`** — `docs/help/index.html`, built from the guide
  `docs/troubleshooting.md` (`help_page` in `build.py`). A line sclaude prints
  ends with `what to do: https://sclaude.dev/help/#<code>`, and the entry it
  means opens with `<a id="<code>"></a>` in the guide. Edit the guide, never the
  built page; `tests/help-links.py` fails on a code with no entry and on an
  entry no line names.
- **`/schema/config.json`** — the JSON Schema a product's
  `.sclaude/config.json` names in `"$schema"`, written by
  `sclaude/lib/core/config_schema.py` from the example config's README and
  `CHOICES`; `tests/config-schema.py`.
- **`/install`** — `docs/install`, the script behind
  `curl -fsSL https://sclaude.dev/install | bash`, written by hand;
  `tests/get-sclaude.py`.

Renaming or moving any of them breaks installed copies of sclaude, whose
lines and files keep the old address.

## What a review of a site change checks

Besides the tests, a review of a change to the site — `/sreview` or any
other — reads it against these. Each comes from a problem that reached the
live site, or nearly did.

- **Phones.** Every page the change touches, at 320, 360, 412 and 430 px (the test opens 768, 1024 and 1440 too):
  nothing is wider than the screen (the page's `scrollWidth` equals the
  viewport) and no text is cut. What did it before: the nav at 340–430 px;
  a `white-space:nowrap` pill; a `fieldset`, which is as wide as its content
  unless given `min-width:0`; a flex item with `overflow:visible`, whose
  minimum width is then its content's (`min-width:0` again); children of a
  column flex row aligned to one side, wider than the row (`max-width:100%`);
  a long URL (`overflow-wrap:break-word`, not `anywhere`, which shrinks
  tables and grids too); a wide table, which scrolls inside itself.
  `tests/site-mobile.py` finds them all; a screenshot settles how the fix
  looks.
- **The three copies.** The nav and the footer are styled three times —
  `docs/index.html`, `docs/contact.html` and `docs/pages.css` — and a
  breakpoint, a padding or a gap changed in one changes in all three.
- **Rule order.** These stylesheets are long and flat: a phone rule placed
  before the base rule of the same specificity loses to it silently. Put
  `@media` overrides after what they override.
- **Something laid over a neighbour** (a negative margin, `overflow:visible`)
  is drawn on top of it and takes the tap: check the element at that point,
  not only the picture.
- **Search.** One `<h1>` per page (a deck's later heading set like its
  cover is `<h2 class="h1">`); a meta description on every page, 160
  characters at most; a title of 50-60 characters in the tab, since search
  engines flag a short one, and never over 65 (a material's `tab`, 55 before
  " — SClaude"). The build refuses a material over either limit,
  and `tests/site.py` every page. A description cut to fit keeps the selling point
  (policy P-18 of the review).
- **robots.txt** matches by prefix and takes the query string in: a
  `Disallow` is read against the Worker's routes and every address the AI
  Catalog, `llms.txt` and the Server Card send agents to, which stay open.
- **Built and drawn.** The built pages are rebuilt (`tests/site.py` fails on
  a stale one), and a new material, or one whose title or length changed,
  gets its share card drawn again: `site/og.mjs` draws only missing cards,
  so delete the old one or pass `--all`.
