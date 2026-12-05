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
- `length` (optional) replaces "N min read" on the card and the page:
  "17 slides", "3 min read · 7 min video".
- `linkedin` (optional) is the address of the post a note first appeared in;
  set, the page ends with "First posted on LinkedIn →".
- The build adds the head, the navigation, the breadcrumb, the `<h1>` (the
  title), the lede, the table of contents (from every `<h2>`, each given an id
  from its text), the "your roadmap" call to action, the related materials and
  the footer. A fragment carries none of these.
- `<h2>` opens a section, `<h3>` a sub-section. Plain `p`, `ul`, `ol`,
  `table` (with `thead`), `pre><code`, `code`, `strong`, `em`, `a`.
- `<aside class="in-sclaude"><h4>In SClaude</h4><p>…</p></aside>` — how
  SClaude already does what the section describes.
- `<aside class="note"><p>…</p></aside>` — a warning or a side remark.
- `<figure><img …> or <video controls …>…</video><figcaption>…</figcaption></figure>`
  — a picture or a video; SClaude's screens are in `docs/presentations/src/img/`,
  `docs/media/` and `docs/media/notes/`. Nothing in a picture may name a
  product's details (a pull-request number, a file path): cut it out first.
- `<iframe class="deck-frame" src="../presentations/<deck>.html" …>` and
  `<a class="btn btn-primary deck-open" …>` — a deck's page.
- `<ol class="steps"><li><b>Title</b><span>text</span></li>…</ol>` —
  numbered steps drawn as cards.
- The questions at the end: `<h2>Questions</h2>` followed by
  `<details class="faq"><summary>Question?</summary><p>Answer.</p></details>`
  — the build also writes them out as FAQ structured data.
- Links to another material: `href="<slug>.html"`; to the roadmap
  `href="../roadmap.html"`, to the contact form `href="../contact.html"`, to a
  download `href="../tools/<file>"`. External links open as they are.

## Share cards and the stylesheet

`node site/og.mjs` draws a 1200×630 share card per material (and for the
hub and the roadmap) into `docs/media/og/`; the build names it in the page's
`og:image`. Run it after adding a material, and with `--all` after a title
changed. The build links `pages.css` with a hash of its content, so an edit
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

## The glossary

`docs/glossary.js` is built from `site/glossary.html` (the "In plain words"
panel the nav's i button opens, and the terms) and `site/glossary.js` (the code
around them). The first mention of a term on a page gets a hint with its
definition; a term's `data-match` is a regular expression matched as a whole
word, case ignored. Every page loads the script: the built ones through
`FOOT` in `build.py`, `index.html` and `contact.html` by hand (the build stamps the version into their tag).

## Visits

Every page loads Cloudflare Web Analytics' beacon (no cookies, no personal
data): the built ones through `FOOT` in `build.py`, `index.html` and
`contact.html` by hand, the decks and the process map through `published` in
`docs/presentations/build.py`. `tests/site.py` fails on a page without it. The
numbers are in the Cloudflare dashboard, Analytics & Logs → Web Analytics.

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
