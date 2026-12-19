#!/usr/bin/env python3
#
# A test bench for the hooks: we feed JSON on stdin and look at deny/allow.
#
# There were no tests in the repository at all, and that is exactly why both
# holes in the bans survived to this revision: step 1 wrote files through
# `setsid rm`, and steps 2-4 let `timeout 5 gh pr merge` through — that is a
# merge, the human's step. And a hook is the most testable thing here: a pure
# function of the JSON on its input.
#
# Run it with: python3 tests/hooks.py
import ast
import io
import json
import os
import subprocess
import sys
import tempfile


def _cfg(path):
    """The path of a product's config, its .sclaude/ folder made first."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path

HOOKS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                     "sclaude", "hooks")

DENY = "deny"
ALLOW = "allow"

# Claude Code's temp root, where every session keeps its scratchpad.
SCRATCH = "/tmp/claude-{}".format(os.getuid())


# A product for forbidden-commands.py to read its policy from: the shape a
# product on Vercel and Supabase writes in .sclaude/team/policy.json, with the
# product's own bans and the way it tells its environment.
PRODUCT = tempfile.mkdtemp(prefix="sclaude-hooks-product-")
# A repository on main, where the cases with no directory of their own run: not
# the checkout the test runs from, whose own pushes are refused outright and
# whose branch is a workshop's when sclaude tests a change before publishing it.
subprocess.run(["git", "init", "-q", "-b", "main", PRODUCT], check=True)
os.makedirs(os.path.join(PRODUCT, ".sclaude", "team"))
with open(os.path.join(PRODUCT, ".sclaude", "team", "policy.json"), "w") as _fh:
    json.dump({
        "integrations": ["vercel", "supabase"],
        "deny": [
            {"command": "npm run db:promote", "why": "prod migrations, after the merge"},
            {"command": "npm run env:prod", "why": "moves the environment to prod"},
        ],
    }, _fh)
# Its environments, each the .env file that holds it (envs.py).
with open(os.path.join(PRODUCT, ".sclaude", "config.json"), "w") as _fh:
    json.dump({"environments": {
        "dev": {"env": ".env.dev"}, "prod": {"env": ".env.prod", "protected": True},
    }}, _fh)


def run(hook, command, step=None, tool="Bash", tool_input=None, env=None,
        cwd=None, root=None, extra=(), live=True):
    """The hook's verdict in one word. `live` sends the event name Claude Code
    always sends; without it the call reads as a probe typed by hand."""
    argv = [sys.executable, os.path.join(HOOKS, hook)]
    if step:
        argv += ["--step", step]
    argv += list(extra)
    if hook == "forbidden-commands.py":
        argv += ["--root", root or PRODUCT]
    payload = {"tool_name": tool,
               "tool_input": tool_input or {"command": command}}
    if live:
        payload["hook_event_name"] = "PreToolUse"
    if cwd:
        payload["cwd"] = cwd
    full = dict(os.environ)
    full.pop("SUPABASE_WORKDIR", None)
    full.update(env or {})
    done = subprocess.run(argv, input=json.dumps(payload), text=True,
                          capture_output=True, timeout=20, env=full)
    if not done.stdout.strip():
        return ALLOW
    try:
        out = json.loads(done.stdout)
    except ValueError:
        return ALLOW
    decision = (out.get("hookSpecificOutput") or {}).get("permissionDecision")
    return {"deny": DENY, "ask": "ask"}.get(decision, ALLOW)


# (command, expectation). Every wrapper is checked both bare and with an
# argument: it was the wrapper's argument that threw the parsing off.
PLANNING = [
    # sclaude's own that change or send sclaude are not step 1's; its
    # reports are.
    ("sclaude core-send", DENY),
    ("env -u SCLAUDE_SESSION sclaude core-send", DENY),
    ("/x/bin/sclaude core-open", DENY),
    ("sclaude core-ready", DENY),
    ("sclaude status", ALLOW),
    # The redirection scan reads the line tokenize() reads: in the raw one the
    # body's apostrophe paired with a later one and hid the `>`.
    ("echo \"$(echo \"it's\")\" > plan.md; echo \"it's\"", DENY),
    ("echo \"$(printf \"'\")\" > notes.md \"'\"", DENY),
    ("echo \"$(echo \"it's\")\"", ALLOW),
    # A comment's apostrophe hides no redirection after its line.
    ("# it's\necho x > plan.md", DENY),
    ("ls # it's", ALLOW),
    ("# it's > plan.md", ALLOW),
    # Writing is forbidden, in any wrapper.
    ("rm -rf /tmp/x", DENY),
    ("setsid rm -rf /tmp/x", DENY),
    ("command rm -rf /tmp/x", DENY),
    ("timeout 5 rm -rf /tmp/x", DENY),
    ("nice -n 5 npm install", DENY),
    ("stdbuf -o0 tee /tmp/f", DENY),
    ("xargs -n1 rm", DENY),
    ("FOO=1 rm -rf /tmp/x", DENY),
    ("env FOO=1 rm -rf /tmp/x", DENY),
    ("sudo /bin/rm -rf /tmp/x", DENY),
    ("git commit -m x", DENY),
    ("git -C /tmp commit -m x", DENY),
    ("echo hi > /tmp/f", DENY),
    ("cat f > g.ts", DENY),
    ("sed -i s/a/b/ f.ts", DENY),
    ("git log && git commit -m x", DENY),
    # `node` reads with a flag and writes without one. The bench had no node
    # case at all, and that is why the ban on the name survived to a live
    # feature: a planning session lost a version read to it.
    ("node scripts/seed.mjs", DENY),
    ("node -p \"1\" > f.js", DENY),
    ("node -p 1 && rm -rf /tmp/x", DENY),
    # `python` likewise: `-c` prints, a script may do anything.
    ("python3 scripts/seed.py", DENY),
    ("python3 x.py <<'EOF'\n1\nEOF", DENY),
    ("python3 - < x.py", DENY),
    ("cat x.py | python3 -", DENY),
    ("python3 -W ignore - <<'EOF'\nprint(1)\nEOF", DENY),
    ("python3 - <<'EOF' > f.py\nprint(1)\nEOF", DENY),
    ("python3 - <<'EOF'\nprint(1)\nEOF\nrm -rf x", DENY),
    ("python3 - <<'EOF' && rm -rf x\nprint(1)\nEOF", DENY),
    ("python3 - <<EOF\nprint('$(rm -rf x)')\nEOF", DENY),
    # What a substitution runs is judged as a command: the words around it
    # read, and these all passed.
    ("echo $(rm -rf x)", DENY),
    ("echo \"$(rm -rf x)\"", DENY),
    ("x=$(rm -rf x)", DENY),
    ("diff <(rm x) y", DENY),
    ("echo `rm x`", DENY),
    ("echo $(cat $(rm x))", DENY),
    ("cat <<EOF\n$(rm -rf x)\nEOF", DENY),
    ("echo $(cat f", DENY),
    ("echo \"$((1 + $(rm x)))\"", DENY),
    ("python3 - <<'EOF' >f.py\nprint(1)\nEOF", DENY),
    ("python3 -c 1 > f.py", DENY),
    ("python3 -c 1 && rm -rf /tmp/x", DENY),
    # `worktree` and `stash` write, except for their listing actions.
    ("git worktree add ../x", DENY),
    ("git worktree remove x", DENY),
    ("git stash", DENY),
    ("git stash pop", DENY),
    ("git stash -m list", DENY),
    ("git worktree list && git commit -m x", DENY),
    # The friction log is open to a single append, and only to that: the text
    # of the entry hides neither a chain nor a substitution.
    ("cat >> .sclaude/local/feature/friction.log <<'EOF' && rm -rf x\nplain\nEOF", DENY),
    ("cat >> .sclaude/local/feature/friction.log <<EOF\n$(rm -rf x)\nEOF", DENY),
    ("echo \"$(rm -rf x)\" >> .sclaude/local/feature/friction.log", DENY),
    ("echo `rm -rf x` >> .sclaude/local/feature/friction.log", DENY),
    ("echo x >> .sclaude/local/feature/friction.log\nrm -rf x", DENY),
    ("echo a >> .sclaude/local/feature/friction.log > other.ts", DENY),
    # A substitution is judged by what it runs: a reading one next to a
    # writing one, or one nested in another, still refuses.
    ("echo \"$(date) $(rm -rf x)\" >> .sclaude/local/feature/friction.log", DENY),
    ("echo \"$(echo $(rm x))\" >> .sclaude/local/feature/friction.log", DENY),
    ("echo \"`date` `rm x`\" >> .sclaude/local/feature/friction.log", DENY),
    # mkdir and touch pass only for literal paths in the scratchpad (and
    # mkdir for the log's folder); anything bash would expand, or a flag
    # with a value, stays a write, as does the rest of the chain.
    ("mkdir -p " + SCRATCH + "/x && rm -rf src", DENY),
    ("mkdir src", DENY),
    ("mkdir " + SCRATCH + "/../../home/x", DENY),
    ("mkdir " + SCRATCH + "/{a,../../etc}", DENY),
    ("mkdir " + SCRATCH + "/$D", DENY),
    ("mkdir -m 777 " + SCRATCH + "/x", DENY),
    ("touch -r /etc/hosts " + SCRATCH + "/x", DENY),
    ("mkdir -p x.sclaude/local/feature", DENY),
    ("mkdir -p ../.sclaude/local/feature", DENY),
    ("touch .sclaude/local/feature/notes", DENY),
    ("mkdir -p src/x/.sclaude/local/feature", DENY),
    ("echo src/new | xargs mkdir -p " + SCRATCH + "/x", DENY),
    ("git ls-files | xargs touch " + SCRATCH + "/a", DENY),
    ("cp " + SCRATCH + "/p/a.md docs/a.md", DENY),
    ("cp -t docs " + SCRATCH + "/p/a.md", DENY),
    ("cp " + SCRATCH + "/p/a.md " + SCRATCH + "/p/*", DENY),
    ("cp a " + SCRATCH + "/../../home/x", DENY),
    ("sed -i 's/a/b/' src/a.ts", DENY),
    ("sed -i 's/a/b/' " + SCRATCH + "/p/a.md src/a.ts", DENY),
    ("sed -i -e 's/a/b/' $F", DENY),
    ("sed --in-place --follow-symlinks 's/a/b/' " + SCRATCH + "/p/a", DENY),
    ("sed -i 's/a/b/' " + SCRATCH + "/p/a && rm -rf src", DENY),
    ("ls | xargs sed -i 's/a/b/' " + SCRATCH + "/p/a", DENY),
    # A variable set to the scratchpad reaches only what it names: not a
    # second file in the tree, not a value from elsewhere, not a chain that
    # may skip the assignment, not a single-quoted name bash takes literally.
    ("S=" + SCRATCH + "/p; sed -i 's/a/b/' $S/a.md src/a.ts", DENY),
    ("S=src; sed -i 's/a/b/' $S/a.md", DENY),
    ("S=" + SCRATCH + "/p || true; sed -i 's/a/b/' $S/a.md", DENY),
    ("S=$(pwd); sed -i 's/a/b/' $S/a", DENY),
    ("S=" + SCRATCH + "/p; sed -i 's/a/b/' '$S/a.md'", DENY),
    ("S=" + SCRATCH + "/p; S=src; sed -i 's/a/b/' $S/a.md", DENY),
    ("S=" + SCRATCH + "/p && cp $S/a.md src/a.md", DENY),
    ("false && S=" + SCRATCH + "/p; sed -i 's/a/b/' $S/a.md", DENY),
    ("false && F=" + SCRATCH + "/p/a; echo x > $F", DENY),
    ("S=" + SCRATCH + "/p | sed -i 's/a/b/' $S/a.md", DENY),
    ("S=" + SCRATCH + "/p; sed -i 's/a/b/' $S/../../../home/x", DENY),
    ("echo x >> src/a.sclaude/local/feature/friction.log; ls", DENY),
    ("echo x >> ../other/.sclaude/local/feature/friction.log; ls", DENY),
    # The log in a chain: the other links are still judged.
    ("echo x >> .sclaude/local/feature/friction.log; rm f", DENY),
    ("echo x >> $L/friction.log; ls", DENY),
    # `npx` reads only when it asks for help or a version.
    ("npx supabase db push", DENY),
    ("npx prettier --write .", DENY),
    ("npx foo -- --help", DENY),
    ("npx supabase db --help && rm -rf x", DENY),
    # Reading is allowed: finding its way around the repository is what step 1
    # is busy with.
    ("git log --oneline -5", ALLOW),
    ("gh issue view 75", ALLOW),
    ("grep -r install .", ALLOW),
    ("sed -n 1,130p f.ts", ALLOW),
    ("npm ls", ALLOW),
    ("cat package.json", ALLOW),
    ("node -p \"1+1\"", ALLOW),
    ("node -e \"console.log(1)\"", ALLOW),
    ("node --version", ALLOW),
    ("python3 -c \"import json; print(json.load(open('f.json')))\" 2>&1 | head -20", ALLOW),
    ("python3 --version", ALLOW),
    ("python -V", ALLOW),
    ("python3 -Ic 1", ALLOW),
    # A program in a heredoc stands in the command, like `-c`'s: a live
    # planning session had exactly the first one refused, then ran the same
    # code through `-c`.
    ("cd /tmp && python3 -I - <<'EOF'\nimport json\nprint(1)\nEOF", ALLOW),
    ("python3 - <<'EOF'\nprint(1)\nEOF", ALLOW),
    ("python3 - << EOF 2>&1 | head\nprint(1)\nEOF", ALLOW),
    ("python3 - <<'EOF' 2> /dev/null\nprint(1)\nEOF", ALLOW),
    ("node <<'EOF'\nconsole.log(1)\nEOF", ALLOW),
    ("python3 - <<<'print(1)'", ALLOW),
    ("python3 - <<'EOF' 2>/dev/null\nprint(1)\nEOF", ALLOW),
    ("python3 - <<'EOF' >" + SCRATCH + "/p/s/scratchpad/o.txt\nprint(1)\nEOF", ALLOW),
    ("python3 - data.json <<'EOF'\nimport sys\nprint(sys.argv[1])\nEOF", ALLOW),
    ("echo \"$((n > 0))\"", ALLOW),
    ("echo $(date) `git rev-parse HEAD`", ALLOW),
    ("cat <<'EOF'\n$(rm -rf x)\nEOF", ALLOW),
    ("echo '$(rm -rf x)'", ALLOW),
    ("python3 -W ignore -c 1", ALLOW),
    ("node --import ./alias.mjs -e 1", ALLOW),
    # A live planning session lost exactly this to the ban on `worktree`.
    ("git worktree list; git branch -r | head -20; grep -rn \"categories\" "
     "--include=*.ts app lib | grep -n \"select\\|from(\\\"event\" | head", ALLOW),
    ("git worktree list --porcelain", ALLOW),
    ("git stash list", ALLOW),
    ("git stash show -p", ALLOW),
    ("git config --get remote.origin.url", ALLOW),
    ("git tag -l 'v*'", ALLOW),
    ("git config user.email x@y", DENY),
    ("git tag v1", DENY),
    # An entry may describe a command. One that mentioned `;`, a pipe or an
    # arrow used to read as a chain, and the only file step 1 may write refused
    # the entries that matter most to it.
    ("echo 'x' >> .sclaude/local/feature/friction.log", ALLOW),
    ("cat >> .sclaude/local/feature/friction.log <<'EOF'\nneeded `git worktree list`; it "
     "only reads | nothing > else, it's fine\nEOF", ALLOW),
    ("printf '%s\\n' 'a; b' >> .sclaude/local/feature/friction.log", ALLOW),
    ("echo \"git log | head; ok\" >> .sclaude/local/feature/friction.log", ALLOW),
    # The exact entry a live planning session lost: a timestamp and an
    # escaped backtick, neither of which runs anything that writes.
    ("echo \"$(date -Iseconds) plan/45: a read was refused, since "
     "\\`supabase migration list\\` JSON carries versions only.\" "
     ">> .sclaude/local/feature/friction.log", ALLOW),
    ("cat >> .sclaude/local/feature/friction.log <<EOF\n$(date) refused\nEOF", ALLOW),
    # A throwaway folder in the scratchpad, as a live planning session needed
    # one to try a CLI against a config file and was refused.
    ("mkdir -p " + SCRATCH + "/p/s/scratchpad/cfgtest/supabase && echo ok", ALLOW),
    ("cd " + SCRATCH + "/p 2>/dev/null || mkdir -p " + SCRATCH + "/p && cd "
     + SCRATCH + "/p; echo ==; timeout 20 $b gen types 2>&1 | head -5", ALLOW),
    ("touch " + SCRATCH + "/p/a.txt", ALLOW),
    # cp into the scratchpad and sed -i there: a file read in and edited
    # where Write and Edit already may, instead of retyping it.
    ("cp docs/a.md " + SCRATCH + "/p/a.md", ALLOW),
    ("cp -r docs " + SCRATCH + "/p/", ALLOW),
    ("sed -i 's/a/b/' " + SCRATCH + "/p/a.md", ALLOW),
    ("sed -i.bak -e 's/a/b/' " + SCRATCH + "/p/a.md && cat " + SCRATCH + "/p/a.md", ALLOW),
    ("sed -ni '1p' " + SCRATCH + "/p/a.md", ALLOW),
    # The same through a variable set to the scratchpad earlier in the
    # command, as a redirection already may: a live planning session fetched
    # a comment into `$S/…`, edited it with sed -i there and was refused.
    ("S=" + SCRATCH + "/p; sed -i 's/a/b/' $S/a.md", ALLOW),
    # An assignment that opens the command surely runs, so a `;` after it
    # skips nothing; it used to be refused all the same.
    ("F=" + SCRATCH + "/a; true; cat > $F", ALLOW),
    ("cd x; S=" + SCRATCH + "/p; ls || true; sed -i 's/a/b/' $S/a.md", ALLOW),
    ("ls && S=" + SCRATCH + "/p && sed -i 's/a/b/' $S/a.md", ALLOW),
    ("S=" + SCRATCH + "/p && cp docs/a.md \"$S/a.md\"", ALLOW),
    ("S=" + SCRATCH + "/p; gh api repos/o/r/issues/comments/1 --jq .body > $S/b.md; "
     "diff <(cat $S/a.md) $S/b.md >/dev/null && echo UNCHANGED; "
     "sed -i 's/one/two/' ${S}/b.md; grep -c two $S/b.md && "
     "gh api -X PATCH repos/o/r/issues/comments/1 -F body=@$S/b.md --jq .html_url", ALLOW),
    # An append to the log in a chain, and mkdir of its folder before it:
    # live sessions lost entries to both.
    ("echo 'a; b' >> .sclaude/local/feature/friction.log; ls -la ~/.npm", ALLOW),
    ("mkdir -p .sclaude/local/feature && echo x >> .sclaude/local/feature/friction.log", ALLOW),
    # `npx` asking for help or a version only prints. The same session lost
    # both of these to the ban on the name.
    ("npx supabase db --help", ALLOW),
    ("npx supabase --version", ALLOW),
    ("url=$(grep -m1 '^POSTGRES_URL_NON_POOLING=' .env.dev | cut -d= -f2- | "
     "sed -e 's/^[\"'\"'\"']//' -e 's/[\"'\"'\"']$//'); psql \"$url\" -tAc "
     "\"select version, name from supabase_migrations.schema_migrations "
     "order by version desc limit 4;\" 2>&1 | grep -v -i \"postgres://\"; "
     "npx supabase db --help 2>/dev/null | grep -i -A1 \"query\\|^  [a-z]\" "
     "| head -20", ALLOW),
    ("ls -la .sclaude/local/feature/; npx supabase db --help 2>/dev/null | "
     "sed -n '/Available Commands/,/^$/p'; sed -n 60,110p scripts/dump-schema.sh",
     ALLOW),
    # Redirection is judged by its target: the null device and the standard
    # streams write no file. Only `2>/dev/null` used to pass, and only because
    # the digit fell under the lookbehind.
    ("cmd >/dev/null 2>&1", ALLOW),
    ("echo hi >/dev/stdout", ALLOW),
    ("ls x 2>/dev/null", ALLOW),
    # A separator straight after the target, with no space. The target used to
    # be read as "/dev/null;" and the redirection stayed a write — the exact
    # shape of two entries in a live feature's friction log.
    ("echo hi >/dev/null; cat package.json", ALLOW),
    ("cat token >/dev/null 2>&1 && echo present", ALLOW),
    ("echo hi >/dev/null|cat", ALLOW),
    # An empty target is unknown, and unknown is not permission.
    ("echo hi >", DENY),
    # A heredoc body is data, not shell. The "User request" comment plan.md
    # asks for was refused in a live feature: the marker ends in `-->`, and the
    # redirection scan read it as `> ##`.
    ("gh issue comment 104 --body-file - <<'EOF'\n"
     "<!-- sclaude:user-request -->\n## User request\n\n"
     "The actions move out of the \"⋯\" menu.\nEOF", ALLOW),
    ("gh api -X PATCH repos/o/r/issues/comments/1 -F body=@- <<'EOF'\n"
     "<!-- sclaude:user-request -->\n## User request\nEOF", ALLOW),
    ("gh issue comment 1 --body-file - <<EOF\nit's a -> b\nEOF", ALLOW),
    # The heredoc line itself and whatever follows the delimiter are still
    # shell.
    ("cat <<'EOF' > f.ts\nexport {}\nEOF", DENY),
    ("gh issue comment 1 --body-file - <<'EOF'\n<!-- x -->\nEOF\n"
     "rm -rf /tmp/x", DENY),
    # The session scratchpad is Claude Code's own temp space, outside the
    # worktree. A live planning session saved an issue comment there to diff it
    # and was refused. Only the scratchpad: /tmp in general stays a write.
    ("gh api x --jq .body > " + SCRATCH + "/p/s/scratchpad/ur.md && "
     "diff <(cat " + SCRATCH + "/p/s/scratchpad/ur.md) - <<'EOF' ; "
     "echo rc=$?\nnew body\nEOF\nwc -l " + SCRATCH + "/p/s/scratchpad/ur.md",
     ALLOW),
    # A variable the same command sets to a literal first is that literal: a
    # live planning session named its scratchpad file once and was refused.
    ("F=" + SCRATCH + "/p/s/scratchpad/u.md && cat > $F <<'EOF'\nbody\nEOF\n"
     "gh api x -F body=@$F", ALLOW),
    ("F=" + SCRATCH + "/p/s/scratchpad/u.md; cat >${F} <<'EOF'\nbody\nEOF", ALLOW),
    ("cd /home/u && F=" + SCRATCH + "/p/u.md && echo x >> $F", ALLOW),
    ("F=" + SCRATCH + "/p/u.md && cat > \"$F\" <<EOF\nbody\nEOF", ALLOW),
    ("F=" + SCRATCH + "/p/u.md && cat>$F", ALLOW),
    ("D=" + SCRATCH + "/p/s/scratchpad && cat > $D/u.md", ALLOW),
    ("D=" + SCRATCH + "/p && cat > \"${D}/u.md\"", ALLOW),
    ("F=/home/u/myapp/f.ts && cat > \"$F\"", DENY),
    ("D=" + SCRATCH + " && cat > $D/../../home/u/f", DENY),
    ("D=" + SCRATCH + "/p && cat > $D/$G", DENY),
    ("F=" + SCRATCH + "/a && export F=/home/u/f && cat > $F", DENY),
    ("F=" + SCRATCH + "/a && read F && cat > $F", DENY),
    ("F=" + SCRATCH + "/a && F+=/../../home/u/f && cat > $F", DENY),
    # A word that is only the name is no new value; a possessive in quotes
    # pairs with no later apostrophe.
    ("json=" + SCRATCH + "/b.json && gh pr view 7 --json title > $json", ALLOW),
    ("body=" + SCRATCH + "/b && gh issue view 7 --json body > \"$body\"", ALLOW),
    ("D=" + SCRATCH + "/p && cat > $D/D.md", ALLOW),
    ("F=" + SCRATCH + "/a &&\ncat > $F", ALLOW),
    ("F=" + SCRATCH + "/a &&\n\ncat > $F", ALLOW),
    ("F=" + SCRATCH + "/a && echo x &> $F", ALLOW),
    ("F=" + SCRATCH + "/a && IFS= read -r F < list && cat > $F", DENY),
    ("F=" + SCRATCH + "/a && printf -v F x && cat > $F", DENY),
    ("F=" + SCRATCH + "/a && declare F=/home/u/f && cat > $F", DENY),
    ("echo \"$USER's\" > /home/u/x && echo 'ok'", DENY),
    ("F=/home/u/myapp/f.ts && cat > $F", DENY),
    ("F=$(pwd)/f.ts && cat > $F", DENY),
    ("F=" + SCRATCH + "/a && F=/home/u/f && cat > $F", DENY),
    ("cat > $F", DENY),
    ("F=" + SCRATCH + "/a cat > $F", DENY),
    ("cat > $F && F=" + SCRATCH + "/a", DENY),
    ("false || F=" + SCRATCH + "/a && cat > $F", DENY),
    ("false && F=" + SCRATCH + "/a; cat > $F", DENY),
    ("x | F=" + SCRATCH + "/a && cat > $F", DENY),
    ("F=" + SCRATCH + "/a && cat > $F/../../../../home/u/f", DENY),
    ("echo x > " + SCRATCH + "/../../home/u/myapp/f.ts", DENY),
    ("echo x > " + SCRATCH + "x/f", DENY),
    ("cat f > " + SCRATCH + "/p/x && rm -rf /tmp/x", DENY),
]

# Steps 2-4: merging and prod are the human's steps, and a wrapper must not open
# them up.
FORBIDDEN = [
    # The shapes a code review found going through: a subshell, a brace
    # group, a shell or eval given the command as a string, the merge through
    # the REST API or GraphQL, and a push whose destination is a variable, a
    # substitution or a full ref name.
    ("(gh pr merge 1)", DENY),
    ("{ gh pr merge 1; }", DENY),
    ("( cd /tmp && gh pr merge 1 )", DENY),
    ("bash -c 'gh pr merge 5'", DENY),
    ("sh -c \"git push origin HEAD:main\"", DENY),
    ("bash -lc 'vercel --prod'", DENY),
    ("eval gh pr merge 5", DENY),
    ("eval 'gh pr merge 5'", DENY),
    # The string keeps its paths: cut to last path parts, the first was `r`
    # and the endpoint `merge`, and both went through.
    ("bash -c 'gh pr merge 5 --repo o/r'", DENY),
    ("eval gh api -X PUT repos/o/r/pulls/5/merge", DENY),
    ("/bin/bash -c 'gh pr merge 5'", DENY),
    # An option that takes a value before -c.
    ("bash -o pipefail -c 'gh pr merge 5'", DENY),
    ("gh api -X PUT repos/o/r/pulls/5/merge", DENY),
    ("gh api --method PUT repos/o/r/pulls/5/merge -f merge_method=squash", DENY),
    ("gh api -XPUT /repos/o/r/pulls/5/merge", DENY),
    ("gh api graphql -f query='mutation{mergePullRequest(input:{pullRequestId:\"x\"}){clientMutationId}}'", DENY),
    ("x=main; git push origin HEAD:$x", DENY),
    ("git push origin $(echo main)", DENY),
    ("git push origin HEAD:`echo main`", DENY),
    ("git push origin HEAD:refs/heads/main", DENY),
    ("git push origin +HEAD:main", DENY),
    # A target named on the command line: only a local one passes.
    ("supabase db push --db-url postgres://u:p@db.prod.example.com:5432/postgres", DENY),
    ("npx supabase db push --yes --db-url \"$(grep URL .env.prod | cut -d= -f2-)\"", DENY),
    ("supabase db push --db-url=postgresql://postgres:postgres@127.0.0.1:54322/postgres", ALLOW),
    # libpq takes the host from the query too, and it wins over the address.
    ("supabase db push --db-url 'postgresql://u:p@localhost:5432/postgres?host=db.prod.example.com'", DENY),
    ("supabase db push --db-url 'postgresql://u:p@127.0.0.1/postgres?sslmode=disable&hostaddr=10.0.0.5'", DENY),
    ("supabase db push --db-url 'postgresql://u:p@localhost/postgres?host=/var/run/postgresql'", ALLOW),
    # Supabase CLI 3 names the target with --remote=<url|ref|branch>; a URL
    # is held to --db-url's rule, a project named outright is refused.
    ("supabase db push --remote=postgresql://u:p@db.prod.example.com:5432/postgres", DENY),
    ("npx supabase db push --remote=\"$(grep URL .env.prod | cut -d= -f2-)\"", DENY),
    ("supabase db push --remote=postgresql://postgres:postgres@127.0.0.1:54322/postgres", ALLOW),
    ("supabase db push --remote=abcdefghijklmnopqrst", DENY),
    ("supabase db push --remote=main --dry-run", DENY),
    # A valued global flag is not the subcommand.
    ("supabase --log-level debug db push --remote=postgresql://u@db.example.com/p", DENY),
    ("supabase --output-format json db push --db-url postgres://u@db.example.com/p", DENY),
    # Auto-merge is the merge, only later.
    ("gh api graphql -f query='mutation{enablePullRequestAutoMerge(input:{pullRequestId:\"x\"}){clientMutationId}}'", DENY),
    # Shell keywords, exec, and a command substitution run the command too.
    ("if true; then gh pr merge 5; fi", DENY),
    ("case a in a) gh pr merge 5;; esac", DENY),
    ("case x in (x) /usr/bin/gh pr merge 5;; esac", DENY),
    ("f() { /usr/bin/gh pr merge 5; }; f", DENY),
    ("function f { /usr/bin/gh pr merge 5; }; f", DENY),
    ("function f() { gh pr merge 5; }", DENY),
    ("f() { echo hi; }; f", ALLOW),
    ("f () { gh pr merge 5; }; f", DENY),
    ("f(){ gh pr merge 5; }; f", DENY),
    ("bash -c -- \"gh pr merge 5\"", DENY),
    ("sudo -u x gh pr merge 5", DENY),
    ("xargs -a f gh pr merge", DENY),
    ("watch gh pr merge 5", DENY),
    ("watch -n 5 gh pr merge 5", DENY),
    ("git push -ofoo origin feat/x", ALLOW),
    ("gh api -X PUT repos/o/r/pulls/5/merge?x=1", DENY),
    ("gh api repos/o/r/merges -f base=main -f head=feat/x", DENY),
    ("gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc", DENY),
    ("gh api repos/o/r/git/refs/heads/main", ALLOW),
    ("if true; then f() { gh pr merge 5; }; f; fi", DENY),
    ("{ f() { gh pr merge 5; }; f; }", DENY),
    ("if true; then case x in x) gh pr merge 5;; esac; fi", DENY),
    ("(case x in x) gh pr merge 5;; esac)", DENY),
    ("vercel projects rm myapp", DENY),
    ("vercel --cwd ls --prod", DENY),
    ("vercel projects ls", ALLOW),
    ("vercel ./ls --prod", DENY),
    ("vercel --prod ls", DENY),
    ("vercel --yes logs", DENY),
    ("vercel --debug ls", ALLOW),
    ("vercel --scope=team ls", ALLOW),
    ("vercel /tmp/logs --prod", DENY),
    ("vercel --scope team ls", ALLOW),
    ("git push origin 'refs/heads/*:refs/heads/*'", DENY),
    ("git push --prune origin 'refs/heads/*'", DENY),
    ("case $x in a|b) echo; ;; c) vercel --prod;; esac", DENY),
    ("case $x in a) echo ok;; esac", ALLOW),
    ("{ echo a; echo b; } | sort", ALLOW),
    ("{ ls; }", ALLOW),
    ("! gh pr merge 5", DENY),
    ("for i in 1; do gh pr merge 5; done", DENY),
    ("while false; do :; done; until true; do vercel --prod; done", DENY),
    ("exec gh pr merge 5", DENY),
    ("coproc gh pr merge 5", DENY),
    ("builtin command gh pr merge 5", DENY),
    ("coproc git push origin main", DENY),
    ("x=$(gh pr merge 5)", DENY),
    ("echo \"$(gh pr merge 5)\"", DENY),
    # A body in double quotes has quotes of its own, which shlex took for the
    # outer ones: an ordinary line was refused as unparsable.
    ("bash -c \"$(node -p 'require(\"./x.json\").a.replace(\"b ||\",\"c ||\")')\" 2>&1 | head -2", ALLOW),
    ("echo \"$(cat \"f g\")\" `echo \"h\"`", ALLOW),
    ("echo \"`cat \"f\"`\"", ALLOW),
    ("bash -c \"$(echo \"gh pr merge 5\")\"", ALLOW),
    ("bash -c \"$(gh pr merge \"5\")\"", DENY),
    ("x=\"$(git push origin \"main\")\"", DENY),
    ("echo \"$(gh pr merge 5\"", DENY),
    # `$$` is the process id, and the bracket after it text: masking it as a
    # body hid the commands up to the next `)`.
    ("echo \"$$(\" ; gh pr merge 5 ; echo \")\"", DENY),
    # A body keeps its lines: one ended a false heredoc, and without it the
    # merge below read as the heredoc's text.
    ("echo \"<<EOF $(true\nEOF\n)\"\ngh pr merge 5\nEOF", DENY),
    ("x=$(echo \"$(echo \"it's\")\")", ALLOW),
    # A `<<WORD` in quotes or in a masked body opens no heredoc, and a real
    # one in a body ends on `EOF)`.
    ("echo \"$(echo '<<EOF')\"\ngh pr merge 5", DENY),
    ("echo \"<<EOF\"\ngh pr merge 5\nEOF", DENY),
    ("git log --format=\"$(cat <<EOF\n%h\nEOF)\"", ALLOW),
    ("cat <<A <<B\nit's\nA\nit's\nB\ngh pr merge 5", DENY),
    ("cat <<A <<B\nit's\nA\nit's\nB\necho ok", ALLOW),
    ("x=`cat <<EOF\nit's fine\nEOF\n`\necho ok", ALLOW),
    ("x=`cat <<EOF\nit's fine\nEOF\n`\ngh pr merge 5", DENY),
    ("x=`gh pr merge 5`", DENY),
    # Out of quotes a body keeps its words: the shell splits its output.
    ("git push `echo origin main`", DENY),
    ("bash -c `cat x.sh`", DENY),
    ("x=`grep \"a; gh pr merge 5\" f`", ALLOW),
    ("supabase db push `echo \"--db-url=postgres://u:p@db.example.com/postgres\"`", DENY),
    ("git commit -F - <<'EOF'\nit's \"$(x\"\nEOF\necho \"$(cat \"f\")\"", ALLOW),
    ("echo `gh pr merge 5`", DENY),
    ("diff <(gh pr merge 5) x", DENY),
    ("echo $(echo $(gh pr merge 5))", DENY),
    ("echo '$(gh pr merge 5)'", ALLOW),
    # A comment is not run, and an apostrophe in one opened a quote shlex
    # never saw closed: an ordinary multi-line edit was refused as
    # unparsable. The line after it is still judged, and a `#` inside a word
    # or in quotes opens no comment.
    ("echo a # it's", ALLOW),
    ("# it's done", ALLOW),
    ("x=1\n# it's a note\necho ok", ALLOW),
    ("f() { python3 - \"$@\" <<'EOF'\nprint(1)\nEOF\n}\n# the user's\nf a", ALLOW),
    ("# it's\ngh pr merge 5", DENY),
    ("echo ok # it's\ngh pr merge 5", DENY),
    ("echo a#b'; gh pr merge 5 #'", ALLOW),
    ("echo a#b; gh pr merge 5", DENY),
    ("echo \"# it's\"; gh pr merge 5", DENY),
    ("gh pr comment 1 --body-file - <<'EOF'\nrun $(gh pr merge 5) later\nEOF", ALLOW),
    ("echo \"a ->(b\"", ALLOW),
    ("x=$(git rev-parse HEAD); echo $x", ALLOW),
    ("if git diff --quiet; then echo clean; fi", ALLOW),
    # ...and what must still go through.
    ("gh api repos/o/r/pulls/5/merge", ALLOW),
    ("gh api repos/o/r/pulls/5", ALLOW),
    ("bash -c 'npm run lint'", ALLOW),
    ("(cd app && npm test)", ALLOW),
    ("b=feat/x; git push origin HEAD:$b", ALLOW),
    ("git push origin HEAD:refs/heads/feat/x", ALLOW),
    ("gh pr merge 82", DENY),
    ("timeout 5 gh pr merge 82", DENY),
    ("timeout -k 3 5 gh pr merge 82", DENY),
    ("xargs -n1 gh pr merge", DENY),
    ("stdbuf -o0 vercel --prod", DENY),
    ("nice -n 5 vercel --prod", DENY),
    ("setsid gh pr merge 82", DENY),
    ("sudo /usr/bin/gh pr merge 82", DENY),
    ("npm run db:promote", DENY),
    ("npm run env:prod", DENY),
    ("git push origin main", DENY),
    ("stdbuf -o0 git push origin main", DENY),
    ("timeout 5 git push origin main", DENY),
    ("git push origin HEAD:main", DENY),
    ("git push --force origin feat/x", DENY),
    ("git push --no-verify origin feat/x", DENY),
    ("git push origin --all", DENY),
    ("gh pr -R owner/repo merge 5", DENY),
    ("gh pr --repo=owner/repo merge 5", DENY),
    ("gh -R owner/repo pr merge 5", DENY),
    ("gh pr -R owner/repo view 5", ALLOW),
    ("git push origin +feat/x", DENY),
    ("git push -uf origin feat/x", DENY),
    ("git push -fq origin feat/x", DENY),
    ("git push --no-verif origin feat/x", DENY),
    ("git push --forc origin feat/x", DENY),
    ("git -c core.hooksPath=/dev/null push origin feat/x", DENY),
    ("git -c core.hooksPath=/dev/null status", DENY),
    ("git config core.hooksPath /dev/null", DENY),
    ("git config --local core.hooksPath /dev/null", DENY),
    ("git config --unset core.hooksPath", DENY),
    ("git config set core.hooksPath /dev/null", DENY),
    # Reading the key, or a word that mentions it, changes nothing.
    ("git config --get core.hooksPath", ALLOW),
    ("git config core.hooksPath", ALLOW),
    ("git config get core.hooksPath", ALLOW),
    ("git config --show-origin --get core.hooksPath", ALLOW),
    ("git log --grep core.hooksPath", ALLOW),
    ("git push -n origin feat/x", ALLOW),
    ("git push -u origin feat/x", ALLOW),
    ("git push --mirror origin", DENY),
    ("git push --branches origin", DENY),
    # git's own options before the subcommand: every one of these went through,
    # found by a friction review.
    ("git -C /home/x/myapp push origin main", DENY),
    ("git -C ~/myapp push origin main", DENY),
    ("git --git-dir=/home/x/myapp/.git push origin main", DENY),
    ("git --git-dir /home/x/myapp/.git push origin main", DENY),
    ("git -c core.x=1 push origin main", DENY),
    ("git --no-pager -C x push origin HEAD:main", DENY),
    ("git -C /home/x/myapp push --force origin feat/x", DENY),
    ("git -C /home/x/myapp push --no-verify origin feat/x", DENY),
    ("git -C /home/x/myapp push origin feat/x", ALLOW),
    ("git -C /home/x/myapp log main", ALLOW),
    ("echo hi;gh pr merge 82", DENY),
    # A package runner is a wrapper like any other, and every one of these went
    # through until a fixing session found the shape by accident.
    ("npx vercel --prod", DENY),
    ("npx -y vercel deploy --prod", DENY),
    ("npx --yes vercel@59.17.0 --prod", DENY),
    ("npx --package vercel vercel --prod", DENY),
    ("bunx vercel --prod", DENY),
    ("pnpm dlx vercel --prod", DENY),
    ("yarn dlx vercel --prod", DENY),
    ("npx gh pr merge 82", DENY),
    # An assignment whose value is a command substitution spans several words.
    # Skipping only the first left `f)` as the command's name, and that bypassed
    # the whole table — a merge and a push to main among it.
    ("VERCEL_TOKEN=$(cat f) npx vercel --prod", DENY),
    ("TOKEN=$(cat f) gh pr merge 82", DENY),
    ("TOKEN=$(cat f) git push origin main", DENY),
    ("A=`cat f` gh pr merge 82", DENY),
    ("A=$(cat f) B=plain gh pr merge 82", DENY),
    # A bracket in quotes inside a substitution is text: the `)` in the pattern
    # closed the body early, and a read-only grep was refused as unparsable.
    ("n=$(grep -n '^ [0-9]*) x' f | cut -d: -f1); sed -n \"$((n)),$((n+30))p\" f", ALLOW),
    ("x=$(echo ')'; gh pr merge 5)", DENY),
    ("x=$(echo \")\"; gh pr merge 5)", DENY),
    ("x=$(echo \"$(gh pr merge 5)\")", DENY),
    ("x=$(echo 'open", DENY),
    # A heredoc's body is data whatever its delimiter: an apostrophe there is
    # no quote, and the commit message written this way was refused.
    ("echo \"$(cat <<EOF\nIt's done\nEOF\n)\"", ALLOW),
    ("x=$(cat <<EOF\nIt's\nEOF\n); y=$(gh pr merge 5)", DENY),
    ("x=$(cat <<-EOF\n\tIt's )\n\tEOF\n)$(gh pr merge 5)", DENY),
    # An unquoted heredoc expands $( … ), and a quoted one does not.
    ("x=$(cat <<EOF\nIt's $(gh pr merge 5)\nEOF\n)", DENY),
    ("cat <<EOF\nIt's $(gh pr merge 5)\nEOF", DENY),
    ("cat <<'EOF'\nIt's $(gh pr merge 5)\nEOF", ALLOW),
    # A here-string, a padded delimiter, `EOF)` and a comment end nothing early.
    ("x=$(tr a b <<<hi\n); y=$(gh pr merge 5)", DENY),
    ("x=$(tr a b <<<hi)", ALLOW),
    ("x=$(cat <<EOF\n  EOF\nIt's\nEOF\n); y=$(gh pr merge 5)", DENY),
    ("x=$(cat <<EOF\nIt's\nEOF\n  )", ALLOW),
    ("x=$(cat <<EOF\nhi\nEOF); y=$(gh pr merge 5)", DENY),
    ("x=$(echo a # <<EOF\n); y=$(gh pr merge 5)", DENY),
    # A `#` inside a word is no comment, and a delimiter is the whole word.
    ("echo a\\ #$(gh pr merge 5)", DENY),
    ("echo ${x/ #/}$(gh pr merge 5)", DENY),
    ("echo ${x:- #}$(gh pr merge 5)", DENY),
    ("cat <<END-MSG\nIt's\nEND-MSG", ALLOW),
    # `${…}` has quotes of its own, and `<<=` is arithmetic.
    ("echo \"${x:-\"} #$(gh pr merge 5)\"}\"", DENY),
    ("echo \"${x:-'}'}\" #$(gh pr merge 5)", ALLOW),
    ("(( a <<= 1 ))\necho ok", ALLOW),
    ("cat <<=E\n# $(gh pr merge 5)\n=E", DENY),
    ("echo ${x:-<(gh pr merge 5)}", DENY),
    ("echo ${x:->(gh pr merge 5)}", DENY),
    ("echo \"${x:-<(gh pr merge 5)}\"", ALLOW),
    ("echo $${x ; echo ok", ALLOW),
    ("cat <<E\"OF\"\nIt's $(gh pr merge 5)\nEOF", ALLOW),
    ("x=$(cat <<END-MSG\nIt's\nEND-MSG\n); y=$(gh pr merge 5)", DENY),
    # Reading Vercel deploys nothing, and a fixing session needs it: the preview
    # regression fails on an environment this tree cannot see otherwise.
    ("vercel env ls preview", ALLOW),
    ("npx vercel env ls preview", ALLOW),
    ("vercel inspect https://x.vercel.app", ALLOW),
    ("vercel ls agora", ALLOW),
    ("vercel logs https://x.vercel.app", ALLOW),
    ("vercel whoami", ALLOW),
    # `rollback status` answers whether a rollback is in flight and moves
    # nothing — the same class of read, and one a session investigating a red
    # production regression has a reason to make.
    ("vercel rollback status", ALLOW),
    ("vercel rollback status agora", ALLOW),
    ("vercel crons ls", ALLOW),
    ("vercel crons add", DENY),
    # `project inspect` shows a project's settings: a read like the rest.
    ("vercel project inspect app", ALLOW),
    ("npx --yes vercel@latest projects inspect app --scope t", ALLOW),
    # Without a name it inspects the linked project, and in a tree with no
    # link the CLI offers to link it, which `--yes` accepts. A flag's value
    # is never the name.
    ("vercel project inspect", DENY),
    ("vercel project inspect --yes", DENY),
    ("vercel project inspect --scope t", DENY),
    ("vercel projects inspect --cwd app", DENY),
    # Help and the version print and stop: nothing is deployed. A flag's
    # value is never one (`--cwd --help` names a directory).
    ("vercel --help", ALLOW),
    ("vercel -h", ALLOW),
    ("vercel deploy --help", ALLOW),
    ("vercel --version", ALLOW),
    ("vercel --cwd --help --prod", DENY),
    ("vercel deploy --prod -- --help", DENY),
    ("vercel project add app", DENY),
    ("vercel project rm app", DENY),
    # Writing to Vercel is still the human's step, subcommand or not.
    ("vercel", DENY),
    ("vercel --prod", DENY),
    ("vercel deploy", DENY),
    ("vercel env add R2_BUCKET", DENY),
    ("vercel env rm R2_BUCKET", DENY),
    ("vercel promote dpl_x", DENY),
    # Rolling production back is the orchestrator's, not a session's: it has the
    # deployment to go back to on record and classifies the branch's migrations
    # first. Every way round the plain form is closed too — the runner, the
    # path, and a flag standing before the subcommand.
    ("vercel rollback https://x.vercel.app", DENY),
    ("vercel rollback dpl_x", DENY),
    ("npx vercel rollback dpl_x", DENY),
    ("/usr/bin/vercel rollback dpl_x", DENY),
    ("vercel --yes rollback dpl_x", DENY),
    ("vercel rollback dpl_x", DENY),
    ("vercel link", DENY),
    # A step's own work is allowed.
    ("git push origin feat/x", ALLOW),
    ("git push -u origin feat/x", ALLOW),
    ("gh pr view 82", ALLOW),
    ("npm run typecheck", ALLOW),
    ("npm run lint", ALLOW),
    ("npx playwright test", ALLOW),
    ("npx tsc --noEmit", ALLOW),
]

# Step 2 does not open the pull request — that is step 3's work.
BY_STEP = [
    ("gh pr create --base main", "code", DENY),
    ("timeout 5 gh pr create --base main", "code", DENY),
    ("gh pr create --base main", "pr", ALLOW),
]


def const(name, constant):
    """A top-level constant from a hook's file, without running it."""
    tree = ast.parse(io.open(os.path.join(HOOKS, name), encoding="utf-8").read())
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == constant:
                    return ast.literal_eval(node.value)
    raise AssertionError("no %s in %s" % (constant, name))


DENIAL_SUBJECTS = [
    ("vercel env ls preview", True),
    ("grep -rn 'vercel' docs", True),
    ("npm --silent run db:promote", False),
    ("timeout 5 gh pr create --base main", False),
    ("grep 'gh pr create' docs", True),
]


def run_denials():
    """(subject, whether it reached the log) for a transcript of refusals."""
    import shutil
    tmp = tempfile.mkdtemp(prefix="hooks-denials-")
    try:
        subprocess.run(["git", "init", "-q", PRODUCT], check=True)
        path = os.path.join(tmp, "t.jsonl")
        with open(path, "w") as fh:
            for i, (command, _) in enumerate(DENIAL_SUBJECTS):
                fh.write(json.dumps({"message": {"content": [{
                    "type": "tool_use", "id": "t%d" % i, "name": "Bash",
                    "input": {"command": command}}]}}) + "\n")
                fh.write(json.dumps({"toolDenialKind": "automode-blocked",
                                     "toolUseResult": "blocked %d" % i,
                                     "message": {"content": [{
                                         "type": "tool_result", "tool_use_id": "t%d" % i}]}}) + "\n")
        out = subprocess.run(
            [sys.executable, "-c",
             "import importlib.util, json, sys; "
             "s = importlib.util.spec_from_file_location('c', sys.argv[1]); "
             "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); "
             "print(json.dumps([d[1] for d in m.denials(sys.argv[2], 'code')]))",
             os.path.join(HOOKS, "collect-denials.py"), path],
            capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=PRODUCT))
        logged = json.loads(out.stdout or "[]")
        # Outside any repository the policy is unknown, and every refusal is
        # logged rather than the script falling over on the way.
        bare = subprocess.run(
            [sys.executable, "-c",
             "import importlib.util, sys; "
             "s = importlib.util.spec_from_file_location('c', sys.argv[1]); "
             "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); "
             "print(len(m.denials(sys.argv[2], 'code')))",
             os.path.join(HOOKS, "collect-denials.py"), path],
            capture_output=True, text=True, cwd=tmp,
            env=dict(os.environ, CLAUDE_PROJECT_DIR=tmp))
        return [(c, ("Bash: " + c) in logged) for c, _ in DENIAL_SUBJECTS] + \
            [("outside a repository", bare.stdout.strip() == str(len(DENIAL_SUBJECTS)))]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    failures = []
    broken_cases = []

    for command, want in PLANNING:
        got = run("no-code-in-planning.py", command)
        if got != want:
            failures.append(("plan", command, want, got))

    for command, want in FORBIDDEN:
        got = run("forbidden-commands.py", command, step="review", cwd=PRODUCT,
                  env={"CLAUDE_PROJECT_DIR": PRODUCT})
        if got != want:
            failures.append(("review", command, want, got))

    # A push to `main` in a throwaway repository under the temp root is not the
    # push the ban is about; anything that could reach a network remote still is.
    import tempfile, shutil
    scratch = tempfile.mkdtemp(prefix="hooks-push-")
    try:
        clone = os.path.join(scratch, "clone")
        subprocess.run(["git", "init", "-q", "-b", "main", clone], check=True)
        feature = os.path.join(scratch, "feature")
        subprocess.run(["git", "init", "-q", "-b", "feat/x", feature], check=True)
        subprocess.run(["git", "-C", feature, "remote", "add", "origin",
                        "https://github.com/o/r.git"], check=True)
        subprocess.run(["git", "-C", clone, "remote", "add", "origin",
                        "https://github.com/o/r.git"], check=True)
        home = os.path.expanduser("~")
        bare_scratch = os.path.join(scratch, "b")
        subprocess.run(["git", "init", "-q", "-b", "main", bare_scratch], check=True)
        subprocess.run(["git", "-C", bare_scratch, "remote", "add", "origin", "../o.git"], check=True)
        push_cases = [
            # The exact command a review subagent once lost.
            ("cd " + scratch + " && rm -rf exp && mkdir exp && cd exp && "
             "export GIT_CONFIG_GLOBAL=/dev/null GIT_AUTHOR_NAME=a "
             "GIT_AUTHOR_EMAIL=a@b; git init -q --bare -b main o.git; "
             "git init -q -b main w; cd w; git remote add origin ../o.git; "
             "echo 1>f; git add f; git commit -qm 1; git push -q origin main; "
             "cd ..; git clone -q o.git x; cd x; git push -q origin main; "
             "echo ls=$?", home, ALLOW),
            ("cd " + scratch + " && git push ../o.git main", home, ALLOW),
            ("git push origin main", scratch + "/new", ALLOW),
            # A bare push there is the same push, and is not refused either.
            ("git push", bare_scratch, ALLOW),
            ("git push -u", bare_scratch, ALLOW),
            # A review session: the scratch path in a variable.
            ("S=" + scratch + "; cd $S/w && git remote add origin ../o.git "
             "&& git push -q origin HEAD:main", home, ALLOW),
            ("export S=" + scratch + "; cd ${S}/w && git push ../o.git main",
             home, ALLOW),
            # A review session: --git-dir in a heredoc after the push.
            ("cd " + scratch + " && rm -rf t && mkdir t && cd t && "
             "git init -q --bare -b main o.git && git init -q -b main w && "
             "cd w && git commit -q --allow-empty -m a && "
             "git push -q ../o.git main && cd .. && cat > up.sh <<'EOF'\n"
             "git --git-dir=\"$1\" update-ref -d refs/heads/x\n"
             "exec git upload-pack \"$1\"\nEOF\necho done", home, ALLOW),
            ("cd " + scratch + " && git --git-dir=o.git log && "
             "git push ../o.git main", home, ALLOW),
            ("cd " + scratch + " && export GIT_DIR=" + home + "/myapp/.git "
             "&& git push origin main", home, DENY),
            # `-C` is a `cd` for that one call: into a scratch repository it
            # passes, out of one it does not, and the next call is not moved.
            ("git -C " + scratch + " push ../o.git main", home, ALLOW),
            ("git -C " + home + "/myapp push origin main", scratch, DENY),
            ("git -C " + scratch + " status && git push origin main", home,
             DENY),
            ("cd " + scratch + " && git --git-dir=" + home + "/myapp/.git "
             "push origin main", home, DENY),
            ("cd " + scratch + " && git -c remote.o.url=$U push o main",
             home, DENY),
            ("S=$(pwd); cd $S && git push ../o.git main", home, DENY),
            ("S=" + scratch + "; S=$HOME; cd $S && git push ../o.git main",
             home, DENY),
            ("S=" + scratch + " true; cd $S && git push ../o.git main",
             home, DENY),
            ("S=" + scratch + "; cd '$S' && git push ../o.git main",
             home, DENY),
            # Still the project, or not provably a scratch repository.
            ("git push origin main", home, DENY),
            ("cd " + scratch + " && git clone https://github.com/o/r x && "
             "cd x && git push origin main", home, DENY),
            ("cd " + scratch + " && git push git@github.com:o/r.git main",
             home, DENY),
            ("cd " + clone + " && git push origin main", home, DENY),
            ("git push origin main", clone, DENY),
            ("cd " + scratch + " && git remote add origin \"$U\" && "
             "git push origin main", home, DENY),
            ("cd " + scratch + " && GIT_DIR=" + home + "/myapp/.git "
             "git push origin main", home, DENY),
            ("cd ~/myapp && git push origin main", scratch, DENY),
            ("cd $HOME/x && git push origin main", scratch, DENY),
            ("cd " + scratch + "; cd -; git push origin main", home, DENY),
            ("(cd " + scratch + "); git push origin main", home, DENY),
            ("cd " + scratch + "/../.." + home + " && git push origin main",
             home, DENY),
            ("cd " + scratch + " && git push --force origin feat/x", home, DENY),
            # HEAD and @ are the branch checked out: on main, main.
            ("git push origin HEAD", clone, DENY),
            ("git push -u origin @", clone, DENY),
            ("git push origin +HEAD", clone, DENY),
            ("git push origin HEAD", feature, ALLOW),
            ("git push -u origin @", feature, ALLOW),
            # A subshell ends with its `cd`; the bare push after it is still
            # judged where the line runs.
            ("(npm test) && git push", clone, DENY),
            ("(cd " + feature + " && npm test) && git push origin HEAD", clone, DENY),
            ("(cd " + clone + " && npm test) && git push origin HEAD", feature, ALLOW),
            ("(cd " + clone + " && git push origin HEAD)", feature, DENY),
            # Where the directory cannot be told, a push naming no branch is
            # refused: unknown counts as main.
            ("cd $HOME/myapp && git push", feature, DENY),
            ("pushd ~/myapp && git push", feature, DENY),
            ("cd $X && git push origin HEAD", feature, DENY),
            ("cd $X && git push origin feat/x", feature, ALLOW),
            ("git push -o ci.skip origin", clone, DENY),
            # A substitution inside a subshell does not end it.
            ("(cd " + clone + "; x=$(git rev-parse HEAD); git push)", feature, DENY),
            # A substitution runs where the line has got to.
            ("cd " + clone + " && out=$(git push origin 2>&1)", feature, DENY),
            ("cd " + feature + " && out=$(git push origin HEAD 2>&1)", feature, ALLOW),
            ("{ npm test; } && git push", clone, DENY),
            ("{ cd " + clone + "; } && git push", feature, DENY),
        ]
        for command, cwd, want in push_cases:
            got = run("forbidden-commands.py", command, step="review", cwd=cwd)
            if got != want:
                failures.append(("push", command, want, got))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    # sclaude's own checkout is never pushed by a session, to any branch and in
    # any spelling: the repository is public and the session works from a
    # private product, so sclaude publishes a workshop's change itself.
    # Committing is not pushing, and the product is still the product.
    own = os.path.realpath(os.path.join(HOOKS, "..", ".."))
    above, name = os.path.split(own)
    product_tree = tempfile.mkdtemp(prefix="hooks-product-")
    subprocess.run(["git", "init", "-q", "-b", "main", product_tree], check=True)
    try:
        own_cases = [
            ("git -C " + own + " push origin main", None, DENY),
            ("cd " + own + " && git push origin HEAD:main", None, DENY),
            ("cd " + own + "/sclaude && git push -u origin main", None, DENY),
            ("cd " + own + " && git push origin dev/x", None, DENY),
            # `~` is the home directory, as bash has it.
            ("git -C ~/" + name + " push origin dev/x", {"HOME": above}, DENY),
            ("cd ~/" + name + " && git push origin dev/x", {"HOME": above}, DENY),
            ("git -C " + own + " push https://github.com/o/r.git dev/x", None, DENY),
            ("GIT_DIR=" + own + "/.git git push origin dev/x", None, DENY),
            ("cd \"$X\" && git -C " + own + " push origin dev/x", None, DENY),
            ("git -C " + own + " commit -m x", None, ALLOW),
            # The product is still the product.
            ("git push origin main", None, DENY),
            ("git push origin feat/x", None, ALLOW),
            ("cd \"$X\" && git push origin feat/x", None, ALLOW),
            ("git -C " + product_tree + " push origin feat/x", None, ALLOW),
        ]
        for step in ("code", "friction"):
            for command, env, want in own_cases:
                full = dict(env or {})
                full["CLAUDE_PROJECT_DIR"] = product_tree
                got = run("forbidden-commands.py", command, step=step, cwd=product_tree, env=full)
                if got != want:
                    failures.append(("own-" + step, command, want, got))
    finally:
        shutil.rmtree(product_tree, ignore_errors=True)

    # `sclaude core-open` is refused a step's session, its friction review
    # changing sclaude; the reviews (--step friction) open the workshop.
    for command, step, want in (("sclaude core-open", "code", DENY),
                                ("/x/bin/sclaude core-open", "review", DENY),
                                ("cd sub && sclaude core-open", "pr", DENY),
                                ("sclaude core-open", "sync", DENY),
                                ("sclaude core-open", "friction", ALLOW),
                                ("sclaude core-ready", "code", ALLOW),
                                # core-send is the person's, at every step.
                                ("sclaude core-send", "friction", DENY),
                                ("env -u SCLAUDE_SESSION sclaude core-send", "friction", DENY),
                                ("SCLAUDE_SESSION= sclaude core-send", "code", DENY),
                                ("sclaude checks 5", "review", ALLOW)):
        got = run("forbidden-commands.py", command, step=step, cwd=PRODUCT,
                  env={"CLAUDE_PROJECT_DIR": PRODUCT})
        if got != want:
            failures.append(("core-open", command, want, got))
    # The feature's audit trail is sclaude's to write, at every step: not
    # through the file, not through audit.py add; reading it is free.
    trail = os.path.join(PRODUCT, ".sclaude", "local", "feature", "audit.jsonl")
    audit_cases = (
        ("forbidden-commands.py", "Bash", {"command": "python3 /x/sclaude/lib/core/audit.py add . '{}'"}, DENY),
        ("forbidden-commands.py", "Bash", {"command": "cd sub && python3 audit.py add . x"}, DENY),
        ("forbidden-commands.py", "Bash", {"command": "python3 audit.py session-end . s 0 x"}, DENY),
        ("forbidden-commands.py", "Bash", {"command": "printf 'x\\0' | python3 audit.py session-start . s code"}, DENY),
        ("forbidden-commands.py", "Bash", {"command": "python3 audit.py verify ."}, ALLOW),
        ("write-guard.py", "Write", {"file_path": trail, "content": "{}"}, DENY),
        ("write-guard.py", "Edit", {"file_path": ".sclaude/local/feature/audit.jsonl"}, DENY),
        ("write-guard.py", "Bash", {"command": "echo '{}' >> .sclaude/local/feature/audit.jsonl"}, DENY),
        ("write-guard.py", "Bash", {"command": "cat .sclaude/local/feature/audit.jsonl"}, ALLOW),
        ("write-guard.py", "Write", {"file_path": ".sclaude/local/feature/notes.md"}, ALLOW),
    )
    for hook, tool, given_input, want in audit_cases:
        got = run(hook, None, step="code", tool=tool, tool_input=given_input, cwd=PRODUCT,
                  env={"CLAUDE_PROJECT_DIR": PRODUCT},
                  extra=("--lenient",) if hook == "write-guard.py" else ())
        if got != want:
            failures.append(("audit", "%s %s" % (tool, given_input), want, got))
    # Step 1's refusal of them says why, not "writing is forbidden", and ends
    # as the hook's own; a write in the same command keeps the write's reason.
    for command, core in (("sclaude core-send", True),
                          ("sclaude core-ready && echo x > src/a.ts", False),
                          ('git commit -m "run sclaude core-ready later"', False)):
        done = subprocess.run([sys.executable, os.path.join(HOOKS, "no-code-in-planning.py")],
                              input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}),
                              text=True, capture_output=True, timeout=20, cwd=PRODUCT,
                              env=dict(os.environ, CLAUDE_PROJECT_DIR=PRODUCT))
        try:
            reason = json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        except (ValueError, KeyError):
            failures.append(("plan-core-reason", command, "not refused", done.stdout))
            continue
        said = "person's" in reason and reason.endswith("carry on with the step's own work.")
        if said != core:
            failures.append(("plan-core-reason", command, core, reason))
    # Its refusal sends the step on with its work, not to the person.
    done = subprocess.run([sys.executable, os.path.join(HOOKS, "forbidden-commands.py"),
                           "--step", "code", "--root", PRODUCT],
                          input=json.dumps({"tool_name": "Bash",
                                            "tool_input": {"command": "sclaude core-open"}}),
                          text=True, capture_output=True, timeout=20,
                          env=dict(os.environ, CLAUDE_PROJECT_DIR=PRODUCT))
    reason = json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    if not reason.endswith("carry on with the step's own work.") or "stop" in reason:
        failures.append(("core-open", "sclaude core-open", "goes on with the step", reason))

    for command, step, want in BY_STEP:
        got = run("forbidden-commands.py", command, step=step)
        if got != want:
            failures.append((step, command, want, got))

    # Writing with the file tools at step 1 — past the command parsing.
    for path, want in ((os.path.expanduser("~/.claude/plans/x.md"), ALLOW),
                       (SCRATCH + "/p/s/scratchpad/ur.md", ALLOW),
                       ("/home/u/myapp/app/page.tsx", DENY)):
        got = run("no-code-in-planning.py", None, tool="Write",
                  tool_input={"file_path": path})
        if got != want:
            failures.append(("plan", "Write " + path, want, got))

    # A feature with a database of its own: the CLI already points at it, and
    # --workdir is the one way past that, to somebody else's stack.
    own = "/tmp/feature-x/.sclaude/local/feature/supabase"
    workdir_cases = [
        # A plain reset of its own stack empties it for good: it goes through
        # `sclaude dev --rebuild-db`, which fills it again.
        ("npx supabase db reset", {"SUPABASE_WORKDIR": own}, DENY),
        ("supabase db reset --local --workdir " + own, {"SUPABASE_WORKDIR": own}, DENY),
        ("npx supabase db reset", {}, ALLOW),
        ("npx supabase migration up", {"SUPABASE_WORKDIR": own}, ALLOW),
        ("npx supabase migration up --workdir " + own, {"SUPABASE_WORKDIR": own}, ALLOW),
        ("npx --yes supabase db reset --workdir /home/u/myapp",
         {"SUPABASE_WORKDIR": own}, DENY),
        ("supabase db reset --workdir=/elsewhere", {"SUPABASE_WORKDIR": own}, DENY),
        ("supabase --workdir ../other db reset; echo \"$(echo \"it's\")\"", {"SUPABASE_WORKDIR": own}, DENY),
        ("bash <<EOF\nsupabase --workdir ../other db reset\nEOF", {"SUPABASE_WORKDIR": own}, DENY),
        ("bash -c \"$(cat <<EOF\nsupabase --workdir ../other db reset\nEOF\n)\"", {"SUPABASE_WORKDIR": own}, DENY),
        # A heredoc that only feeds a file is a note, not a call: a session
        # writing down a refusal it had met was refused again for the text.
        ("cat >> notes.log <<'EOF'\nrefused: npx supabase status --workdir /tmp/x\nEOF\n"
         "python3 - <<'EOF'\nprint(1)\nEOF\necho ok", {"SUPABASE_WORKDIR": own}, ALLOW),
        ("tee -a notes.log <<EOF >/dev/null\nsupabase db reset --workdir /tmp/x\nEOF",
         {"SUPABASE_WORKDIR": own}, ALLOW),
        ("cat >> log <<'A' || echo failed\nrefused: supabase db reset --workdir /x\nA",
         {"SUPABASE_WORKDIR": own}, ALLOW),
        ("cat - - >> log <<A <<B\nx\nA\nnote supabase db reset --workdir /x\nB",
         {"SUPABASE_WORKDIR": own}, ALLOW),
        ("cat >> log <<'A'\nrefused: supabase db reset --workdir /x\nA\n: > b\ncat > b <<'B'\nB",
         {"SUPABASE_WORKDIR": own}, ALLOW),
        # …but one piped on, or opened by anything that can run it, still counts.
        ("cat <<EOF | bash\nsupabase --workdir ../other db reset\nEOF", {"SUPABASE_WORKDIR": own}, DENY),
        ("sh -s <<'EOF'\nsupabase --workdir ../other db reset\nEOF", {"SUPABASE_WORKDIR": own}, DENY),
        ("cat >> notes.log <<'EOF'\nfine\nEOF\nsupabase --workdir ../other db reset",
         {"SUPABASE_WORKDIR": own}, DENY),
        # No stack of its own — the flag is nobody's business here.
        ("supabase db reset --workdir /elsewhere", {}, ALLOW),
    ]
    for command, env, want in workdir_cases:
        got = run("forbidden-commands.py", command, step="code", env=env)
        if got != want:
            failures.append(("workdir", command, want, got))

    # A schema change aimed at a shared cloud project is asked about, not
    # refused: the person may mean it, but database work belongs on the local
    # environment. A tree whose guard says "dev", in a project whose local
    # environment is "localdb".
    import tempfile, shutil
    tree = tempfile.mkdtemp(prefix="hooks-shared-")
    try:
        os.makedirs(os.path.join(tree, "supabase", ".temp"))
        with open(_cfg(os.path.join(tree, ".sclaude/config.json")), "w") as fh:
            json.dump({"database": {"local": {"environment": "localdb"}},
                       "environments": {"dev": {"env": ".env.dev"},
                                        "localdb": {"env": ".env.localdb"},
                                        "prod": {"env": ".env.prod", "protected": True}}}, fh)
        refs = {"dev": "devdevdevdevdevdevde", "prod": "prodprodprodprodprod"}
        for name in ("dev", "localdb", "prod"):
            with open(os.path.join(tree, ".env." + name), "w") as fh:
                url = ("https://%s.supabase.co" % refs[name]) if name in refs else "http://127.0.0.1:54321"
                fh.write("NEXT_PUBLIC_SUPABASE_URL=%s\n" % url)

        def guard(name):
            """Put the tree on an environment: .env.local and the CLI link agree."""
            link = os.path.join(tree, ".env.local")
            if os.path.lexists(link):
                os.remove(link)
            os.symlink(".env." + name, link)
            ref = os.path.join(tree, "supabase", ".temp", "project-ref")
            if name in refs:
                with open(ref, "w") as fh:
                    fh.write(refs[name])
            elif os.path.exists(ref):
                os.remove(ref)

        def verdict(command, cwd=None):
            # The tree is its own main checkout here: the environments are
            # read from main's config, and this tree's is the one under test.
            argv = [sys.executable, os.path.join(HOOKS, "forbidden-commands.py"), "--step", "code",
                    "--root", tree]
            full = dict(os.environ, CLAUDE_PROJECT_DIR=tree)
            full.pop("SUPABASE_WORKDIR", None)
            out = subprocess.run(argv, input=json.dumps({"tool_name": "Bash", "cwd": cwd or tree,
                                 "tool_input": {"command": command}}),
                                 text=True, capture_output=True, timeout=20, env=full).stdout
            try:
                return (json.loads(out).get("hookSpecificOutput") or {}).get(
                    "permissionDecision") or "allow"
            except ValueError:
                return "allow"

        guard("dev")
        shared_cases = [
            ("npx supabase db push", "ask"),
            ("supabase migration up --linked", "ask"),
            ("supabase db reset --linked", "ask"),
            ("supabase migration up --remote", "ask"),
            ("supabase db reset --remote", "ask"),
            ("supabase migration up --remote=postgresql://u@db.example.com/p", "deny"),
            ("supabase db push --local", "allow"),  # the local stack, named
            ("supabase --log-level debug db push", "ask"),
            ("supabase --debug db push", "ask"),
            # A local URL is the local database: no question about "dev".
            ("supabase migration up --db-url postgresql://postgres:postgres@127.0.0.1:54322/postgres", "allow"),
            ("supabase db reset --remote=postgresql://postgres:postgres@127.0.0.1:54322/postgres", "allow"),
            ("supabase db push --remote=postgresql://postgres:postgres@127.0.0.1:54322/postgres", "allow"),
            # Another database named outright is refused, not asked about.
            ("supabase db reset --db-url postgres://u@db.prod.example.com/postgres", "deny"),
            ("supabase migration up --remote=prodprodprodprodprod", "deny"),
            ("supabase migration down --linked --last 2", "ask"),
            ("supabase migration down --db-url postgres://u@db.prod.example.com/postgres", "deny"),
            ("supabase migration down --last 1", "allow"),  # the local stack
            # CLI 3 takes --remote's value after a space too.
            ("supabase migration down --remote postgresql://u@db.prod.example.com/postgres --last 5", "deny"),
            ("supabase db push --remote prodprodprodprodprod", "deny"),
            ("supabase db push --remote postgresql://postgres:postgres@127.0.0.1:54322/postgres", "allow"),
            ("supabase migration up", "allow"),     # the local stack
            ("supabase db reset", "allow"),
            ("supabase migration list", "allow"),
        ]
        for command, want in shared_cases:
            got = verdict(command)
            if got != want:
                failures.append(("shared", command, want, got))
        guard("localdb")
        # On the local environment, a reset aimed at production by URL is
        # still refused: the question is skipped there.
        if verdict("supabase migration down --remote postgresql://u@db.prod.example.com/postgres") != "deny":
            failures.append(("shared", "migration down --remote <prod url> on localdb", "deny",
                             verdict("supabase migration down --remote postgresql://u@db.prod.example.com/postgres")))
        if verdict("supabase db reset --remote=postgresql://u@db.prod.example.com/postgres") != "deny":
            failures.append(("shared", "db reset --remote=<prod url> on localdb", "deny",
                             verdict("supabase db reset --remote=postgresql://u@db.prod.example.com/postgres")))
        if verdict("npx supabase db push") != "allow":
            failures.append(("shared", "db push on localdb", "allow", verdict("npx supabase db push")))
        # .env.local on localdb while the CLI is still linked to a hosted
        # project: `db push` obeys the link, so it is not settled, and refused.
        with open(os.path.join(tree, "supabase", ".temp", "project-ref"), "w") as fh:
            fh.write(refs["prod"])
        if verdict("npx supabase db push") != "deny":
            failures.append(("shared", "db push with a stale link", "deny", verdict("npx supabase db push")))
        guard("dev")
        # Pointing .env.local at production's file is the switch to production.
        for command, want in (("ln -sfn .env.prod .env.local", "deny"),
                              ("cp .env.prod .env.local", "deny"),
                              ("ln -sfn .env.localdb .env.local", "allow")):
            if verdict(command) != want:
                failures.append(("shared", command, want, verdict(command)))
        # Which environment is protected is main's to say, not the tree's: a
        # session that drops "protected" from prod in its copy still may not
        # push there.
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        subprocess.run(["git", "init", "-q", "-b", "main", tree], check=True)
        subprocess.run(["git", "-C", tree, "add", ".sclaude/config.json"], check=True)
        subprocess.run(["git", "-C", tree, "commit", "-qm", "config"], check=True, env=env)
        subprocess.run(["git", "-C", tree, "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)
        with open(os.path.join(tree, ".sclaude/config.json")) as fh:
            edited = json.load(fh)
        edited["environments"]["prod"].pop("protected")
        with open(os.path.join(tree, ".sclaude/config.json"), "w") as fh:
            json.dump(edited, fh)
        guard("prod")
        for command in ("supabase --debug db push", "supabase db --debug push",
                        "supabase --log-level debug db push", "supabase db push --remote",
                        "supabase db push --linked", "supabase db reset --remote",
                        "supabase migration up --linked", "supabase migration down --linked"):
            if verdict(command) != "deny":
                failures.append(("shared", command, "deny", verdict(command)))
        # --local is the local stack in either CLI, whatever the tree is on.
        if verdict("supabase db push --local") != "allow":
            failures.append(("shared", "db push --local on prod", "allow",
                             verdict("supabase db push --local")))
        if verdict("npx supabase db push") != "deny":
            failures.append(("shared", "db push to prod unprotected in the tree only", "deny",
                             verdict("npx supabase db push")))
        if verdict("ln -sfn .env.prod .env.local") != "deny":
            failures.append(("shared", "switch to prod unprotected in the tree only", "deny",
                             verdict("ln -sfn .env.prod .env.local")))
        subprocess.run(["git", "-C", tree, "update-ref", "-d", "refs/remotes/origin/main"], check=True)
        guard("dev")

        # mv and a redirection put production's file onto .env.local too.
        with open(os.path.join(tree, ".sclaude/config.json"), "w") as fh:
            json.dump({"environments": {"dev": {"env": ".env.dev"}, "localdb": {"env": ".env.localdb"},
                                        "prod": {"env": ".env.prod", "protected": True}}}, fh)
        for command, want in (("mv .env.prod .env.local", "deny"),
                              ("cat .env.prod > .env.local", "deny"),
                              ("cat .env.prod >> .env.local", "deny"),
                              ("cat .env.dev > .env.local", "allow"),
                              ("cat .env.prod | tee .env.local", "deny"),
                              ("cat .env.prod | cat > .env.local", "deny"),
                              ("tee .env.local < .env.prod", "deny"),
                              ("cat .env.dev | tee .env.local", "allow"),
                              ("cat .env.prod | sudo tee .env.local", "deny"),
                              ("cat .env.prod | command tee .env.local", "deny"),
                              ("cat .env.prod | dd of=.env.local", "deny"),
                              ("sh -c 'cat .env.prod' | tee .env.local", "deny"),
                              ("echo \"$(cat .env.prod)\" > .env.local", "deny"),
                              # Unrelated commands on one line are not a switch.
                              ("grep X .env.prod; echo Y=1 >> .env.local", "allow"),
                              ("diff .env.prod .env.dev && cat .env.dev > .env.local", "allow")):
            if verdict(command) != want:
                failures.append(("shared", command, want, verdict(command)))
        # A product whose link is another file (envLink) is guarded on that one.
        with open(os.path.join(tree, ".sclaude/config.json"), "w") as fh:
            json.dump({"envLink": ".env",
                       "environments": {"dev": {"env": ".env.dev"}, "localdb": {"env": ".env.localdb"},
                                        "prod": {"env": ".env.prod", "protected": True}}}, fh)
        for command, want in (("cp .env.prod .env", "deny"),
                              ("cat .env.prod | tee .env", "deny"),
                              ("cp .env.prod .env.local", "allow")):
            if verdict(command) != want:
                failures.append(("envLink", command, want, verdict(command)))
        with open(os.path.join(tree, ".sclaude/config.json"), "w") as fh:
            json.dump({"environments": {"dev": {"env": ".env.dev"}, "localdb": {"env": ".env.localdb"},
                                        "prod": {"env": ".env.prod", "protected": True}}}, fh)
        # Every protected environment, not only the one taken for production.
        open(os.path.join(tree, ".env.staging"), "w").close()
        with open(os.path.join(tree, ".sclaude/config.json"), "w") as fh:
            json.dump({"environments": {
                "dev": {"env": ".env.dev"},
                "staging": {"env": ".env.staging", "protected": True},
                "prod": {"env": ".env.prod", "protected": True, "siteUrl": "https://a.example"},
                "production": {"env": ".env.localdb", "protected": True, "siteUrl": "https://b.example"}}}, fh)
        for command, want in (("ln -sfn .env.staging .env.local", "deny"),
                              ("ln -sfn .env.prod .env.local", "deny"),
                              ("ln -sfn .env.dev .env.local", "allow")):
            if verdict(command) != want:
                failures.append(("shared", command, want, verdict(command)))
        # Main's config unreadable: nothing is put onto .env.local.
        with open(os.path.join(tree, ".sclaude/config.json"), "w") as fh:
            fh.write('{"environments": {},}')
        if verdict("ln -sfn .env.localdb .env.local") != "deny":
            failures.append(("shared", "switch with main's config unreadable", "deny",
                             verdict("ln -sfn .env.localdb .env.local")))

        # Environments in folders of their own share a file name: the file
        # itself decides, and dev is not taken for production.
        for env_name in ("dev", "prod"):
            os.makedirs(os.path.join(tree, "envs", env_name))
            open(os.path.join(tree, "envs", env_name, ".env"), "w").close()
        with open(os.path.join(tree, ".sclaude/config.json"), "w") as fh:
            json.dump({"environments": {"dev": {"env": "envs/dev/.env"},
                                        "prod": {"env": "envs/prod/.env", "protected": True}}}, fh)
        for command, want in (("cd envs && ln -sf prod/.env ../.env.local", "deny"),
                              ("cd envs/prod && cat .env > ../../.env.local", "deny"),
                              ("ln -sfn envs/dev/.env .env.local", "allow"),
                              ("ln -sfn envs/prod/.env .env.local", "deny"),
                              ("cp envs/prod/.env .env.local", "deny")):
            if verdict(command) != want:
                failures.append(("shared", command, want, verdict(command)))
        # The session's own directory is where a relative path starts, not
        # the tree's root.
        if verdict("ln -sf prod/.env ../.env.local", os.path.join(tree, "envs")) != "deny":
            failures.append(("shared", "a relative path from the session's directory", "deny",
                             verdict("ln -sf prod/.env ../.env.local", os.path.join(tree, "envs"))))
        if verdict("cat prod/.env | tee ../.env.local", os.path.join(tree, "envs")) != "deny":
            failures.append(("shared", "a pipeline from the session's directory", "deny",
                             verdict("cat prod/.env | tee ../.env.local", os.path.join(tree, "envs"))))
    finally:
        shutil.rmtree(tree, ignore_errors=True)

    # A plan is not shown for approval without its acceptance criteria. Only
    # inside a feature: the hook must not get in the way of someone else's
    # planning. The tree carries a `.sclaude/local/feature/` of its own, and the session's
    # directory is a level below it, as a step's may be.
    feature = tempfile.mkdtemp(prefix="hooks-plan-")
    try:
        os.makedirs(os.path.join(feature, ".sclaude/local/feature"))
        inside = os.path.join(feature, "app")
        os.makedirs(inside)
        plan_file = os.path.join(feature, "drafted.md")
        with open(plan_file, "w") as fh:
            fh.write("# P\n\nNo criteria in this one.\n")
        with_ac = "# P\n\n## Acceptance criteria\n\n- [ ] AC1. A guest sees it.\n"
        refactor = "# P\n\n## Acceptance criteria\n\nNo observable change: a rename.\n"
        bare = "# P\n\n## How\n\nJust do it.\n"
        plan_cases = [
            ("no criteria", {"plan": bare}, inside, DENY),
            ("criteria", {"plan": with_ac}, inside, ALLOW),
            ("declared none", {"plan": refactor}, inside, ALLOW),
            ("from planFilePath", {"planFilePath": plan_file}, inside, DENY),
            ("outside a feature", {"plan": bare}, tempfile.gettempdir(), ALLOW),
            ("unreadable file", {"planFilePath": plan_file + ".gone"}, inside, ALLOW),
            ("empty section", {"plan": "# P\n\n## Acceptance criteria\n\nTBD.\n"},
             inside, DENY),
            ("fenced no-change line", {"plan": "## Acceptance criteria\n\n```\n"
                                       "No observable change: a rename.\n```\n"},
             inside, ALLOW),
        ]
        for name, tool_input, cwd, want in plan_cases:
            got = run("plan-on-disk.py", None, tool="ExitPlanMode",
                      tool_input=tool_input, cwd=cwd)
            if got != want:
                failures.append(("criteria", name, want, got))

        # A refused plan is still saved — it is the last of what was drafted —
        # and the two refusals say different things: "add a section" to a plan
        # that has one sends the model off to write a second.
        def reason(plan):
            out = subprocess.run(
                [sys.executable, os.path.join(HOOKS, "plan-on-disk.py")],
                input=json.dumps({"tool_name": "ExitPlanMode", "cwd": inside,
                                  "tool_input": {"plan": plan}}),
                text=True, capture_output=True, timeout=20).stdout
            return (json.loads(out).get("hookSpecificOutput") or {}).get(
                "permissionDecisionReason") or ""
        no_section = reason(bare)
        with open(os.path.join(feature, ".sclaude/local/feature", "plan.md")) as fh:
            plan_saved = "Just do it." in fh.read()
        empty_section = reason("## Acceptance criteria\n\nTBD.\n")
        for name, ok in (("refused plan is saved", plan_saved),
                         ("missing says add a section", "Add a section" in no_section),
                         ("empty says keep the section",
                          "Keep that one section" in empty_section)):
            if not ok:
                failures.append(("criteria", name, "true", "false"))
    finally:
        shutil.rmtree(feature, ignore_errors=True)

    # With no refspec git pushes the branch checked out: `git push` on main is
    # the push to main, and it went through. A lone word is the remote, so
    # `git push "$REMOTE"` on a feature branch is not refused any more.
    branches = tempfile.mkdtemp(prefix="hooks-branches-")
    on_main, on_feat = os.path.join(branches, "m"), os.path.join(branches, "f")
    try:
        subprocess.run(["git", "init", "-q", "-b", "main", on_main], check=True)
        subprocess.run(["git", "init", "-q", "-b", "feat/x", on_feat], check=True)
        branch_cases = [
            ("git push", on_main, DENY), ("git push origin", on_main, DENY),
            ("git -C %s push" % on_main, on_feat, DENY),
            ("git push", on_feat, ALLOW), ("git push origin", on_feat, ALLOW),
            ('git push "$REMOTE"', on_feat, ALLOW), ("git push main", on_feat, DENY)]
        for command, where, want in branch_cases:
            # The session's own tree, as a step sets it: a repository under the
            # temp root outside the project would read as a scratch push.
            got = run("forbidden-commands.py", command, step="code", cwd=where,
                      env={"CLAUDE_PROJECT_DIR": where})
            if got != want:
                failures.append(("code", "%s (in %s)" % (command, os.path.basename(where)), want, got))
    finally:
        shutil.rmtree(branches, ignore_errors=True)

    # The markers by which collect-denials.py recognises our own hooks' refusals
    # and does not write them into the log a second time. The comparison goes
    # through the transcript's text, so a marker is a copy of the tail the hook
    # prints: let them diverge and the deduplication silently stops working. One
    # of the two stood exactly like that, matching nothing.
    for marker in const("collect-denials.py", "OWN_MARKERS"):
        if not any(marker in tail for tail in (
                const("_failsafe.py", "TAIL"),
                const("forbidden-commands.py", "CORE_OPEN_TAIL"),
                const("forbidden-commands.py", "UNPARSED_TAIL"),
                const("forbidden-commands.py", "REDIRECT_TAIL"),
                const("no-code-in-planning.py", "REASON"),
                const("plan-on-disk.py", "TAIL"),
                const("write-guard.py", "REASON"),
                const("write-guard.py", "READONLY_REASON"))):
            failures.append(("markers", marker, "a hook's tail", "matched nothing"))

    # A line the hook cannot read is refused with an ending that sends the
    # session on, not to the person.
    said = subprocess.run([sys.executable, os.path.join(HOOKS, "forbidden-commands.py"),
                           "--step", "review", "--root", PRODUCT],
                          input=json.dumps({"tool_name": "Bash",
                                            "tool_input": {"command": "echo \"$(cat 'f\""}}),
                          capture_output=True, text=True, timeout=20,
                          env=dict(os.environ, CLAUDE_PROJECT_DIR=PRODUCT)).stdout
    if const("forbidden-commands.py", "UNPARSED_TAIL") not in said:
        failures.append(("review", "unparsable line", "UNPARSED_TAIL", said.strip()[:120]))

    # A refusal that names its own way round sends the session on to it, not
    # to the person: ended with "stop, the next move is theirs" it would have
    # a session wait on a person for a command it had just been handed.
    own_stack = "/tmp/feature-x/.sclaude/local/feature/supabase"
    # A database URL in a variable: the address written out is the way round.
    for command in ("supabase db reset", "supabase db reset --workdir /elsewhere",
                    'npx --yes supabase migration up --db-url "$POSTGRES_URL_NON_POOLING"'):
        said = subprocess.run([sys.executable, os.path.join(HOOKS, "forbidden-commands.py"),
                               "--step", "review", "--root", PRODUCT],
                              input=json.dumps({"tool_name": "Bash",
                                                "tool_input": {"command": command}}),
                              capture_output=True, text=True, timeout=20,
                              env=dict(os.environ, CLAUDE_PROJECT_DIR=PRODUCT,
                                       SUPABASE_WORKDIR=own_stack)).stdout
        try:
            reason = json.loads(said)["hookSpecificOutput"]["permissionDecisionReason"]
        except (ValueError, KeyError):
            reason = said
        if not reason.endswith(const("forbidden-commands.py", "REDIRECT_TAIL")) \
                or "next move is theirs" in reason:
            failures.append(("review", command, "REDIRECT_TAIL", reason.strip()[-120:]))

    # A call of several commands is refused whole, and the refusal says so:
    # a session told only "do that instead" took the edit sent beside the
    # banned command as made. One command alone is not told it, nor a line
    # refused whole; one that stops for the person is told nothing ran, but
    # not to run the rest again.
    note = const("forbidden-commands.py", "COMPOUND_NOTE")
    again = const("forbidden-commands.py", "COMPOUND_AGAIN")
    redirect = const("forbidden-commands.py", "REDIRECT_TAIL")
    compound_cases = (
        ("supabase db reset", False, redirect),
        ("{ supabase db reset; } 2>&1", False, redirect),
        ("python3 - <<'EOF'\nprint(1)\nEOF\n"
         "npx --yes supabase db reset >/dev/null 2>&1 & echo skip", True, redirect),
        ('bash -c "python3 edit.py && supabase db reset"', True, redirect),
        ("echo hi && gh pr merge 1", "stop", const("_failsafe.py", "TAIL")),
        ('cd x && echo "$(ls"', False, const("forbidden-commands.py", "UNPARSED_TAIL")))
    for command, want, ending in compound_cases:
        said = subprocess.run([sys.executable, os.path.join(HOOKS, "forbidden-commands.py"),
                               "--step", "review", "--root", PRODUCT],
                              input=json.dumps({"tool_name": "Bash",
                                                "tool_input": {"command": command}}),
                              capture_output=True, text=True, timeout=20,
                              env=dict(os.environ, CLAUDE_PROJECT_DIR=PRODUCT,
                                       SUPABASE_WORKDIR=own_stack)).stdout
        try:
            reason = json.loads(said)["hookSpecificOutput"]["permissionDecisionReason"]
        except (ValueError, KeyError):
            reason = said
        got = "stop" if note in reason and again not in reason else note in reason
        if got != want or not reason.endswith(ending):
            failures.append(("review", command.replace("\n", " "), "compound note %s" % want,
                             reason.strip()[-160:]))

    # A hook that breaks refuses rather than letting the call through: every
    # module it loads, broken in turn, and an empty core.json, which used to
    # read as a layer with no rules.
    for hook, modules in (("forbidden-commands.py", ("hooks/_failsafe.py", "hooks/_shell.py",
                                                     "hooks/_friction.py", "lib/improve/policy.py",
                                                     "lib/core/envs.py", "policy/core.json")),
                          ("no-code-in-planning.py", ("hooks/_failsafe.py", "hooks/_shell.py",
                                                      "hooks/_friction.py")),
                          ("write-guard.py", ("hooks/_failsafe.py", "hooks/_shell.py"))):
        for module in modules:
            broken = tempfile.mkdtemp(prefix="hooks-broken-")
            try:
                shutil.copytree(os.path.join(HOOKS, ".."), os.path.join(broken, "sclaude"))
                with open(os.path.join(broken, "sclaude", module), "w") as fh:
                    fh.write("{}\n" if module.endswith(".json") else "raise RuntimeError('broken')\n")
                os.makedirs(os.path.join(broken, "tree", ".sclaude", "local", "feature"))
                out = subprocess.run([sys.executable, os.path.join(broken, "sclaude", "hooks", hook),
                                      "--step", "code"],
                                     input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                       "tool_input": {"command": "ls"}}),
                                     capture_output=True, text=True, timeout=20,
                                     env=dict(os.environ, CLAUDE_PROJECT_DIR=os.path.join(broken, "tree"))).stdout
                # The breakage reaches the friction log, where a review sees it.
                log = os.path.join(broken, "tree", ".sclaude", "local", "feature", "friction.log")
                logged = os.path.exists(log) and "failsafe" in open(log).read()
                if module not in ("hooks/_failsafe.py", "hooks/_friction.py") and not logged:
                    failures.append(("broken", "%s with %s broken: friction log" % (hook, module),
                                     "logged", "not logged"))
                try:
                    decision = json.loads(out)["hookSpecificOutput"]
                except (ValueError, KeyError, TypeError):
                    decision = {}
                got = decision.get("permissionDecision")
                said = decision.get("permissionDecisionReason", "")
                if got != "deny" or not any(m in said for m in const("collect-denials.py", "OWN_MARKERS")):
                    failures.append(("broken", "%s with %s broken" % (hook, module), DENY, got or ALLOW))
                broken_cases.append(module)
            finally:
                shutil.rmtree(broken, ignore_errors=True)

    # A refusal goes to the log of the tree CLAUDE_PROJECT_DIR is in, found
    # from inside it too, but never out of a repository nested in that tree:
    # the workshop is one, and hooks run there by hand wrote their probes into
    # the feature's log as its friction.
    nested = tempfile.mkdtemp(prefix="hooks-friction-")
    try:
        tree = os.path.join(nested, "tree")
        subprocess.run(["git", "init", "-q", tree], check=True)
        os.makedirs(os.path.join(tree, ".sclaude", "local", "feature"))
        os.makedirs(os.path.join(tree, "sub"))
        workshop = os.path.join(tree, ".sclaude", "local", "workshop")
        subprocess.run(["git", "init", "-q", workshop], check=True)
        log = os.path.join(tree, ".sclaude", "local", "feature", "friction.log")
        nested_cases = ((workshop, False), (os.path.join(tree, "sub"), True))
        for where, want in nested_cases:
            if os.path.exists(log):
                os.remove(log)
            run("forbidden-commands.py", "gh pr merge 1", step="review", cwd=where,
                env={"CLAUDE_PROJECT_DIR": where})
            got = os.path.exists(log) and "gh pr merge 1" in open(log).read()
            if got != want:
                failures.append(("friction", "refusal from %s" % os.path.relpath(where, tree),
                                 "logged" if want else "not logged",
                                 "logged" if got else "not logged"))
        # A payload without the event name Claude Code sends is a probe run
        # by hand: refused all the same, and kept out of the log.
        sub = os.path.join(tree, "sub")
        for hook, step, probe in (("forbidden-commands.py", "review", "gh pr merge 1"),
                                  ("no-code-in-planning.py", None, "rm -rf x")):
            for live in (True, False):
                if os.path.exists(log):
                    os.remove(log)
                got = run(hook, probe, step=step, cwd=sub, env={"CLAUDE_PROJECT_DIR": sub}, live=live)
                logged = os.path.exists(log) and probe in open(log).read()
                if got != DENY or logged != live:
                    failures.append(("friction", "%s %s" % (hook, "live" if live else "probe by hand"),
                                     "denied, %s" % ("logged" if live else "not logged"),
                                     "%s, %s" % (got, "logged" if logged else "not logged")))
    finally:
        shutil.rmtree(nested, ignore_errors=True)

    # collect-denials.py drops what the policy bans on purpose, by the command
    # the call ran: a refusal of a Vercel read the hook allows is friction and
    # stays, and a step's own ban (gh pr create on step 2) is deliberate.
    denial_cases = run_denials()
    for (subject, got), (_, want) in zip(denial_cases, DENIAL_SUBJECTS + [("", True)]):
        if got != want:
            failures.append(("denials", subject, "logged" if want else "dropped",
                             "logged" if got else "dropped"))
    total = len(PLANNING) + len(FORBIDDEN) + len(BY_STEP) + 2 + len(workdir_cases) + \
        len(shared_cases) + 1 + 1 + 3 + len(plan_cases) + 3 + \
        len(const("collect-denials.py", "OWN_MARKERS")) + 1 + len(compound_cases) + len(branch_cases) + \
        len(denial_cases) + len(broken_cases) + len(nested_cases) + len(audit_cases)
    for step, command, want, got in failures:
        print("FAIL [%s] %s — expected %s, got %s" % (step, command, want, got))
    print("%d/%d passed" % (total - len(failures), total))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
