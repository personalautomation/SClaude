# The process map's page: the model the page's script reads, the commands'
# dock and table, and the printable document.
#
# Part of sclaude/lib/flow/process.py, which re-exports it.

import json

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
import page_asset  # noqa: E402
import process_config, process_diagram, process_model




# Where each command is open, by the words of its "When": the detailed nodes
# a feature may stand on when it shows. Hovering a node lights the commands
# open there.
def _rows(lo, hi):
    return [nid for nid, n in process_model.NODES.items() if lo <= n[1] <= hi]


# A run and a sync come after step 1 and before the cycle ends; production's
# part of the regression map only once it shipped.
_SUB = list(process_model.REGRESSION_NODES) + list(process_model.SYNC_NODES) + list(process_model.PARTS_NODES) \
    + list(process_model.AUTO_NODES)
_PROD = ["r_prod", "prod_ok", "rollback", "hold_ways", "fix_prod"]
WHEN = {
    "always": _rows(0, 34) + _SUB,
    "before the cycle ends": _rows(3, 15) + _SUB,
    "a finished feature": _rows(16, 34) + _PROD,
    "with a pull request": _rows(10, 34) + _SUB,
    "after step 1": _rows(6, 34) + _SUB,
    "once production carried it": _rows(26, 34) + _PROD,
    "production red and carrying it": ["hold_ways"],
    "with friction logged": [nid for nid, n in process_config.all_nodes().items() if "F" in n[5]],
    "at step 4 or done": _rows(11, 34) + _SUB,
    "an epilogue broken off": ["epilogue"],
    "monthly, offered": [],
    "in a session": [nid for nid, n in process_config.all_nodes().items() if n[2] == "session"],
    "with review rounds": ["review", "review_run", "review_close"],
    "a developer's branch": [],
    "a workshop change waiting": ["w_decide"],
}

KIND_WORDS = {
    "start": "where the cycle begins", "end": "where it ends",
    "task": "sclaude does it, no model involved", "session": "the model works here",
    "gate": "a check or a choice: the way on depends on its answer",
    "user": "a person does it", "wait": "waiting for somebody else",
    "hold": "the cycle holds until a person acts",
}
EDGE_WORDS = {
    "": "the flow goes on", "back": "goes back: the work returns to an earlier place",
    "msg": "a message to another lane: one side tells the other", "cmd": "a command a person runs",
}
FLAG_WORDS = {"F": "a friction review follows the session",
              "W": "the session may change sclaude in its workshop",
              "R": "a regression runs here: its own map shows the run and its fixes",
              "S": "main is checked here: its own map shows the merge in and the sync"}


def client_model():
    """What the page's script needs to light and explain: every node and
    edge of the three maps, the commands, and the print sheets' geometry."""
    nodes, edges = {}, {}
    for name, lanes, set_nodes, set_edges in process_config.node_sets():
        lane_names = dict(lanes)
        for nid, (lane, _row, kind, title, text, flags) in set_nodes.items():
            base = process_model.ALIAS.get(nid, nid)
            spec = process_model.SPEC.get(base)
            nodes[nid] = {"t": title, "x": text, "lane": lane_names[lane],
                          "kind": KIND_WORDS.get(kind, kind),
                          "d": process_model.DETAILS.get(base, ""),
                          "spec": " · ".join(spec) if spec else "",
                          "flags": [FLAG_WORDS[f] for f in flags if f in FLAG_WORDS]}
        for i, (a, b, label, kind) in enumerate(set_edges):
            edges["%s:%d" % (name, i)] = {"f": a, "t": b, "l": label, "k": kind,
                                          "w": EDGE_WORDS.get(kind, "")}
    # The overview's blocks that stand for a detailed one:
    # a place lit on one map is lit on every map that has it.
    alias = {}
    for small, big in process_model.ALIAS.items():
        alias.setdefault(big, []).append(small)
    cmds = [{"c": cmd, "v": verb, "w": when, "x": what, "to": process_config.places(target),
             "at": WHEN.get(when, [])} for cmd, verb, when, what, target in process_config.COMMANDS]
    detail = process_diagram.Diagram(*process_config.node_sets()[0])
    sheets = {"w": detail.width, "h": detail.height,
              "cuts": sorted(set([detail.lane_x[lane] for lane, _ in detail.lanes] + [detail.width]))}
    return {"nodes": nodes, "edges": edges, "cmds": cmds, "sheets": sheets, "alias": alias,
            "base": dict(process_model.ALIAS), "proj": projection()}


def projection():
    """Each detailed place as the overview draws it: the places a feature
    stands on (POSITIONS), and the blocks that borrow a detail (ALIAS). A
    place neither has is not on it."""
    out = {}
    for nid in process_config.all_nodes():
        o = process_model.POSITIONS.get(nid) or next((s for s, big in process_model.ALIAS.items() if big == nid), "")
        if o:
            out[nid] = o
    return out


def tiles(diagram, page_w=1010, page_h=640, overlap=36):
    """The detailed map cut into sheets for print, each a window on the one
    drawing (a <use> of its symbol). Neighbouring sheets share a strip of
    `overlap` px: cut one along its dashed line and glue it over the next.
    The page's script cuts them again for the paper and scale chosen; these
    are A4 landscape at 100%, for a page printed with no script."""
    # Columns are cut between lanes, never through one.
    edges = sorted(set([diagram.lane_x[lane] for lane, _ in diagram.lanes] + [diagram.width]))
    starts, start = [], 0
    while True:
        starts.append(start)
        fits = [e for e in edges if start < e <= start + page_w]
        end = fits[-1] if fits else start + page_w
        if end >= diagram.width:
            break
        start = max(end - overlap, start + 1)
    cols = len(starts)
    rows = max(1, -(-(diagram.height - overlap) // (page_h - overlap)))
    out = []
    for r in range(rows):
        for c in range(cols):
            x, y = starts[c], r * (page_h - overlap)
            cuts = []
            if c < cols - 1:
                cut = starts[c + 1] + overlap
                cuts.append('<line x1="%d" y1="%d" x2="%d" y2="%d"/>' % (cut, y, cut, y + page_h))
            if r < rows - 1:
                cuts.append('<line x1="%d" y1="%d" x2="%d" y2="%d"/>'
                            % (x, y + page_h - overlap, x + page_w, y + page_h - overlap))
            glue = []
            if c < cols - 1:
                glue.append("right edge under sheet %d" % (r * cols + c + 2))
            if r < rows - 1:
                glue.append("bottom edge under sheet %d" % ((r + 1) * cols + c + 1))
            out.append(
                '<div class="sheet"><div class="mark"><span>Detailed process — sheet %d of %d '
                '(row %d, column %d)</span><span>%s</span></div>'
                '<svg viewBox="%d %d %d %d"><use href="#sym-%s" width="%d" height="%d"/>'
                '<g class="cut">%s</g></svg></div>'
                % (r * cols + c + 1, rows * cols, r + 1, c + 1,
                   ("glue the " + ", the ".join(glue) + "; the dashed line is the edge of the overlap")
                   if glue else "the last sheet",
                   x, y, page_w, page_h, diagram.name, diagram.width, diagram.height, "".join(cuts)))
    return '<div id="sheets" class="print-only">%s</div>' % "\n".join(out)


def short_command(cmd):
    """A command's name alone, for the pinned list: `sclaude sync <name>` is
    `sync`, `sclaude regression <name> prod` is `regression prod`."""
    words = [w for w in cmd.split()[1:] if not w.startswith(("<", "["))]
    if words:
        return " ".join(words)
    return "continue" if len(cmd.split()) > 1 else "menu"


def commands_dock():
    """The commands' names in a floating list beside the maps, pinned by
    default, so the map and the commands can be read together; they light
    and select as the table's rows do. Only those with a place on a map:
    the menu, the reports and the doctor are in the table alone."""
    shown = [(i, cmd) for i, (cmd, _v, _w, _x, target) in enumerate(process_config.COMMANDS) if target]
    items = "".join('<li data-key="c:%d"><code>%s</code></li>' % (i, process_diagram.esc(short_command(cmd)))
                    for i, cmd in shown)
    return ('<aside id="dock" class="screen-only" style="--n:%d" hidden><div class="dock-head"><b>Commands</b>'
            '<button type="button" class="pin" title="Unpin: the full list stays in section %d" aria-label="Unpin">📌</button>'
            '</div><ul>%s</ul></aside>' % (len(shown), len(SECTIONS), items))


def commands_table():
    rows = []
    for i, (cmd, _verb, when, what, target) in enumerate(process_config.COMMANDS):
        # A place this project's map does not draw is left out.
        shown = process_config.all_nodes()
        lead = ", ".join("where the feature stands" if t == "@here" else process_diagram.esc(shown[t][3])
                         for t in process_config.places(target) if t == "@here" or t in shown)
        rows.append('<tr data-key="c:%d"><td><code>%s</code></td><td>%s</td><td>%s</td><td>%s</td></tr>'
                    % (i, process_diagram.esc(cmd), process_diagram.esc(when), process_diagram.esc(what), lead))
    return ('<table class="cmds"><thead><tr><th>Command</th><th>When</th><th>What it does</th>'
            '<th>Leads to</th></tr></thead><tbody>%s</tbody></table>' % "".join(rows))


# Hover and select, shared by the printed page and a feature's page.
#
# Everything with a data-key takes part: a node ("n:<id>"), an edge
# ("e:<map>:<n>"), a command ("c:<n>", a row of the table or an action of a
# feature's page). What is hovered and what is selected are lit together, a
# union: each lights itself and what it touches — a node its edges and their
# other ends, an edge its two ends, a command the place it leads to, and a
# node the commands open there or leading to it. While anything is lit, the
# rest fades. A click selects; Ctrl (or Cmd) adds to the selection or takes
# away; a click on the one thing selected, Esc or the floating button clears.
INTERACT_SCRIPT = page_asset.read(__file__, "process_interact.js")

# The pinned commands: shown unless unpinned, a choice the browser keeps.
DOCK_SCRIPT = page_asset.read(__file__, "process_dock.js")

# The page's state in its address (process_url.js), on both pages.
URL_SCRIPT = page_asset.read(__file__, "process_url.js")

# The printed page's own choice of paper and scale: the sheets are cut again
# for it, and @page is set to match. The page names the paper itself, so a
# browser's print dialog hides Layout and Paper size: they are chosen here.
PRINT_SCRIPT = page_asset.read(__file__, "process_print.js")

PRINT_BAR = """<div class="printbar screen-only">
<label>Paper <select id="paper"><option value="a4-landscape">A4 landscape</option>
<option value="a4-portrait">A4 portrait</option><option value="a3-landscape">A3 landscape</option>
<option value="a3-portrait">A3 portrait</option></select></label>
<label>Scale <select id="scale"><option value="1">100% — as on screen</option>
<option value="fit">Fit the width — one column of sheets</option><option value="0.85">85%</option>
<option value="0.7">70%</option><option value="0.55">55%</option></select></label>
<button id="print" type="button">Print…</button>
<span class="muted" id="count"></span>
<p class="muted">Recommended: <b>A4 landscape at 100%</b> — the text is as large as on screen and the sheet
is cut between lanes, so each lane stays whole on one sheet; <b>A3 landscape</b>, if a printer takes it, or
<b>70%</b> on A4 need fewer sheets (the count is beside the button), 70% with smaller text. Choose the paper and the scale here: the
page names its paper, so the browser's dialog has no Layout or Paper size, and its own Scale (under More settings)
would only shrink each sheet without making fewer of them. Leave the dialog's margins at Default.</p>
</div>"""


# The printed page's sections, in order: each is a named page (`page: sN`)
# whose running header names it, so a loose sheet says where it belongs.
SECTIONS = ["1. The cycle at a glance", "2. The whole process",
            "3. How a session changes sclaude", "4. The friction review",
            "5. A stage's regression", "6. Main and the branch",
            "7. A feature built in parts", "8. Auto mode: the issues one after another",
            "9. Commands and where they lead"]


def running_heads():
    css = ['@page{@top-right{content:"sclaude — the process";font:9px sans-serif;color:#666}'
           '@bottom-right{content:"page " counter(page);font:9px sans-serif;color:#666}}']
    for n, title in enumerate(SECTIONS, start=1):
        # A CSS string, not JSON: json's \\uXXXX would print as "uXXXX".
        css.append('@page s%d{@top-left{content:"%s";font:600 10px sans-serif;color:#333}}'
                   % (n, title.replace("\\", "\\\\").replace('"', '\\"')))
    return "\n".join(css)


def doc(cfg=None):
    """The printed page: the maps as cfg draws them — a project's own, or,
    with none, the example config's (config.example.json), the cycle a
    typical project runs."""
    with process_model.configured(process_config.example_config() if cfg is None else cfg):
        return _doc()


def _doc():
    detail = process_diagram.Diagram(*process_config.node_sets()[0])
    overview = process_diagram.Diagram(*process_config.node_sets()[1])
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
""" + page_asset.tab_icon("🗺") + """
<title>sclaude Process Map</title>
<meta name="description" content="SClaude's feature cycle as BPMN: who does what, in which order, every way back, and every command with the place it leads to.">
<style>%s
%s</style><style id="pagesize">@page{size:A4 landscape;margin:12mm 9mm 9mm}</style></head><body><main>
<section style="page:s1" id="map-overview">
<h1>sclaude — the process</h1>
<p class="lead">The feature cycle as BPMN: who does what, in which order, and every way back.
Drawn from <code>sclaude/lib/flow/process.py</code>, which tests check against the code; a feature's own copy,
with where it stands lit and its actions, is at <code>http://localhost:3000/__sclaude/flow?f=&lt;feature&gt;</code>.</p>
%s
<p class="muted screen-only">Point at a block, an arrow or a command to see what it is and what it touches;
click to keep it lit, Ctrl-click to add more, Esc to clear.</p>
<h2 class="first">%s</h2>
<div class="card">%s</div>
</section><section style="page:s2" id="map-detail">
<h2>%s</h2>
<p class="muted">Every lane, every check and every way back.</p>
%s
<div class="card screen-only">%s</div>
%s
%s
</section><section style="page:s3" id="map-workshop">
<h2>%s</h2>
<p class="muted">Any session marked W may take this way: it changes sclaude in its tree's workshop, and sclaude
publishes the change once the session ends.</p>
<div class="card">%s</div>
</section><section style="page:s4" id="map-friction">
<h2>%s</h2>
<p class="muted">Every session marked F leads here once it ends: what the safety rules refused it is read by a
session of its own, which lifts a rule, leaves it, puts it off a month, or fixes sclaude.</p>
<div class="card">%s</div>
</section><section style="page:s5" id="map-regression">
<h2>%s</h2>
<p class="muted">Every block marked R runs a stage's suite here: the local one closes steps 2 and 4, the
preview's comes before QA, production's after the ship. Red goes to a fixing session, at most two, or back to
step 4; production is rolled back first.</p>
<div class="card">%s</div>
</section><section style="page:s6" id="map-sync">
<h2>%s</h2>
<p class="muted">Every block marked S checks main here: it is merged in without asking, and a conflict goes to
the sync session.</p>
<div class="card">%s</div>
</section><section style="page:s7" id="map-parts">
<h2>%s</h2>
<p class="muted">A feature split at step 1 stays one issue, one plan, one pull request and one QA, and builds
its parts inside step 2, each shown as it is built. Accepted, the parts become one branch, and the feature goes
on as any other: one pull request into main, reviewed — at that size, in review blocks.</p>
<div class="card">%s</div>
</section><section style="page:s8" id="map-auto">
<h2>%s</h2>
<p class="muted">Above the cycle: the open issues read and ordered once, by their links and a short session's
reading, then each taken through the whole process above — its gates answered by sclaude — before the next starts
from the new main. The trees wait for one clean-up at the end.</p>
<div class="card">%s</div>
</section><section style="page:s9" id="commands">
<h2>%s <button type="button" class="pin pin-head screen-only">📌 Pin</button></h2>
<p class="muted">A feature's action list shows only those that apply to it now. A command lights the place it
leads to; a block lights the commands open there.</p>
%s
</section>
<button id="clear" class="screen-only" type="button" hidden>Clear the selection</button>
%s
</main><script>%s%s%s%s</script></body></html>
""" % (process_diagram.STYLE, running_heads(), process_diagram.LEGEND, process_diagram.esc(SECTIONS[0]), overview.svg(),
       process_diagram.esc(SECTIONS[1]), PRINT_BAR, detail.svg(), detail.svg(symbol=True), tiles(detail),
       process_diagram.esc(SECTIONS[2]), process_diagram.Diagram(*process_config.node_sets()[2]).svg(), process_diagram.esc(SECTIONS[3]), process_diagram.Diagram(*process_config.node_sets()[3]).svg(),
       process_diagram.esc(SECTIONS[4]), process_diagram.Diagram(*process_config.node_sets()[4]).svg(), process_diagram.esc(SECTIONS[5]), process_diagram.Diagram(*process_config.node_sets()[5]).svg(),
       process_diagram.esc(SECTIONS[6]), process_diagram.Diagram(*process_config.node_sets()[6]).svg(),
       process_diagram.esc(SECTIONS[7]), process_diagram.Diagram(*process_config.node_sets()[7]).svg(),
       process_diagram.esc(SECTIONS[8]), commands_table(),
       commands_dock(), INTERACT_SCRIPT.replace("/*MODEL*/", json.dumps(client_model())), PRINT_SCRIPT, DOCK_SCRIPT, URL_SCRIPT)
