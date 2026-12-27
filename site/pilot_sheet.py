"""The pilot's baseline sheet, three ways, from one list of rows.

SHEET in docs/tools/git-baseline.py is the list: the metric, where it comes
from, how to get it, the script's number that fills it and which way is
better. From it site/build.py writes

  docs/tools/pilot-baseline.csv   the plain table, the one the script's
                                  --format sheet prints and --into reads;
  docs/tools/pilot-baseline.xlsx  the same table as a workbook: the changes
                                  worked out by formulas and coloured by
                                  which way is better, an invented example
                                  on a sheet of its own, and how to use it;
  docs/tools/pilot-baseline.html  a page that does the same in the browser,
                                  keeping what is typed in the browser alone.

The workbook is written by hand, standard library only, stored rather than
compressed so the same rows always give the same bytes (build.py --check
compares them).
"""
import csv
import functools
import hashlib
import html
import importlib.util
import io
import json
import os
import zipfile
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "docs", "tools", "git-baseline.py")


def script():
    spec = importlib.util.spec_from_file_location("git_baseline", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GB = script()
HEAD = GB.SHEET_HEAD
ROWS = GB.SHEET  # (group, metric, source, how, key, better)

# An invented team at the end of its pilot: start, week 6, final, comment,
# row for row. Shown only under a label that says it is invented — the
# workbook's sheet name, the page's banner and the article's caption.
EXAMPLE = [
    (92, 61, 41, "Releases weekly instead of every second week from week 4"),
    (310, 220, 158, ""),
    (1.5, 2.4, 3.2, "Tags; the deploy log agrees"),
    (20, 9, 6, "git-baseline.py --github"),
    (46, 27, 19, "git-baseline.py --github"),
    (12, 14, 9, "Week 6 up: two releases rolled back while the review rules settled"),
    (5, 4.5, 3.5, "From the incident system"),
    (15, 12, 8, ""),
    (240, 150, 118, "Specs split the work into smaller pull requests"),
    (2.1, 2.6, 1.8, ""),
    ("", 38, 61, "No agents before the pilot"),
    ("", 4, 2, "Linked to their pull requests in the tracker"),
    ("", 1.9, 1.4, "USD per closed task, from the gateway"),
    ("", "", "", "Start: waiting for review named first. Final: unclear requirements named first"),
]
assert len(EXAMPLE) == len(ROWS)


def is_share(metric):
    return "(%)" in metric


# --- the CSV -----------------------------------------------------------------

def csv_text():
    buf = io.StringIO()
    out = csv.writer(buf, lineterminator="\n")
    out.writerow(HEAD)
    for r in ROWS:
        out.writerow(list(r[:4]) + [""] * 4)
    return buf.getvalue()


# --- the workbook --------------------------------------------------------------

# Each group's cell style: the cellXfs below, a fill of its own each.
GROUP_STYLE = {"Speed": 2, "Stability": 3, "Process": 4, "AI": 5, "Team": 6}
COLS = [("Group", 11), ("Metric", 40), ("Better when", 11), ("Source", 30), ("How to get it", 34),
        ("Start (before the pilot)", 13), ("Week 6", 12), ("Final (week 13)", 13),
        ("Week 6 vs start", 13), ("Final vs start", 13), ("Comment", 44)]
LETTERS = "ABCDEFGHIJK"

STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="2"><numFmt numFmtId="164" formatCode="+0%;-0%;0%"/><numFmt numFmtId="165" formatCode="+0.0&quot; pp&quot;;-0.0&quot; pp&quot;;0.0&quot; pp&quot;"/></numFmts>
<fonts count="5"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font><font><sz val="10"/><color rgb="FF5F6779"/><name val="Calibri"/></font><font><b/><sz val="14"/><name val="Calibri"/></font></fonts>
<fills count="9"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0F3B4C"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFFFF8DC"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFE0F2FE"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFFCE7F3"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEDE9FE"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFDCFCE7"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFFEF3C7"/></patternFill></fill></fills>
<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left style="thin"><color rgb="FFE2DED5"/></left><right style="thin"><color rgb="FFE2DED5"/></right><top style="thin"><color rgb="FFE2DED5"/></top><bottom style="thin"><color rgb="FFE2DED5"/></bottom><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="16">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="2" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="2" fillId="5" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="2" fillId="6" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="2" fillId="7" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="2" fillId="8" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1" applyProtection="1"><alignment vertical="top"/><protection locked="0"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="top"/></xf>
<xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="top"/></xf>
<xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1" applyProtection="1"><alignment vertical="top" wrapText="1"/><protection locked="0"/></xf>
<xf numFmtId="0" fontId="3" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="3" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top"/></xf>
<xf numFmtId="0" fontId="4" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
<dxfs count="2"><dxf><font><b/><color rgb="FF166534"/></font><fill><patternFill><bgColor rgb="FFDCFCE7"/></patternFill></fill></dxf><dxf><font><b/><color rgb="FF991B1B"/></font><fill><patternFill><bgColor rgb="FFFEE2E2"/></patternFill></fill></dxf></dxfs>
</styleSheet>
"""
S_HEAD, S_TEXT, S_INPUT, S_REL, S_PP, S_NOTE, S_MUTED, S_MUTED_C, S_TITLE, S_WRAP = 1, 7, 8, 9, 10, 11, 12, 13, 14, 15
NS = ('xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')


def c_text(ref, text, style):
    if text == "":
        return f'<c r="{ref}" s="{style}"/>'
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(str(text))}</t></is></c>'


def c_num(ref, value, style):
    if value == "" or value is None:
        return f'<c r="{ref}" s="{style}"/>'
    return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'


def c_formula(ref, formula, style):
    return f'<c r="{ref}" s="{style}"><f>{escape(formula)}</f></c>'


def table_sheet(values):
    """The table, with values ([start, week 6, final, comment] per row) or empty."""
    last = len(ROWS) + 1
    rows = ['<row r="1" ht="32" customHeight="1">'
            + "".join(c_text(f"{LETTERS[i]}1", name, S_HEAD) for i, (name, _) in enumerate(COLS)) + "</row>"]
    for n, spec in enumerate(ROWS):
        r = n + 2
        group, metric, source, how, _, better = spec
        start, week6, final, comment = values[n] if values else ("", "", "", "")
        cells = [c_text(f"A{r}", group, GROUP_STYLE[group]), c_text(f"B{r}", metric, S_TEXT),
                 c_text(f"C{r}", better, S_MUTED_C), c_text(f"D{r}", source, S_MUTED),
                 c_text(f"E{r}", how, S_MUTED)]
        numeric = bool(better)
        for col, v in zip("FGH", (start, week6, final)):
            cells.append(c_num(f"{col}{r}", v, S_INPUT) if numeric else c_text(f"{col}{r}", v, S_NOTE))
        for col, later in (("I", "G"), ("J", "H")):
            if not numeric:
                cells.append(f'<c r="{col}{r}" s="{S_TEXT}"/>')
            elif is_share(metric):
                cells.append(c_formula(f"{col}{r}", f'IF(OR(F{r}="",{later}{r}=""),"",{later}{r}-F{r})', S_PP))
            else:
                cells.append(c_formula(f"{col}{r}", f'IF(OR(F{r}="",{later}{r}="",F{r}=0),"",({later}{r}-F{r})/F{r})', S_REL))
        cells.append(c_text(f"K{r}", comment, S_NOTE))
        rows.append(f'<row r="{r}">' + "".join(cells) + "</row>")
    numeric_rows = [n + 2 for n, spec in enumerate(ROWS) if spec[5]]
    good = 'AND(ISNUMBER(I2),OR(AND($C2="lower",I2<0),AND($C2="higher",I2>0)))'
    bad = 'AND(ISNUMBER(I2),OR(AND($C2="lower",I2>0),AND($C2="higher",I2<0)))'
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, (_, w) in enumerate(COLS))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<worksheet {NS}><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
            f'<dimension ref="A1:K{last}"/>'
            '<sheetViews><sheetView workbookViewId="0"><pane xSplit="2" ySplit="1" topLeftCell="C2" activePane="bottomRight" state="frozen"/>'
            '<selection pane="topRight"/><selection pane="bottomLeft"/><selection pane="bottomRight" activeCell="F2" sqref="F2"/></sheetView></sheetViews>'
            '<sheetFormatPr defaultRowHeight="15"/>'
            f"<cols>{cols}</cols><sheetData>{''.join(rows)}</sheetData>"
            f'<conditionalFormatting sqref="I2:J{last}">'
            f'<cfRule type="expression" dxfId="0" priority="1"><formula>{escape(good)}</formula></cfRule>'
            f'<cfRule type="expression" dxfId="1" priority="2"><formula>{escape(bad)}</formula></cfRule>'
            "</conditionalFormatting>"
            '<dataValidations count="1"><dataValidation type="decimal" allowBlank="1" showErrorMessage="1" '
            'errorTitle="A number here" error="Type a number: hours, a count or a percentage, as the metric says. Words go in Comment." '
            f'sqref="{" ".join(f"F{r}:H{r}" for r in numeric_rows)}"><formula1>-1000000000</formula1><formula2>1000000000</formula2></dataValidation></dataValidations>'
            '<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.3" footer="0.3"/>'
            '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
            "</worksheet>")


HOW_TO = [
    ("How to use this sheet", S_TITLE),
    ("", 0),
    ("1. Weeks 1–2: fill Start (before the pilot) and do not change it afterwards. "
     "git-baseline.py measures the rows marked git-baseline.py from the repository's history:", S_WRAP),
    ("    python3 git-baseline.py --repo path/to/repo --format sheet > pilot.csv", 0),
    ("   Open pilot.csv and copy its Start column here, or fill the rows by hand.", S_WRAP),
    ("2. Week 6 and week 13: fill those columns the same way. The two change columns work themselves out "
     "and turn green where the number moved the right way (Better when), red where it moved the wrong way.", S_WRAP),
    ("   Measured from the day the pilot started, the script gives the before and the after at once:", S_WRAP),
    ("    python3 git-baseline.py --repo path/to/repo --compare YYYY-MM-DD --format sheet > pilot.csv", 0),
    ("3. Numbers go in as numbers in the unit the metric names: hours, a count, a percentage. "
     "A change in a percentage is shown in points (pp), any other change as a per cent of Start.", S_WRAP),
    ("4. A row nobody can measure stays empty, with the reason in Comment: an honest gap is better than a guessed number.", S_WRAP),
    ("", 0),
    ("The sheet named Example holds invented numbers for an imaginary team, to show a finished sheet. "
     "It is not a real team's result.", S_WRAP),
    ("", 0),
    ("git-baseline.py and this sheet: https://github.com/personalautomation/SClaude/tree/main/docs/tools", S_WRAP),
    ("How a pilot uses them: https://sclaude.dev/materials/pilot-templates.html", S_WRAP),
    ("The same sheet in the browser: https://sclaude.dev/tools/pilot-baseline.html", S_WRAP),
]


def how_sheet():
    rows = "".join(f'<row r="{i}">{c_text(f"A{i}", t, s)}</row>' for i, (t, s) in enumerate(HOW_TO, 1))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<worksheet {NS}><sheetViews><sheetView workbookViewId="0" showGridLines="0"/></sheetViews>'
            '<sheetFormatPr defaultRowHeight="15"/><cols><col min="1" max="1" width="110" customWidth="1"/></cols>'
            f"<sheetData>{rows}</sheetData>"
            '<pageMargins left="0.5" right="0.5" top="0.5" bottom="0.5" header="0.3" footer="0.3"/></worksheet>')


SHEET_NAMES = ["Pilot", "Example (invented numbers)", "How to use"]


def xlsx_bytes():
    parts = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                  for i in range(1, len(SHEET_NAMES) + 1))
        + '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        "</Types>",
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>",
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f"<workbook {NS}><bookViews><workbookView/></bookViews><sheets>"
        + "".join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(SHEET_NAMES, 1))
        + '</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                  for i in range(1, len(SHEET_NAMES) + 1))
        + f'<Relationship Id="rId{len(SHEET_NAMES) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>",
        "xl/styles.xml": STYLES,
        "xl/worksheets/sheet1.xml": table_sheet(None),
        "xl/worksheets/sheet2.xml": table_sheet(EXAMPLE),
        "xl/worksheets/sheet3.xml": how_sheet(),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name, text in parts.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            z.writestr(info, text.encode("utf-8"))
    return buf.getvalue()


# --- the page --------------------------------------------------------------------

def short_hash(data):
    """Eight hex digits of a file's content, put in its address so that a
    browser holding the old one fetches the new one."""
    return hashlib.sha256(data).hexdigest()[:8]


@functools.cache
def version(name):
    """What ?v= says for a file of docs/."""
    with open(os.path.join(ROOT, "docs", name), "rb") as f:
        return short_hash(f.read())


def sheet_row(i):
    """One metric's row, empty: in the page itself, so that nothing moves when
    the script takes the row over (draw() in pilot-baseline.js)."""
    _, metric, source, how, _, better = ROWS[i]
    e = html.escape
    way = {"lower": "↓ lower", "higher": "↑ higher"}.get(better, "")
    kind = 'inputmode="decimal"' if better else 'inputmode="text" placeholder="notes"'
    cells = "".join(f'<td class="sp-in"><input type="text" disabled autocomplete="off" {kind} aria-label="{e(metric)} — {when}"></td>'
                    for when in ("start", "week 6", "final"))
    return (f'<tr data-row="{i}"><th class="sp-metric" scope="row"><b>{e(metric)}</b><small>{e(source)} · {e(how)}</small></th>'
            f'<td class="sp-way">{way}</td>{cells}<td class="sp-delta"></td><td class="sp-delta"></td>'
            f'<td class="sp-in sp-note"><textarea rows="1" disabled autocomplete="off" aria-label="{e(metric)} — comment"></textarea></td></tr>')


def page_body():
    """The page's main part; build.py adds the head, the nav and the foot."""
    data = [{"group": g, "metric": m, "source": s, "how": h, "better": b, "share": is_share(m)}
            for g, m, s, h, _, b in ROWS]
    groups = list(dict.fromkeys(spec[0] for spec in ROWS))
    return f"""<header class="phero mat"><div class="wrap">
<p class="crumbs"><a href="../materials.html">Materials</a> / Tools</p>
<h1>The pilot's baseline sheet</h1>
<p class="lede">Fill in each number before the pilot, at week 6 and at the end. The change and whether it went the right way are worked out as you type. What you type stays in this browser: nothing is sent anywhere.</p>
<p class="meta"><span>Also as <a href="pilot-baseline.xlsx" download>Excel</a> and <a href="pilot-baseline.csv" download>CSV</a></span><span><a href="git-baseline.py" download>git-baseline.py</a> fills the git rows</span><span><a href="../materials/pilot-templates.html">How a pilot uses it</a></span></p>
</div></header>
<main class="wrap sheetpage" id="sheet" data-rows='{html.escape(json.dumps(data), quote=True)}' data-example='{html.escape(json.dumps(EXAMPLE), quote=True)}'>
<div class="sp-bar">
  <label class="btn btn-ghost sp-load">Load a CSV<input type="file" accept=".csv,text/csv" hidden></label>
  <button class="btn btn-ghost" type="button" data-act="save">Save as CSV</button>
  <button class="btn btn-ghost" type="button" data-act="print">Print</button>
  <button class="btn btn-ghost" type="button" data-act="example" aria-pressed="false">Show an example</button>
  <button class="btn btn-ghost sp-clear" type="button" data-act="clear">Clear</button>
  <p class="sp-score" aria-live="polite">Final against start: <span>nothing to compare yet</span></p>
</div>
<p class="sp-saved" aria-live="polite">What you type is kept in this browser only.</p>
<p class="sp-banner" hidden><b>Example — invented numbers.</b> An imaginary team at the end of its pilot, to show what a finished sheet looks like. Not a real team's result. Your own numbers are kept and come back with <i>Back to my sheet</i>.</p>
<p class="sp-msg" aria-live="polite" hidden></p>
<div class="sp-scroll"><table class="sp-table">
<thead><tr><th scope="col">Metric</th><th scope="col">Better</th><th scope="col">Start</th><th scope="col">Week 6</th><th scope="col">Final</th><th scope="col">Week 6 vs start</th><th scope="col">Final vs start</th><th scope="col">Comment</th></tr></thead>
{"".join(f'<tbody><tr class="sp-group"><th colspan="8" scope="rowgroup">{html.escape(g)}</th></tr>{"".join(sheet_row(i) for i, r in enumerate(ROWS) if r[0] == g)}</tbody>' for g in groups)}
</table></div>
<section class="sp-how prose">
<h2>How to fill it</h2>
<ol class="steps">
<li><b>Weeks 1–2: Start</b><span>Run <code>python3 git-baseline.py --repo . --format sheet &gt; pilot.csv</code> and load the file here: the git rows fill themselves. Fill the rest by hand, and do not change Start afterwards.</span></li>
<li><b>Week 6 and week 13</b><span>The same with <code>--column week6</code> or <code>--column final</code>; or one run with <code>--compare</code> and the day the pilot started, which fills Start and Final at once.</span></li>
<li><b>An honest gap</b><span>A row nobody can measure stays empty, with the reason in Comment. A change in a percentage is shown in points, any other as a per cent of Start.</span></li>
<li><b>Take it with you</b><span>Save as CSV keeps the same columns as <code>pilot-baseline.csv</code>, so the script's <code>--into</code> adds to it, and so does any spreadsheet.</span></li>
</ol>
</section>
</main>
<script src="pilot-baseline.js?v={version("tools/pilot-baseline.js")}" defer></script>
"""
