# keepawake's Telegram bot — the state of the steps' sessions: which claude
# runs where, how full its cache is, and the list of features with what each is
# doing.
#
# Part of the bot that keepawake/telegramd.py runs.

import datetime
import glob
import json
import logging
import os
import re
import shlex
import subprocess
import tempfile
import threading
import time

import statusline
from keepawake.i18n import t
from keepawake import asks, cycle_table, menus, notices, processes, project_config, repos, shell, status_report, topics


log = logging.getLogger("keepawake")


# --- the state of steps' sessions --------------------------------------------


# One answer serves a press: a card asks for the sessions several times over
# (its session, the one in its worktree, its state), and each ask is a Node
# process.
AGENTS_FRESH = 3
_AGENTS = {"at": 0.0, "list": [], "ok": False}


def agents():
    # Live claude sessions, interactive and background. It needs no terminal, so
    # it is available to the daemon too. Empty on any trouble: no claude, no
    # answer, broken JSON — the card simply will not show the state.
    now = time.time()
    if now - _AGENTS["at"] < AGENTS_FRESH:
        return _AGENTS["list"]
    out = shell.run("claude agents --json", timeout=20)
    try:
        data = json.loads(out)
    except ValueError:
        data = None
    # ok: whether Claude Code answered — an empty list is then no sessions,
    # not a call that failed.
    _AGENTS.update(at=time.time(), list=data if isinstance(data, list) else [],
                   ok=isinstance(data, list))
    return _AGENTS["list"]


def session_state(session_id, cache=None):
    # What a step's session is busy with: working / blocked / idle, or empty if
    # there is none.
    #
    # cache is a list already obtained from agents(): the call shells out with a
    # timeout, and there is no reason to ask once per feature where there are
    # several. Whoever iterates the list passes it; for a single question it can
    # be left out.
    if not session_id:
        return ""
    for a in (agents() if cache is None else cache):
        if isinstance(a, dict) and a.get("sessionId") == session_id:
            return a.get("state") or a.get("status") or "idle"
    return ""


# Where Claude Code keeps each session's transcript, a directory per project.
CLAUDE_PROJECTS = os.path.expanduser("~/.claude/projects")


def feature_busy(repo, slug):
    """Why the feature is at work, in words, or "" when it is free: its
    session in any state but idle, its orchestrator alive and waiting on a
    question, or sclaude running a regression for it, proved by the live
    sclaude that runs it (regression_alive: the run's own pid in the state,
    or the regression queue's holder). Between steps there is no
    session, and a second orchestrator would be two conversations about one
    thing all the same. Only what a live process proves stops Continue: a
    guess by time alone, as the card may show, would hold the person back
    with nothing running."""
    if asks.pending_ask(os.path.join(asks.ask_dir(repo), "ask", slug)):
        return t("feat.busy")
    session, _step = feature_session(repo, slug)
    if session and session_state(session) not in ("", "idle"):
        return t("feat.busy")
    data = feature_state(repo, slug)
    for stage, run in sorted((data.get("regression") or {}).items()):
        if regression_alive(slug, stage, run):
            return t("feat.busyregr", stage=status_report.escape(stage))
    return ""


def cache_left(session_id, now=None):
    """Seconds the session's prompt cache has left — 0 once it has expired —
    or None when its transcript says nothing. The same reckoning as the
    status line's: the last request's time plus the TTL it was written with."""
    if not session_id:
        return None
    paths = glob.glob(os.path.join(CLAUDE_PROJECTS, "*",
                                   glob.escape(session_id) + ".jsonl"))
    last = statusline.last_request(paths[0]) if paths else None
    if not last:
        return None
    when, _usage, ttl = last
    return max(0, when + ttl - (time.time() if now is None else now))


def cache_note(session_id):
    """The card's line on the session's cache, "" when nothing is known."""
    left = cache_left(session_id)
    if left is None:
        return ""
    if not left:
        return t("feat.cachegone")
    return t("feat.cache", m=int((left + 59) // 60))


def state_path(wt):
    """A feature's state.json, in the old .feature/ when an older sclaude
    still runs the tree: layout_migrate leaves it there until that sclaude is
    done, and the feature went missing from the bot meanwhile."""
    new = os.path.join(wt, ".sclaude/local/feature", "state.json")
    old = os.path.join(wt, ".feature", "state.json")
    return new if os.path.exists(new) or not os.path.exists(old) else old


def feature_state(repo, slug):
    # A feature's whole state — the very file with which the orchestrator ties
    # the steps together. An empty dictionary if there is no feature: the card
    # will then show what it knows from the table.
    path = state_path(topics.feature_wt(repo, slug))
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def feature_session(repo, slug):
    # The session id of the feature's current step, and the step itself.
    #
    # Past the four steps — the epilogue, the retrospective — a session is
    # kept elsewhere than under steps, and a feature with one open read as
    # having none: "not running", and Continue free to open a second
    # conversation beside it. A live Claude session working in the feature's
    # worktree is the feature's, whatever the state names.
    data = feature_state(repo, slug)
    step = data.get("step") or ""
    # A regression's fix session open now is what works, beside the step's
    # own conversation left idle in the same worktree.
    _stage, fix = fix_open(data)
    if fix and session_state(fix):
        return fix, step
    node = (data.get("steps") or {}).get(step) or {}
    session = node.get("session") or ""
    if not session or not session_state(session):
        # The session after the steps that is open now, by its own record:
        # the epilogue's conversation stays open beside the retrospective in
        # the same worktree, and the first one found there drew the card idle
        # while the retrospective worked.
        _place, after = after_open(data)
        if after and session_state(after):
            return after, step
        live = session_in(topics.feature_wt(repo, slug))
        session = live or session
    return session, step


def _when(text):
    try:
        when = datetime.datetime.fromisoformat(text or "")
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else None


def run_open(run):
    """A run not ended, or taken up again after its end (session_runs'
    resumed), and not closed by sclaude (done): the process map's rule,
    _open in process_position.py, so the card and the map agree."""
    if not run or run.get("done"):
        return False
    resumed, ended = _when(run.get("resumed")), _when(run.get("finished"))
    return not ended or bool(resumed and resumed > ended)


def _last_run(runs):
    return runs[-1] if isinstance(runs, list) and runs and isinstance(runs[-1], dict) else {}


def last_open(data, place):
    """The session of <place>'s last run in the state while that run is open
    (run_open), and when it began or was taken up; ("", None) when not."""
    last = _last_run((data.get(place) or {}).get("runs"))
    if not (last.get("session") and run_open(last)):
        return "", None
    return last["session"], _when(last.get("resumed")) or _when(last.get("started"))


def demo_open(data):
    """The session recording a demo (the state's `demo` runs: demo_refresh,
    a part's demo) while it is open; "" when none is."""
    return last_open(data, "demo")[0]


def after_open(data):
    """The session after the four steps (the cycle table's AFTER: the sync,
    the epilogue, the retrospective) whose last run is open (run_open), as
    (its place, its session); of several, the one begun or taken up last;
    ("", "") when none is."""
    best = (None, "", "")
    for place in (a["name"] for a in cycle_table.steps.AFTER):
        session, when = last_open(data, place)
        if not session:
            continue
        if best[0] is None or (when and when >= best[0]):
            best = (when or best[0], place, session)
    return best[1], best[2]


def feature_place(repo, slug):
    """Where the feature stands, as far as its card is drawn by it: the step,
    and past the steps the session after them that is open. The card is
    drawn again when this changes, not only when its session's state does:
    a step that followed another with the same state left the old step on
    the card."""
    data = feature_state(repo, slug)
    place, _session = after_open(data)
    return "%s/%s" % (data.get("step") or "", place)


def session_in(wt):
    """The id of a live Claude session working in the worktree, or "": one
    not idle before an idle one, which a conversation left open beside the
    working one is."""
    if not wt:
        return ""
    root = os.path.realpath(wt)
    found = []
    for a in agents():
        cwd = os.path.realpath(a.get("cwd") or "") if isinstance(a, dict) else ""
        if (cwd == root or cwd.startswith(root + os.sep)) and a.get("sessionId"):
            found.append(a)
    busy = [a for a in found if (a.get("state") or a.get("status") or "idle") != "idle"]
    return (busy or found or [{}])[0].get("sessionId") or ""


def fix_open(data):
    """(stage, session) of a regression's fix session that sclaude has open
    (its last fix_status word is `open`, as _fix_open in process_position.py
    reads it), ("", "") when none is."""
    for stage, run in sorted((data.get("regression") or {}).items()):
        if not isinstance(run, dict):
            continue
        words = str(run.get("fix_status") or "").split()
        if words and words[-1] == "open" and run.get("fix_session"):
            return stage, run["fix_session"]
    return "", ""


# How long a session just started or taken up again counts as working while
# Claude Code still calls it idle, or does not list it yet: its first prompt
# is on its way. Without it the card said "idle" three seconds after a fix
# session opened.
FRESH_START = 60
# How long sclaude's own word that something runs is believed: the process
# map's three hours (_recent in process_position.py). A run killed leaves
# its "running" behind.
BELIEVED = 3 * 3600
# The machine-wide regression queue's holder note (lock_take in
# sclaude/lib/core/lock.sh, beside DEV_REGISTRY's .regression.lock): "<slug>,
# the <stage> regression, since HH:MM (pid N)", as regression_run in
# sclaude/lib/ship/regression.sh names the holder. A live pid there that runs
# sclaude is a run alive; Ctrl-C or a closed terminal leaves the note behind,
# its pid dead or, later, another process's (_is_sclaude).
REGRESSION_HOLDER = os.path.join(
    os.environ.get("SCLAUDE_DEV_REGISTRY") or os.path.expanduser("~/.claude/sclaude/dev"),
    ".regression.lock.holder")
HOLDER_NOTE = re.compile(r"^(?P<slug>.+), the (?P<stage>\S+) regression, since .* \(pid (?P<pid>\d+)\)$")


def regression_held(slug, stage):
    """Whether the regression queue is held, by a live pid, for this
    feature's stage."""
    try:
        with open(REGRESSION_HOLDER, encoding="utf-8") as fh:
            m = HOLDER_NOTE.match(fh.readline().strip())
    except OSError:
        return False
    return bool(m) and m.group("slug") == slug and m.group("stage") == stage \
        and processes.alive(m.group("pid")) and _is_sclaude(m.group("pid"))


def regression_alive(slug, stage, run):
    """Whether a regression the state calls running is: the sclaude that
    runs it (`regression.<stage>.pid`, written as it starts) alive, or the
    queue held for it by a live sclaude. A run killed with Ctrl-C or a
    closed terminal leaves "running" behind, and its pid dead or, later,
    another process's."""
    if not (isinstance(run, dict) and run.get("status") == "running"):
        return False
    pid = str(run.get("pid") or "")
    if pid.isdigit() and processes.alive(pid) and _is_sclaude(pid):
        return True
    return regression_held(slug, stage)


def _is_sclaude(pid):
    """Whether pid runs sclaude (notices.sclaude_args)."""
    return bool(notices.sclaude_args(pid))


def _ago(text, now):
    when = _when(text)
    return now - when.timestamp() if when else None


def started_lately(data, now=None):
    """Whether the feature's session was started or taken up again less
    than FRESH_START ago: the step's last run, an open run after the steps,
    or an open fix session."""
    now = time.time() if now is None else now
    times = []
    node = (data.get("steps") or {}).get(data.get("step") or "") or {}
    for runs in [node.get("runs")] + [(data.get(a["name"]) or {}).get("runs")
                                      for a in cycle_table.steps.AFTER]:
        last = _last_run(runs)
        if run_open(last):
            times.append(last.get("resumed") or last.get("started"))
    stage, _fix = fix_open(data)
    if stage:
        times += str(data["regression"][stage].get("fix_started") or "").split()[-1:]
    ages = [_ago(x, now) for x in times]
    return any(age is not None and 0 <= age < FRESH_START for age in ages)


def sclaude_busy(repo, slug, data=None, now=None):
    """What sclaude itself is doing for the feature with no session at
    work, in words; "" when nothing. A regression or a local review pass
    runs for twenty minutes and more, and the card said "no session is open,
    press Continue" all that while. In order: the process its widget shows
    (processes.py's record, kept with widgets on) while a process that
    printed for it lives — its caption, HTML already; a regression running
    by the state while a live sclaude proves it (regression_alive: the
    run's own pid in the state, or the regression queue held for it); the local
    review running by the state; the orchestrator alive and asking a
    question (asks.pending_ask)."""
    now = time.time() if now is None else now
    channel = os.path.join(asks.ask_dir(repo), "ask", slug)
    rec = processes.load(channel).get("open") or {}
    live = any(processes.alive(p) for p in rec.get("pids") or [])
    if rec.get("caption") and live:
        return rec["caption"]
    data = feature_state(repo, slug) if data is None else data
    for stage, run in sorted((data.get("regression") or {}).items()):
        # "running" is left behind by a run killed with Ctrl-C or a closed
        # terminal: believed only while a live process stands behind it.
        if regression_alive(slug, stage, run):
            return t("feat.sclauderegr", stage=status_report.escape(stage))
    # The local review's mark is a time alone, cleared by its trap; three
    # hours stand in for a pid where a kill skipped the trap.
    age = _ago(((data.get("review") or {}).get("local") or {}).get("running"), now)
    if age is not None and age < BELIEVED:
        return t("feat.sclaudereview")
    if asks.pending_ask(channel):
        return t("feat.sclaudeask")
    return ""


# What card_status starts the words of sclaude_busy with.
BUSY = "sclaude:"


def steps_done(label):
    """Whether sclaude's label says the steps are over ("4/7 done, …",
    "steps done, shipping to production", "all done"; step_label in
    steps.sh)."""
    return " done" in label or label.startswith("all done")


def state_word(state, done):
    """The i18n key of a card's line on its session: Claude Code names the
    states its own way and adds to them — "waiting" is a session that asks
    the person something — and a state not known here is still an open
    session, never "none is open"."""
    if not state:
        return "feat.nosessiondone" if done else "feat.nosession"
    return {"working": "feat.working", "busy": "feat.working", "blocked": "feat.blocked",
            "waiting": "feat.blocked"}.get(state, "feat.idle")


def card_status(repo, slug, session=None, data=None):
    """What the feature's card says it is doing — the value it is drawn
    from and the one check_card_states compares, so the card changes when
    sclaude's own work starts and ends: the session's state; "working" for
    one idle or not listed yet within FRESH_START of its start; BUSY and
    sclaude_busy's words where no session works and sclaude does."""
    if not repo:
        return ""
    if session is None:
        session = feature_session(repo, slug)[0]
    state = session_state(session)
    data = feature_state(repo, slug) if data is None else data
    # A demo's recording (demo_refresh's, a part's) works in the worktree too,
    # and read as the step's own: the card said "6/7 epilogue · the step is
    # running" for the eight minutes before the epilogue began.
    if state and session == demo_open(data):
        return BUSY + t("feat.sclaudedemo")
    if state not in ("", "idle"):
        return state
    if session and started_lately(data):
        return "working"
    busy = sclaude_busy(repo, slug, data)
    return BUSY + busy if busy else state


def feature_links(repo, slug, data=None):
    # The feature's issue and pull request. The numbers here are exact — the
    # orchestrator put them there itself — so there is no need to parse a
    # commit's text as in the repository's card.
    #
    # The issue first: it holds the statement of what all this is being done
    # for, whereas the PR appears only at the third step and until then simply
    # does not exist.
    slug_gh = repos.gh_slug(repo)
    if not slug_gh:
        return []
    data = feature_state(repo, slug) if data is None else data
    links = []
    issue = data.get("issue")
    if issue:
        links.append((t("repo.issue", n=issue),
                      "https://github.com/%s/issues/%s" % (slug_gh, issue)))
    pr = data.get("pr")
    if pr:
        links.append((t("repo.pr", n=pr),
                      "https://github.com/%s/pull/%s" % (slug_gh, pr)))
    return links


# Windows' own launchers: the service's PATH has no Windows directories in
# it. wt.exe is given wsl.exe by its Windows name: what runs in the tab is
# resolved by Windows, which knows no /mnt/c.
CMD_EXE = "/mnt/c/Windows/System32/cmd.exe"
WSL_EXE = "/mnt/c/Windows/System32/wsl.exe"
# How long a tab has to take its script before it counts as not opened.
TAB_WAIT = 10


_TERMINAL = []


def windows_terminal():
    """(wt.exe, the distribution's name) on a WSL laptop with Windows
    Terminal; None elsewhere. Kept once found — neither changes under the
    bot — and asked again while not: at the bot's start interop may not
    answer yet.

    wt.exe is the signed-in user's, from their %LOCALAPPDATA% — with two
    Windows profiles a glob over C:\\Users could take the other's. The
    distribution's name from the root's Windows path (\\\\wsl.localhost\\<name>\\):
    the service has no WSL_DISTRO_NAME."""
    if _TERMINAL:
        return _TERMINAL[0]
    if not os.path.exists(WSL_EXE) or not os.path.exists(CMD_EXE):
        return None

    def out(argv):
        try:
            return subprocess.run(argv, capture_output=True, text=True, cwd="/mnt/c",
                                  timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    local = out([CMD_EXE, "/c", "echo %LOCALAPPDATA%"])
    wt = os.path.join(out(["wslpath", "-u", local]) if local[1:2] == ":" else "",
                      "Microsoft", "WindowsApps", "wt.exe")
    root = out(["wslpath", "-w", "/"])
    distro = root.rstrip("\\").rsplit("\\", 1)[-1]
    if not (os.path.isabs(wt) and os.path.lexists(wt) and root.startswith("\\\\") and distro):
        return None
    _TERMINAL.append((wt, distro))
    return _TERMINAL[0]


def start_sclaude(repo, args):
    # A press on the phone does what the laptop's terminal does: sclaude runs
    # in a tab of its own in Windows Terminal, as if typed there. A step's
    # conversation needs a terminal (run_step refuses one without), and the
    # tab is it; its questions still come to the chat (`ask` reads the
    # channel beside the terminal), and SCLAUDE_FROM_PHONE makes what only
    # the tab would show give way to them (`person_at_terminal` in ui.sh).
    # The tab stays open on a shell when sclaude ends, like a terminal it was
    # typed into.
    #
    # The command goes through a script rather than wt.exe's command line:
    # wt.exe splits its own arguments at `;`, and a feature's name typed on
    # the phone may hold one (the tab's title loses it). From a Windows
    # directory: wt.exe and wsl.exe complain about a cwd inside WSL.
    #
    # wt.exe returns at once whatever becomes of the tab, so the tab counts
    # as opened when its script is gone — its first line removes it, in a
    # second or two, TAB_WAIT at most. A script nobody took is taken back,
    # and sclaude starts in the background as it does without Windows
    # Terminal, where a step stops for want of a terminal, saying so. All of
    # it on a thread of its own: the bot has to be back at getUpdates within
    # seconds, and the menu page's lock is held around the press.
    threading.Thread(target=_start, args=(repo, args), daemon=True).start()


def _start(repo, args):
    line = "sclaude " + " ".join(shlex.quote(a) for a in args)
    term = windows_terminal()
    if term:
        fd, script = tempfile.mkstemp(prefix="sclaude-tab-", suffix=".sh")
        with os.fdopen(fd, "w") as fh:
            fh.write('rm -f "$0"\nPATH=%s:$PATH\ncd %s || exit\nprintf \'📱 %%s\\n\' %s\n'
                     'SCLAUDE_FROM_PHONE=1 %s\nexec bash -i\n'
                     % (shlex.quote(shell.LOCAL_BIN), shlex.quote(repo), shlex.quote(line), line))
        title = (args[-1] if args else "sclaude").replace(";", ",")
        try:
            subprocess.Popen([term[0], "-w", "0", "new-tab", "--title", "📱 " + title,
                              "wsl.exe", "-d", term[1], "--", "bash", "-i", script],
                             cwd="/mnt/c", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            log.warning("no tab for %s: %s", line, exc)
            deadline = 0
        else:
            deadline = time.time() + TAB_WAIT
        while os.path.exists(script) and time.time() < deadline:
            time.sleep(0.2)
        try:
            os.unlink(script)
            log.warning("the tab for %s did not open", line)
        except FileNotFoundError:
            log.info("started %s in %s, in a tab", line, repo)
            return
    shell.run("cd %s && setsid %s < /dev/null > /dev/null 2>&1 &" % (shlex.quote(repo), line),
              timeout=15)
    log.info("started %s in %s", line, repo)


def feature_card(name, slug, feats=None, slim=False):
    # slim: the card's words beside its widget (card_view), which shows the
    # step and the session itself — without them here.
    if feats is None:
        feats, _ = repos.features_of_name(name)
    row = next((r for r in feats if r[0] == slug), None)
    if not row:
        return t("feat.gone", slug=status_report.escape(slug))
    repo = repos.repo_path(name)
    session, _step = feature_session(repo, slug) if repo else ("", "")
    # Read once for the card's two uses of it.
    data = feature_state(repo, slug) if repo else {}
    state = card_status(repo, slug, session, data)
    if state.startswith(BUSY):
        note = t("feat.sclaude", what=state[len(BUSY):])
    else:
        note = t(state_word(state, steps_done(row[1])))
        # How long the open session stays cheap to go on with: on the page,
        # drawn anew at each press. A card in the chat would keep the minutes
        # it was drawn with.
        if state and menus.ON_PAGE:
            note += cache_note(session)
    links = repos.links_line(feature_links(repo, slug, data)) if repo else ""
    if slim:
        return t("feat.cardslim", repo=status_report.escape(name), slug=status_report.escape(slug),
                 wt=status_report.escape(row[2] or "—"), links=links)
    return t("feat.card", repo=status_report.escape(name), slug=status_report.escape(slug),
             step=status_report.escape(row[1]), wt=status_report.escape(row[2] or "—"), session=note,
             links=links)


# How many features get buttons. Eight: more rows do not fit on a phone's
# screen, and below them there are still "new feature" and three exits. Those
# that did not fit are named in a line in repo_text — they must not disappear
# from the chat.
FEATURE_BUTTONS = 8


def features_screen(name, note=""):
    """The repository's list of features, its text (note added) and its
    buttons, from one `sclaude status`: each is a run of sclaude, and the
    text and the buttons asked for it once each."""
    feats, _ = repos.features_of_name(name)
    return repos.repo_text(name, feats) + note, features_keyboard(name, feats)


def features_keyboard(name, feats=None):
    # The second level: the selected repository's features, a button each.
    # The step and the actions on a feature are on its card, in its topic, and
    # the button takes it there (the topic: callback).
    rows = []
    if feats is None:
        feats, _ = repos.features_of_name(name)
    for slug, step, _wt in feats[:FEATURE_BUTTONS]:
        label = "%s — %s" % (slug, step)
        # We cut shorter than before. Telegram splits a row between buttons
        # evenly by their number rather than by the text's length, so a lone cog
        # will take half the row however briefly it is labelled. A short label on
        # the left does not change that — but it does stop the label being
        # truncated beyond recognition at half width.
        # Telegram refuses the whole keyboard for one button over 64 bytes.
        # The remembered repository may be left out of the data — the press
        # finds it again; any other, and a feature longer still, get a button
        # that does nothing rather than vanish from a list that counts them.
        data = "topic:%s:%s" % (name, slug)
        if len(data.encode("utf-8")) > 64 and name == os.path.basename(repos.repo_choice()):
            data = "topic::" + slug
        if len(data.encode("utf-8")) > 64:
            # Still listed, as the header counts it: open it from the terminal.
            data = "noop"
        rows.append([{"text": label[:60], "callback_data": data}])
    rows.append([{"text": t("feat.new"), "callback_data": "newfeat:" + name}])
    rows.append([{"text": t("cfg.button"), "callback_data": project_config.cfg_data("cfg", name)}])
    # Two exits, not one. "To the repositories" is a step one level up within
    # the section; "Back" goes to the main menu, which is where people arrive
    # here from with the Sclaude button. Without the second the way out was
    # roundabout: features → repositories → Settings, that is into a neighbouring
    # branch rather than back where they came from.
    rows.append([{"text": t("repo.refresh"), "callback_data": "repo:" + name},
                 {"text": t("repo.torepos"), "callback_data": "svc_repos"}])
    rows.append([{"text": t("menu.back"), "callback_data": "menu_back"}])
    return rows
