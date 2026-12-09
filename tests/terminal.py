#!/usr/bin/env python3
#
# The terminal recording (sclaude/lib/core/terminal.sh) and its playback
# (term_render.py).
#
# Guarded here:
#
#   * a run at a terminal is recorded, keeps its arguments and its exit status,
#     and records once — a re-executed run goes on in the same file;
#   * no terminal, or SCLAUDE_TERM=off, records nothing;
#   * a feature lists each run once, and only while a run is recorded;
#   * playback gives the text a terminal would hold: a line redrawn in place
#     is one line, the scrollback survives a clear of it, a Claude session
#     that ran in place is one line naming it, and a feature's runs come out
#     in the order they started, each under a heading.
#
# Run it with: python3 tests/terminal.py
import json
import os
import pty
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")

failures = []


def check(name, got, want):
    if got != want:
        failures.append((name, want, got))


def in_pty(argv, env, timeout=30):
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(argv[0], argv, env)
    text = b""
    start = time.time()
    while True:
        try:
            r, _, _ = select.select([fd], [], [], 0.2)
            if r:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                text += chunk
        except OSError:
            break
        if time.time() - start > timeout:
            os.kill(pid, signal.SIGKILL)
            break
    _, status = os.waitpid(pid, 0)
    return text.decode(errors="replace"), os.waitstatus_to_exitcode(status)


tmp = tempfile.mkdtemp()
# Outside any repository: inside one the recording goes to its .sclaude folder
# rather than the HOME below, and this bench would write into the real tree.
os.chdir(tmp)
try:
    home = os.path.join(tmp, "home")
    os.makedirs(home)
    term_dir = os.path.join(home, ".claude", "sclaude", "terminal")

    # A stand-in for sclaude: records, re-executes itself once as an update
    # would, and prints what it was given.
    prog = os.path.join(tmp, "prog")
    with open(prog, "w") as fh:
        fh.write(r'''#!/usr/bin/env bash
source "%s/core/terminal.sh"
term_record "$@"
if [[ -z "${AGAIN:-}" ]]; then export AGAIN=1; exec "$0" "$@"; fi
echo "args=[$1][$2] rec=${SCLAUDE_TERM:-none}"
exit 5
''' % LIB)
    os.chmod(prog, 0o755)

    env = dict(os.environ, HOME=home)
    env.pop("SCLAUDE_TERM", None)

    def recordings():
        if not os.path.isdir(term_dir):
            return []
        return sorted(os.listdir(term_dir))

    # --- at a terminal: recorded, arguments and exit status intact ---
    # An old recording left readable, from before the directory was closed.
    os.makedirs(term_dir)
    os.chmod(term_dir, 0o755)
    old_rec = os.path.join(term_dir, "00000000-000000-1.log")
    with open(old_rec, "w") as fh:
        fh.write("old\n")
    os.chmod(old_rec, 0o644)
    was = os.umask(0o022)
    try:
        text, rc = in_pty([prog, "a b", "c'd"], env)
    finally:
        os.umask(was)
    check("tty-dir-private", oct(os.stat(term_dir).st_mode & 0o777), "0o700")
    check("tty-old-closed", oct(os.stat(old_rec).st_mode & 0o777), "0o600")
    os.remove(old_rec)
    for name in recordings():
        check("tty-recording-private", oct(os.stat(os.path.join(term_dir, name)).st_mode & 0o777), "0o600")
    check("tty-status", rc, 5)
    check("tty-args", "args=[a b][c'd]" in text, True)
    check("tty-one-recording", len(recordings()), 1)
    if recordings():
        with open(os.path.join(term_dir, recordings()[0]), errors="replace") as fh:
            body = fh.read()
        check("tty-recorded-output", "args=[a b][c'd]" in body, True)
        check("tty-names-itself", "rec=" + os.path.join(term_dir, recordings()[0]) in text, True)

    # --- $SHELL is not bash: the arguments still arrive whole ---
    # script hands its command to $SHELL; dash, like fish, reads none of the
    # $'...' quoting bash's printf %q writes for a newline.
    shutil.rmtree(term_dir, ignore_errors=True)
    text, rc = in_pty([prog, "x\ny", "it's"], dict(env, SHELL="/bin/sh"))
    check("sh-status", rc, 5)
    check("sh-args", "args=[x\r\ny][it's]" in text, True)
    check("sh-launcher-gone", [n for n in os.listdir(os.environ.get("TMPDIR", "/tmp"))
                               if n.startswith("sclaude-term.")], [])

    # --- no terminal, or switched off: nothing recorded ---
    shutil.rmtree(term_dir, ignore_errors=True)
    p = subprocess.run([prog, "x"], env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=30)
    check("no-tty-status", p.returncode, 5)
    check("no-tty-unrecorded", "rec=none" in p.stdout, True)
    text, rc = in_pty([prog, "x"], dict(env, SCLAUDE_TERM="off"))
    check("off-status", rc, 5)
    check("off-unrecorded", recordings(), [])

    # --- a feature lists each run once ---
    wt = os.path.join(tmp, "wt")
    os.makedirs(os.path.join(wt, ".sclaude/local/feature"))
    script = r'''
source "%s/core/terminal.sh"
SCLAUDE_TERM=/r/one.log term_attach "%s"
SCLAUDE_TERM=/r/one.log term_attach "%s"
SCLAUDE_TERM=/r/two.log term_attach "%s"
SCLAUDE_TERM=off term_attach "%s"
SCLAUDE_TERM= term_attach "%s"
''' % ((LIB,) + (wt,) * 5)
    p = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    with open(os.path.join(wt, ".sclaude/local/feature", "terminal")) as fh:
        check("attach-once-each", fh.read().split(), ["/r/one.log", "/r/two.log"])

    # --- the marks around a session in place: only in a recorded run ---
    marks = r'''
source "%s/core/terminal.sh"; source "%s/core/pane.sh"
SCLAUDE_TERM=/r/x.log term_skip begin "$(claude_args_session --model opus --session-id 0123abcd-ef)"
echo
SCLAUDE_TERM=/r/x.log term_skip end
echo
SCLAUDE_TERM=off term_skip begin 0123
''' % (LIB, LIB)
    text, _ = in_pty(["bash", "-c", marks], env)
    check("marks-begin", "\x1b]7771;sclaude-skip;begin;0123abcd-ef\x07" in text, True)
    check("marks-end", "\x1b]7771;sclaude-skip;end\x07" in text, True)
    check("marks-off", text.count("sclaude-skip"), 2)
    p = subprocess.run(["bash", "-c", marks], capture_output=True, text=True, timeout=30)
    check("marks-not-to-a-pipe", "sclaude-skip" in p.stdout, False)

    # --- playback ---
    rec = os.path.join(tmp, "rec")
    os.makedirs(rec)
    run = os.path.join(rec, "20261009-100000-1.log")
    later = os.path.join(rec, "20261009-100500-2.log")

    def recording(path, started, body):
        with open(path, "wb") as fh:
            fh.write(('Script started on %s [COMMAND="x" TERM="xterm" TTY="/dev/pts/1" '
                      'COLUMNS="80" LINES="10"]\n' % started).encode())
            fh.write(body)
            fh.write(b'\nScript done on %s [COMMAND_EXIT_CODE="0"]\n' % started.encode())

    lines = b"".join(b"line %d\r\n" % i for i in range(1, 31))
    recording(run, "2026-10-09 10:00:00+01:00",
              b"start\r\n" + lines + b"spin 1\r\x1b[Kspin 2\r\x1b[Kspin done\r\n"
              b"\x1b[3J\x1b[?1049halt screen\r\n\x1b[?1049l"
              b"\x1b]7771;sclaude-skip;begin;0123abcd-ef\x07\x1b[2Jsession screen\r\n"
              b"\x1b]7771;sclaude-skip;end\x07the end\r\n")
    recording(later, "2026-10-09 10:05:00+01:00",
              b"second run\r\n\x1b]7771;sclaude-skip;begin;99\x07still running\r\n")
    with open(os.path.join(wt, ".sclaude/local/feature", "terminal"), "w") as fh:
        fh.write(later + "\n" + run + "\n" + os.path.join(rec, "gone.log") + "\n")
    script = r'''
LIB="%s"
source "$LIB/core/terminal.sh"
term_render "%s"
''' % (LIB, wt)
    p = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
    out = os.path.join(wt, ".sclaude/local/feature", "terminal.txt")
    check("render-prints-path", p.stdout.strip(), out)
    text = open(out).read() if os.path.exists(out) else ""
    check("render-scrollback-kept", "line 1\n" in text and "start\n" in text, True)
    check("render-redraw-is-one-line", "spin done" in text and "spin 1" not in text, True)
    check("render-alt-screen-kept", "alt screen" in text, True)
    check("render-session-cut", "session screen" in text, False)
    check("render-session-named", "in this window: 0123abcd-ef;" in text, True)
    check("render-after-session", "the end" in text and "line 30" in text, True)
    check("render-open-session-cut", "still running" in text, False)
    check("render-in-order", 0 <= text.find("the end") < text.find("second run"), True)
    check("render-two-headings", text.count("sclaude · started"), 2)
    check("render-no-script-lines", "Script started" in text or "Script done" in text, False)

    open(os.path.join(wt, ".sclaude/local/feature", "terminal"), "w").close()
    p = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
    check("render-nothing", p.returncode, 1)

    # --- a second retrospective resumes the first ---
    transcripts = os.path.join(tmp, "transcripts")
    os.makedirs(transcripts)
    # Its last answer at 11:00: what ran after that is news to it.
    with open(os.path.join(transcripts, "a.jsonl"), "w") as fh:
        fh.write(json.dumps({"type": "assistant", "timestamp": "2026-10-09T10:00:00Z"}) + "\n")

    def retro(state, answer="n"):
        with open(os.path.join(wt, ".sclaude/local/feature", "state.json"), "w") as fh:
            fh.write(state)
        script = r'''
LIB="%s"
PROMPTS="$LIB/../prompts"
info() { echo "INFO $*"; }
term_render() { echo "RENDERED" > /dev/tty; }
render_prompt() { echo "PROMPT $1 SINCE[$SCLAUDE_B_SINCE] MAP[$SCLAUDE_V_MAP_OFF|$SCLAUDE_B_MAP_OFF] TG[$SCLAUDE_V_TELEGRAM_LOG] SCL[$SCLAUDE_V_SCLAUDE_SINCE|$SCLAUDE_B_SCLAUDE_SINCE]" > /dev/tty; return 1; }
new_session_id() { echo new-id; }
source "%s/core/state.sh"
source "%s/improve/retro.sh"
transcript_dir() { echo "%s"; }
developer_is_maintainer() { return 1; }
ask() { echo "ASK $1" > /dev/tty; printf -v "$2" '%%s' "${RETRO_ANSWER:-n}"; }
is_yes() { [[ "$1" == y ]]; }
run_retro "%s" demo 7 3
echo "rc=$?"
''' % (LIB, LIB, LIB, transcripts, wt)
        return in_pty(["bash", "-c", script], dict(env, RETRO_ANSWER=answer))[0]

    # Finished, its conversation on disk: the same one again, told what ran
    # since its last turn — and nothing but the clean-up when nothing did.
    text = retro('{"retro": {"runs": [{"session": "a", "started": "2026-10-09T10:00:00+01:00", '
                 '"finished": "2026-10-09T11:00:00+01:00", "done": true}]}, '
                 '"steps": {"review": {"runs": [{"session": "r", "started": "2026-10-09T12:00:00+01:00", '
                 '"finished": "2026-10-09T12:30:00+01:00"}]}}, '
                 '"epilogue": {"runs": [{"session": "e", "started": "2026-10-09T13:00:00+01:00"}]}}')
    check("retro-again-not-skipped", "already took place" in text, False)
    check("retro-again-resumes", "PROMPT retro-again" in text, True)
    check("retro-again-names-the-step", "steps.review: a session started 2026-10-09T12:00:00" in text, True)
    check("retro-again-not-the-epilogue", "epilogue" in text.split("SINCE[", 1)[-1], False)
    # Nothing ran since: a pass would only repeat itself, so it is offered —
    # a no holds none, a yes goes back in, told so.
    done_run = ('{"retro": {"runs": [{"session": "a", "started": "2026-10-09T10:00:00+01:00", '
                '"finished": "2026-10-09T11:00:00+01:00", "done": true}]}}')
    text = retro(done_run)
    check("retro-nothing-since-asks", ("Go back into it?" in text, "PROMPT" in text), (True, False))
    text = retro(done_run, "y")
    check("retro-nothing-since-yes", "PROMPT retro-again SINCE[Nothing but this clean-up" in text, True)
    # A later run killed before its first reply does not hide the one before.
    text = retro('{"retro": {"runs": [{"session": "a", "started": "2026-10-09T10:00:00+01:00", '
                 '"finished": "2026-10-09T11:00:00+01:00", "done": true}, {"session": "b"}]}}', "y")
    check("retro-resumes-the-one-that-answered", "PROMPT retro-again" in text, True)
    # No conversation on disk (it never got going): a new one.
    text = retro('{"retro": {"runs": [{"session": "gone"}]}}')
    check("retro-unstarted-is-new", "PROMPT retro SINCE" in text, True)
    text = retro('{}')
    check("retro-first-is-new", "PROMPT retro SINCE" in text, True)
    check("retro-no-journal-none-named", "TG[]" in text, True)
    # The journal of the feature's Telegram topic, once anything went there.
    journal = os.path.join(wt, ".sclaude/local/feature", "telegram-log.jsonl")
    with open(journal, "w") as fh:
        fh.write('{"dir": "out", "method": "sendMessage", "text": "hello"}\n')
    text = retro('{}')
    os.remove(journal)
    check("retro-is-given-the-journal", "TG[%s]" % journal in text, True)
    check("retro-map-off-none-along-the-map", "MAP[|]" in text, True)
    # Where the feature left the process map (process.py off): a sync where
    # no block carries S is handed over, flag and lines both.
    rows = [("09:00", "epilogue", "open", "e"), ("09:10", "epilogue", "finish", "e"),
            ("09:40", "sync", "open", "y"), ("09:50", "sync", "finish", "y")]
    history = os.path.join(wt, ".sclaude/local/feature", "history.jsonl")
    with open(history, "w") as fh:
        for t, what, op, session in rows:
            fh.write(json.dumps({"at": "2026-10-09T%s:00+01:00" % t, "what": what, "op": op,
                                 "session": session}) + "\n")
    text = retro('{}')
    os.remove(history)
    check("retro-map-off-handed-over", "MAP[1|- a sync with main ran between" in text, True)
    check("retro-sclaude-since-none-without-a-start", "SCL[|]" in text, True)
    # What reached sclaude since the feature started: an earlier
    # retrospective's fix, so that this one does not propose it again.
    inst = os.path.join(tmp, "instruments-copy")
    os.makedirs(inst)
    genv = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                GIT_COMMITTER_EMAIL="t@t", GIT_AUTHOR_DATE="2026-10-01T10:00:00",
                GIT_COMMITTER_DATE="2026-10-01T10:00:00")
    subprocess.run(["git", "init", "-q", inst], check=True)
    subprocess.run(["git", "-C", inst, "commit", "-q", "--allow-empty", "-m", "fix: before the feature"],
                   check=True, env=genv)
    genv.update(GIT_AUTHOR_DATE="2026-10-09T10:00:00", GIT_COMMITTER_DATE="2026-10-09T10:00:00")
    subprocess.run(["git", "-C", inst, "commit", "-q", "--allow-empty", "-m", "fix: an earlier retro's fix"],
                   check=True, env=genv)
    env["INSTRUMENTS"] = inst
    text = retro('{"created": "2026-10-08"}')
    del env["INSTRUMENTS"]
    check("retro-sclaude-since-handed-over",
          ("SCL[1|- " in text, "an earlier retro's fix" in text, "before the feature" in text),
          (True, True, False))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# --- the raw recordings handed to the retrospective (term_mirror) ---
#
# Linked into the feature's tree rather than handed over with --add-dir: Claude
# Code asks at every start whether to trust a directory added that way.
tmp = tempfile.mkdtemp()
try:
    rec_dir = os.path.join(tmp, "recordings")
    wt = os.path.join(tmp, "wt")
    os.makedirs(rec_dir)
    os.makedirs(os.path.join(wt, ".sclaude/local/feature"))
    rec = os.path.join(rec_dir, "20261009-100000-1.log")
    with open(rec, "w") as fh:
        fh.write("run one\n")
    with open(os.path.join(wt, ".sclaude/local/feature/terminal"), "w") as fh:
        fh.write(rec + "\n" + os.path.join(rec_dir, "gone.log") + "\n")
    script = 'source "%s/core/terminal.sh"; term_mirror "%s"' % (LIB, wt)
    listed = subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.strip()
    check("mirror-list-in-the-tree", listed, os.path.join(wt, ".sclaude/local/terminal-raw.txt"))
    linked = open(listed).read().split()
    check("mirror-names-what-exists", linked, [os.path.join(wt, ".sclaude/local/terminal-raw", os.path.basename(rec))])
    # A run still recorded keeps growing where the session reads it.
    with open(rec, "a") as fh:
        fh.write("run one goes on\n")
    check("mirror-follows-the-run", open(linked[0]).read() if linked else "", "run one\nrun one goes on\n")
    retro_sh = open(os.path.join(LIB, "improve", "retro.sh")).read()
    check("retro-no-recordings-dir", ('"$TERM_DIR"' in retro_sh, "term_dir)" in retro_sh), (False, False))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# --- where a project's runs are recorded (term_dir, scratch_hide) ---
proj = tempfile.mkdtemp()
try:
    subprocess.run(["git", "init", "-q", proj], check=True)
    sub = os.path.join(proj, "app")
    os.makedirs(sub)

    def where(cwd, home="/h"):
        script = 'HOME=%s; source "%s/core/terminal.sh"; term_dir' % (home, LIB)
        return subprocess.run(["bash", "-c", script], cwd=cwd, capture_output=True,
                              text=True).stdout.strip()

    # Nothing to configure: always sclaude's folder in the main repository,
    # from any directory in it, and the home directory outside one.
    check("dir-in-the-repository", where(sub), os.path.join(proj, ".sclaude", "local", "terminal"))
    check("dir-outside-a-repo", where(tempfile.gettempdir()), "/h/.claude/sclaude/terminal")

    rec = os.path.join(proj, ".sclaude", "local", "terminal")
    script = ('source "%s/core/terminal.sh"; source "%s/core/scratch.sh"; scratch_hide; scratch_hide; '
              'mkdir -p "%s"; touch "%s/r.log"' % (LIB, LIB, rec, rec))
    subprocess.run(["bash", "-c", script], cwd=sub, check=True)
    with open(os.path.join(proj, ".git", "info", "exclude")) as fh:
        check("exclude-once", fh.read().splitlines().count(".sclaude/local"), 1)
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=proj,
                            capture_output=True, text=True).stdout
    check("exclude-hides-recordings", ".sclaude/local" in status, False)
    # The rest of the folder is the product's, and git sees it.
    os.makedirs(os.path.join(proj, ".sclaude", "team"))
    open(os.path.join(proj, ".sclaude", "team", "rules.md"), "w").close()
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=proj,
                            capture_output=True, text=True).stdout
    check("team-folder-visible-to-git", ".sclaude/team/rules.md" in status, True)
finally:
    shutil.rmtree(proj, ignore_errors=True)

# --- the tab's title ----------------------------------------------------------
#
# The tab is named as the feature's topic is, `<slug> · <repo>`, and only where
# there is a terminal: in $( ) under the bot nothing is written.


def in_pty(script):
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(ROOT)
        os.execvp("bash", ["bash", "-c", script])
    out = b""
    while True:
        try:
            ready, _, _ = select.select([fd], [], [], 10)
            if not ready:
                break
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
    os.waitpid(pid, 0)
    return out


TITLE = 'source "%s/core/terminal.sh"; REPO=/home/x/social; tab_title 12-login' % LIB
check("tab-title-in-a-terminal", "\x1b]0;12-login · social\x07".encode() in in_pty(TITLE), True)
quiet = subprocess.run(["bash", "-c", TITLE], capture_output=True, stdin=subprocess.DEVNULL, cwd=ROOT)
check("tab-title-without-a-terminal", quiet.stdout + quiet.stderr, b"")

for name, want, got in failures:
    print("FAIL %s: want %r, got %r" % (name, want, got))
if failures:
    sys.exit(1)
print("ok")
