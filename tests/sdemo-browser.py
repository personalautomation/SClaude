#!/usr/bin/env python3
"""The browser's side of a demo, where a machine differs from the one it was
written on:

  - skills/sdemo/browser.mjs: findPlaywright takes the global install first,
    then the product's own up from the working directory, and null when
    there is neither; setNotTyped picks the inputs play.mjs sets rather than
    types into (a date, a time, a colour, a slider);
  - bin/chrome-debug: a Chrome that exits with "No usable sandbox" is named
    for what it is, with the machine's two fixes, and not waited on for the
    whole start-up.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROWSER = os.path.join(ROOT, "skills", "sdemo", "browser.mjs")
CHROME_DEBUG = os.path.join(ROOT, "bin", "chrome-debug")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402


def fake_package(where, mark):
    pkg = os.path.join(where, "node_modules", "playwright")
    os.makedirs(pkg)
    with open(os.path.join(pkg, "package.json"), "w") as fh:
        json.dump({"name": "playwright", "main": "index.js"}, fh)
    with open(os.path.join(pkg, "index.js"), "w") as fh:
        fh.write("module.exports = { mark: %s };\n" % json.dumps(mark))


tmp = tempfile.mkdtemp()
try:
    if shutil.which("node"):
        product = os.path.join(tmp, "product")
        deep = os.path.join(product, "a", "b")
        os.makedirs(deep)
        fake_package(product, "product")
        empty_global = os.path.join(tmp, "global-empty")
        os.makedirs(empty_global)
        with_global = os.path.join(tmp, "global")
        os.makedirs(with_global)
        fake_package(with_global, "global")
        bare = os.path.join(tmp, "bare")
        os.makedirs(bare)
        js = r"""
import { findPlaywright, setNotTyped } from "%s";
const [product, deep, emptyGlobal, withGlobal, bare] = process.argv.slice(1);
const mark = (p) => (p ? p.mark : null);
console.log(JSON.stringify({
  fallback: mark(findPlaywright([deep], () => emptyGlobal)),
  npmFails: mark(findPlaywright([deep], () => { throw new Error("no npm"); })),
  globalFirst: mark(findPlaywright([deep], () => withGlobal)),
  second: mark(findPlaywright([bare, product], () => emptyGlobal)),
  none: mark(findPlaywright([bare], () => emptyGlobal)),
  date: setNotTyped("INPUT", "date"),
  dateCase: setNotTyped("input", "Date"),
  range: setNotTyped("INPUT", "range"),
  text: setNotTyped("INPUT", "text"),
  noType: setNotTyped("INPUT", null),
  textarea: setNotTyped("TEXTAREA", "date"),
}));
""" % BROWSER
        done = subprocess.run(["node", "--input-type=module", "-e", js,
                               product, deep, empty_global, with_global, bare],
                              capture_output=True, text=True, timeout=30)
        try:
            got = json.loads(done.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            got = {}
            check("browser.mjs runs", done.stderr, "")
        check("findPlaywright: the product's own when there is no global one", got.get("fallback"), "product")
        check("findPlaywright: the product's own when npm itself fails", got.get("npmFails"), "product")
        check("findPlaywright: the global one first", got.get("globalFirst"), "global")
        check("findPlaywright: each folder in turn", got.get("second"), "product")
        check("findPlaywright: null when there is none", got.get("none"), None)
        check("setNotTyped: a date input is set", got.get("date"), True)
        check("setNotTyped: the type in any case", got.get("dateCase"), True)
        check("setNotTyped: a slider is set", got.get("range"), True)
        check("setNotTyped: a text input is typed", got.get("text"), False)
        check("setNotTyped: an input with no type is typed", got.get("noType"), False)
        check("setNotTyped: only an input", got.get("textarea"), False)

        play = open(os.path.join(ROOT, "skills", "sdemo", "play.mjs")).read()
        check_true("play.mjs asks browser.mjs for Playwright", "findPlaywright(" in play)
        check_true("play.mjs fill asks setNotTyped", "setNotTyped(" in play)
    else:
        print("skip: no node")

    # chrome-debug: a stand-in Chrome that refuses as a restricted kernel does.
    home = os.path.join(tmp, "home")
    os.makedirs(home)
    # Where Playwright keeps its Chrome, so that the profile shown names every build.
    stub_dir = os.path.join(home, ".cache", "ms-playwright", "chromium-1234", "chrome-linux64")
    os.makedirs(stub_dir)
    stub = os.path.join(stub_dir, "chrome")
    with open(stub, "w") as fh:
        fh.write("#!/bin/sh\n"
                 "echo '[1:1:FATAL:zygote_host_impl_linux.cc(127)] No usable sandbox! "
                 "If you are running on Ubuntu 23.10+ or another Linux distro that has "
                 "disabled unprivileged user namespaces with AppArmor, see ...' >&2\n"
                 "exit 1\n")
    os.chmod(stub, 0o755)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, HOME=home, CHROME_DEBUG_BIN=stub, CHROME_DEBUG_PORT=str(port),
               CHROME_DEBUG_PROFILE=os.path.join(home, "profile"), DISPLAY="")
    started = time.monotonic()
    done = subprocess.run([CHROME_DEBUG, "http://127.0.0.1:1/"], env=env, capture_output=True,
                          text=True, timeout=60, stdin=subprocess.DEVNULL)
    took = time.monotonic() - started
    check("chrome-debug: a refused sandbox fails", done.returncode, 1)
    check_true("chrome-debug: says the sandbox is the cause", "no usable sandbox" in done.stderr, done.stderr)
    check_true("chrome-debug: names the sysctl",
               "kernel.apparmor_restrict_unprivileged_userns=0" in done.stderr, done.stderr)
    check_true("chrome-debug: shows a profile that allows user namespaces",
               "userns," in done.stderr and "apparmor_parser -r" in done.stderr, done.stderr)
    check_true("chrome-debug: the profile outlives the next Playwright build",
               '"%s"' % stub.replace("chromium-1234", "chromium-*") in done.stderr, done.stderr)
    check_true("chrome-debug: does not offer --no-sandbox", "--no-sandbox" not in done.stderr, done.stderr)
    check_true("chrome-debug: does not wait out the start-up", took < 10, "%.1fs" % took)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

finish()
