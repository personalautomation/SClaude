# The benches' tally: each check that fails is kept, and the bench ends by
# naming them all and exiting non-zero, or saying "ok".
#
#   sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
#   from tally import check, failures, finish
#   check("what is checked", got, want)
#   check_true("what is checked", ok[, detail])
#   fail("what went wrong")         a failure said in words alone
#   finish()
import sys

failures = []
checked = 0


def check(name, got, want):
    global checked
    checked += 1
    if got != want:
        failures.append((name, want, got))


def check_true(name, got, detail=""):
    """detail, when given, is said in place of want/got: what was seen."""
    global checked
    checked += 1
    if not got:
        failures.append(("%s: %s" % (name, detail),) if detail else (name, "true", got))


def fail(text):
    failures.append((text,))


def finish():
    if failures:
        for f in failures:
            print("FAIL %s" % f[0] + ("\n  want: %r\n  got:  %r" % f[1:] if len(f) == 3 else ""))
        # Not "in N checks": fail() and a bench appending to failures itself
        # are not counted, so the failures can outnumber the checks.
        print("\n%d failure(s)" % len(failures))
        sys.exit(1)
    print("ok" + (": %d check(s)" % checked if checked else ""))
