#!/usr/bin/env python3
#
# What a product's ship workflow (sclaude/templates/sclaude-ship.yml) and the
# reader that dispatches it (sclaude/lib/github/ship_actions.py) must agree
# on: the inputs, the run-name sclaude finds its run by, the environments,
# their secrets and variables, the artifact, the step whose log is printed,
# the vault program's `--actions` command line and the result line's prefix;
# and the section of docs/setup.md that spells them out for products.
#
# The code that holds production keys is fetched only by what cannot move:
# every `uses:` by a full commit sha, sclaude by an SCLAUDE_REF the check step
# refuses unless it is one (run here), the Vercel CLI by `npm ci
# --ignore-scripts` from the lockfile in vault/tools/vercel/.
#
# A string reworded on one side alone leaves sclaude dispatching a run it
# never finds, or reading no result — and nothing fails on GitHub. So every
# coupled string must be in the template verbatim; the template is parsed as
# YAML where PyYAML is installed (and read as text where not, which is said);
# and the route step's own script is run on each operation to check the
# environment it picks.
#
# Run it with: python3 tests/ship-contract.py
import importlib.util
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TEMPLATE = os.path.join(ROOT, "sclaude", "templates", "sclaude-ship.yml")
READER = os.path.join(ROOT, "sclaude", "lib", "github", "ship_actions.py")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402

spec = importlib.util.spec_from_file_location("ship_actions", READER)
ship = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ship)
template = open(TEMPLATE, encoding="utf-8").read()

# Every coupled string, in the template verbatim.
coupled = {"artifact": ship.ARTIFACT, "step": "name: " + ship.STEP,
           "result-prefix": ship.RESULT_PREFIX.strip(),
           "run-name": "run-name: " + ship.RUN_NAME.format(operation="${{ inputs.operation }}",
                                                           request="${{ inputs.request }}")}
coupled.update(("input-" + k, "inputs.%s" % k) for k in ship.INPUTS)
coupled.update(("environment-" + e, "environment: " + e) for e in ship.ENVIRONMENTS)
coupled.update(("secret-" + s, "%s: ${{ secrets.%s }}" % (s, s)) for s in ship.SECRETS)
coupled.update(("variable-" + v, "%s: ${{ vars.%s }}" % (v, v)) for v in ship.VARIABLES)
coupled.update(("flag" + f, f + " ") for f in ship.ACTIONS_FLAGS)
for name, text in coupled.items():
    check_true("template-carries-%s" % name, text in template, repr(text))

# The vault program's command line, in the order the plan writes it.
line = re.search(r"^\s*python3 sclaude/vault/vault\.py (.*)$", template, re.M)
check_true("template-runs-vault", bool(line))
if line:
    flags = [w for w in line.group(1).split() if w.startswith("--")]
    check("vault-flags", flags, list(ship.ACTIONS_FLAGS) + ["--"])
    check_true("vault-arguments-from-array", line.group(1).endswith('-- "${args[@]}"'), line.group(1))

# No input is pasted into a shell script: `${{ inputs.… }}` and
# `${{ github.event.… }}` only in `env:`, `with:`, `if:` and names.
try:
    import yaml
except ImportError:
    yaml = None
print("parsing the template as %s" % ("YAML (PyYAML)" if yaml else "text (no PyYAML)"))
if yaml:
    doc = yaml.safe_load(template)
    on = doc.get("on", doc.get(True, {}))
    check("inputs", sorted(on.get("workflow_dispatch", {}).get("inputs", {})), sorted(ship.INPUTS))
    check("no-default-permissions", doc.get("permissions"), {})
    check_true("pinned-SUPABASE_CLI_VERSION",
               bool(re.match(r"^\d+\.\d+\.\d+$", str(doc.get("env", {}).get("SUPABASE_CLI_VERSION", "")))))
    check_true("SCLAUDE_REF-is-a-placeholder-to-fill", "SCLAUDE_REF" in doc.get("env", {}))
    jobs = doc.get("jobs", {})
    for env in ship.ENVIRONMENTS:
        job = jobs.get(env, {})
        check("job-%s-environment" % env, job.get("environment"), env)
        check("job-%s-permissions" % env, job.get("permissions"), {"contents": "read"})
        check_true("job-%s-concurrency" % env, "sclaude-ship-%s" % env in str(job.get("concurrency", {}).get("group")))
        steps = job.get("steps", [])
        runs = [s.get("run", "") for s in steps]
        check_true("job-%s-no-input-in-run" % env, not any("${{" in r for r in runs))
        step = [s for s in steps if s.get("name") == ship.STEP]
        check_true("job-%s-has-step" % env, len(step) == 1)
        if step:
            envs = step[0].get("env", {})
            for name in ship.SECRETS + ship.VARIABLES:
                check_true("job-%s-step-gets-%s" % (env, name), name in envs)
        uploads = [s for s in steps if str(s.get("uses", "")).startswith("actions/upload-artifact")]
        check_true("job-%s-uploads-result" % env, uploads and uploads[0].get("with", {}).get("name") == ship.ARTIFACT
                   and uploads[0].get("if") == "always()")
        repos = [s.get("with", {}) for s in steps if str(s.get("uses", "")).startswith("actions/checkout")]
        check_true("job-%s-sclaude-pinned" % env, any(r.get("repository") == "personalautomation/SClaude"
                                                     and r.get("ref") == "${{ env.SCLAUDE_REF }}" for r in repos))
        check_true("job-%s-checkouts-keep-no-token" % env, repos and all(r.get("persist-credentials") is False for r in repos))
    route = jobs.get("route", {})
    check("route-has-no-environment", route.get("environment"), None)
    route_script = route.get("steps", [{}])[0].get("run", "")
else:
    for word in ("workflow_dispatch:", "permissions: {}", "SCLAUDE_REF:",
                 "SUPABASE_CLI_VERSION:", "persist-credentials: false", "concurrency:"):
        check_true("template-has-%s" % word, word in template)
    check_true("no-input-in-run", not re.search(r"^\s+run: [^|\n]*\$\{\{", template, re.M))
    m = re.search(r"python3 -I - <<'PY'\n(.*?)\n\s*PY\n", template, re.S)
    route_script = "python3 -I - <<'PY'\n" + "\n".join(x[10:] for x in m.group(1).splitlines()) + "\nPY\n" if m else ""
check_true("route-script-found", bool(route_script))

# The code that holds production keys is fetched only by what cannot move:
# every action by a full commit sha (the tag in a comment), sclaude itself by
# the sha SCLAUDE_REF must be, and the Vercel CLI from the lockfile in
# sclaude's repository at that sha, with no install script run.
uses = re.findall(r"^\s*(?:- )?uses:\s*(\S+)(.*)$", template, re.M)
check_true("actions-found", len(uses) >= 4, uses)
for ref, rest in uses:
    check_true("uses-pinned-%s" % ref, bool(re.match(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$", ref)), ref)
    check_true("uses-names-tag-%s" % ref, bool(re.match(r"^\s+# v\d", rest)), rest)
check_true("SCLAUDE_REF-checked-as-sha", '[[ "$SCLAUDE_REF" =~ ^[0-9a-f]{40}$ ]] || refuse' in template)
install = re.search(r"- name: Install the hosting tools\n\s+working-directory: (\S+)\n\s+run: \|\n\s+(npm [^\n]*)", template)
check_true("vercel-from-lockfile", bool(install), "Install the hosting tools step")
if install:
    check("vercel-lockfile-dir", install.group(1), "sclaude/vault/tools/vercel")
    check_true("vercel-npm-ci-no-scripts", install.group(2).startswith("npm ci --ignore-scripts"), install.group(2))
LOCK_DIR = os.path.join(ROOT, "vault", "tools", "vercel")
for name in ("package.json", "package-lock.json"):
    check_true("lockfile-dir-has-%s" % name, os.path.isfile(os.path.join(LOCK_DIR, name)))
if os.path.isfile(os.path.join(LOCK_DIR, "package-lock.json")):
    import json
    lock = json.load(open(os.path.join(LOCK_DIR, "package-lock.json")))
    pkgs = lock.get("packages", {})
    check_true("lockfile-pins-vercel", bool(pkgs.get("node_modules/vercel", {}).get("version")))
    check_true("lockfile-every-package-hashed",
               all(v.get("integrity") for k, v in pkgs.items() if k and not v.get("link")))
check_true("no-npm-install-global", "npm install" not in template)

# The check step itself, run here: an SCLAUDE_REF that is not a sha is
# refused in words, exit 3, before anything else; a sha goes on.
m = re.search(r"name: Check the request\n.*?\n(\s+)run: \|\n(.*?)\n\s+- name:", template, re.S)
check_true("check-script-found", bool(m))
if m:
    indent = len(m.group(1)) + 2
    check_script = "\n".join(x[indent:] for x in m.group(2).splitlines())
    for ref, want in (("put-a-release-commit-sha-here", 3), ("main", 3), ("v1.10", 3),
                      ("a" * 39, 3), ("A" * 40, 3), ("0123456789abcdef0123456789abcdef01234567", 0)):
        tmp = tempfile.mkdtemp()
        fake = os.path.join(tmp, "gh")
        with open(fake, "w") as fh:
            fh.write("#!/bin/sh\necho 0123456789abcdef0123456789abcdef01234567\n")
        os.chmod(fake, 0o755)
        env = dict(os.environ, OPERATION="deploy-preview", SHA="", ARGUMENT="[]", SCOPE="preview",
                   REF="refs/heads/main", DEFAULT_BRANCH="main", REPO="o/r", SCLAUDE_REF=ref,
                   RUNNER_TEMP=tmp, GITHUB_OUTPUT=os.path.join(tmp, "out"),
                   PATH=tmp + os.pathsep + os.environ["PATH"])
        p = subprocess.run(["bash", "-c", check_script], env=env, capture_output=True, text=True)
        check("check-SCLAUDE_REF-%s" % ref, p.returncode, want)
        if want:
            check_true("check-SCLAUDE_REF-%s-said" % ref, p.stdout.startswith(ship.RESULT_PREFIX)
                       and '"refused": "SCLAUDE_REF' in p.stdout, p.stdout + p.stderr)

# The route step, run here on each operation: the scope it picks or the
# result line and exit code it stops with.
def route(op, argument="[]", ref="refs/heads/main"):
    tmp = tempfile.mkdtemp()
    out = os.path.join(tmp, "out")
    open(out, "w").close()
    env = dict(os.environ, OPERATION=op, ARGUMENT=argument, REF=ref, DEFAULT_BRANCH="main",
               RUNNER_TEMP=tmp, GITHUB_OUTPUT=out)
    p = subprocess.run(["bash", "-c", route_script], env=env, capture_output=True, text=True)
    return p.returncode, open(out).read().strip(), p.stdout


if route_script:
    for op, arg, want in (("deploy-preview", "[]", "scope=preview"),
                          ("deploy-prod", "[]", "scope=production"),
                          ("promote", '["https://x.example"]', "scope=production"),
                          ("rollback", '["dpl_1"]', "scope=production"),
                          ("db-push", '["--scope", "production"]', "scope=production"),
                          ("db-push", '["--scope", "preview"]', "scope=preview"),
                          ("vercel-read", '["env", "ls"]', "scope=preview"),
                          ("vercel-read", '["--scope", "production", "--", "env", "ls"]', "scope=production"),
                          ("supabase-read", '["--", "--scope", "production"]', "scope=preview")):
        code, got, _ = route(op, arg)
        check("route-%s-%s" % (op, arg), (code, got), (0, want))
    for op, arg, ref, code_want in (("db-push", "[]", "refs/heads/main", 3),
                                    ("db-push", '["--scope", "dev"]', "refs/heads/main", 3),
                                    ("deploy-prod", "[]", "refs/heads/feature", 3),
                                    ("deploy-prod", '"not a list"', "refs/heads/main", 3),
                                    ("hand-over", "[]", "refs/heads/main", 4)):
        code, got, stdout = route(op, arg, ref)
        check("route-stops-%s-%s-%s" % (op, arg, ref), (code, got), (code_want, ""))
        check_true("route-says-result-%s-%s" % (op, ref), stdout.startswith(ship.RESULT_PREFIX)
                   and ('"exit": %d' % code_want) in stdout, stdout)

# The contract written out for products: docs/setup.md, "What sclaude reads
# from your ship workflow", names every coupled string, as
# tests/review-contract.py holds the review workflow's.
SETUP = os.path.join(ROOT, "docs", "setup.md")
HEADING = "## What sclaude reads from your ship workflow"
setup = open(SETUP, encoding="utf-8").read()
check_true("doc-section-exists", HEADING in setup)
section = setup[setup.find(HEADING):]
section = section[:section.find("\n## ", 1)] if "\n## " in section[1:] else section
doc = {"workflow": "workflows/" + ship.WORKFLOW, "artifact": ship.ARTIFACT, "step": ship.STEP,
       "result-prefix": ship.RESULT_PREFIX.strip(), "ref": "SCLAUDE_REF",
       "run-name": "run-name: " + ship.RUN_NAME.format(operation="<operation>", request="<request>")}
doc.update(("input-" + k, "`%s`" % k) for k in ship.INPUTS)
doc.update(("environment-" + e, "`%s`" % e) for e in ship.ENVIRONMENTS)
doc.update(("secret-" + n, "`%s`" % n) for n in ship.SECRETS + ship.VARIABLES)
for name, text in doc.items():
    check_true("doc-carries-%s" % name, text in section, repr(text))
check_true("doc-says-the-protocol", '"protocol": %d' % ship.PROTOCOL in section)

check_true("reader-names-template", os.path.isfile(os.path.join(ROOT, "sclaude", "templates", ship.WORKFLOW)))

# The vault fetches the same Supabase CLI the workflow pins: tools.lock's
# supabase-<os>-<arch> lines carry the workflow's SUPABASE_CLI_VERSION.
pinned = re.search(r'^\s*SUPABASE_CLI_VERSION:\s*"([^"]+)"', template, re.M)
with open(os.path.join(ROOT, "vault", "tools.lock"), encoding="utf-8") as fh:
    locked = {line.split()[1] for line in fh if line.startswith("supabase-")}
check("supabase-cli-version-in-tools.lock", locked, {pinned.group(1) if pinned else None})
finish()
