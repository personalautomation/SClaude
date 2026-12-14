"""The process map under every choice of settings, for the site's emulator.

The article "ai-development-process-bpmn" shows a config's settings over the
map and redraws it as they change (docs/process-emulator.js). The drawing is
the one a product gets: process.configured with that config. The maps of all
the choices differ by a few blocks, so each distinct block or arrow is kept
once and a map is the list of its pieces. Built by build.py beside the process
map; tests/process.py fails on a stale copy.
"""

import itertools
import json
import re

import process

NAME = "process_configs.json"

# A map's key is these settings' values joined with "|", in this order, which
# the script reads with the maps.
ORDER = ["review", "preview", "qa", "previewTests", "merge", "ship", "prodTests", "auto"]


# What auto mode changes inside a step that stays on the map.
AUTO = {"plan": " In auto mode nobody is asked: the plan is taken as approved.",
        "code": " In auto mode the step closes without the question, once the checks are green."}


def settings():
    """Every choice that draws a map of its own. What a setting makes
    meaningless is given its one value: no preview, no QA and no tests on it;
    nothing shipped, no tests after it; auto mode answers QA and the merge.
    Where the review runs is not asked: it changes one badge, so here it is
    on or off."""
    out = []
    on_preview = [("on", qa, tests) for qa in ("github", "auto", "auto-own", "none") for tests in ("on", "off")]
    released = [("ask", "on"), ("ask", "off"), ("auto", "on"), ("auto", "off"), ("off", "off")]
    for review, stage, merge, (ship, prod), auto in itertools.product(
            ("github", "off"), on_preview + [("off", "none", "off")],
            ("github", "both", "auto"), released, ("off", "on")):
        if auto == "on" and (stage[1] not in ("auto", "none") or merge != "auto" or ship == "ask"):
            continue
        out.append(dict(zip(ORDER, (review,) + stage + (merge, ship, prod, auto))))
    return out


def config(s):
    """The example config with these settings, as process_config reads it."""
    cfg = process.example_config()
    cfg.update(review=s["review"], merge=s["merge"], ship=s["ship"],
               previewRegression="full" if s["previewTests"] == "on" else "none",
               prodRegression="full" if s["prodTests"] == "on" else "none", _autoRun=s["auto"] == "on")
    if s["qa"] == "none":
        cfg["board"] = {}
    else:
        cfg["qa"] = s["qa"]
    if s["preview"] == "on":
        cfg["_integrations"] = ["vercel"]
    else:
        cfg["_integrations"], cfg["deploy"] = [], {"prod": "the product's own command"}
    return cfg


def style():
    """The map's own rules and light colours, for the shadow root it is shown in."""
    css = process.STYLE
    colours = re.search(r":root\{(.*?)\}", css, re.S).group(1)
    rules = css[css.index("svg.map{display"):css.index(".node.here .shape")]
    return ":host{%s}\n%s.edge path.hit{stroke:transparent}\n" % (colours, rules)


def text():
    pieces, notes, maps = {}, {}, {}

    def drawn(name, auto=False):
        def note(match):
            nid = process.ALIAS.get(match.group(1), match.group(1))
            said = process.DETAILS.get(nid, "") + (AUTO.get(nid, "") if auto else "")
            return match.group(0) + (' data-d="%d"' % notes.setdefault(said, len(notes)) if said else "")

        svg = re.sub(r'data-node="([^"]+)"', note, process.diagram(name).svg())
        return [pieces.setdefault(p, len(pieces)) for p in re.split(r'(?=<g class="(?:edge|node) )', svg)]

    for s in settings():
        with process.configured(config(s)):
            maps["|".join(s[k] for k in ORDER)] = [drawn(name, s["auto"] == "on") for name in ("overview", "detail")]
    with process.configured(process.example_config()):
        queue = drawn("auto")
    return json.dumps({"style": style(), "pieces": list(pieces), "notes": list(notes),
                       "queue": queue, "order": ORDER, "maps": maps}, ensure_ascii=False, separators=(",", ":")) + "\n"
