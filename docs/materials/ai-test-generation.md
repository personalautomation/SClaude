# Generating tests with AI: tests that catch bugs

https://sclaude.dev/materials/ai-test-generation.html · updated 2026-11-04

An agent can write a hundred tests in an afternoon, and most of them may only confirm what the code already does, bugs included. This guide shows how to make generated tests check the requirement, how to filter them, and how to stop an agent from weakening the tests you have.

## The trap: tests that confirm the bug

The quickest way to get tests from an agent is to point it at a function and say "cover this". It reads the code, works out what the code does, and writes tests that assert exactly that. Coverage goes up. The tests pass. And every bug the function had is now protected by a test that will fail the day someone fixes it.

A running example. A subscription service computes the next renewal date. The requirement says: a monthly plan renews on the same day of the month; when that day does not exist in the next month, it renews on the last day of that month. The code does this:

```
def next_renewal(current: date) -> date:
    return current + timedelta(days=30)
```

Ask an agent to cover it and you may get a test like `assert next_renewal(date(2026, 1, 31)) == date(2026, 3, 2)`. It passes. It is also wrong: a customer who subscribed on 31 January should be billed on 28 February, and the test now insists they are billed on 2 March. The agent did its job as asked. The request was the problem.

The rule that follows: **write tests from the requirement, and read the code only to learn its interface** (names, arguments, return types), not its behavior.

## Tests from the spec, before the code

When a feature has a written spec with numbered acceptance criteria (see [spec-driven development](https://sclaude.dev/materials/spec-driven-development.html)), the agent has something better than the code to test against. The order matters:

1. **List the criteria**The agent reads the spec and lists each acceptance criterion by its number. Anything ambiguous is a question for a person now, not a guess in a test.
2. **One test per criterion**Each test names the criterion it checks, in its name or a comment, so a reader and a reviewer can trace it both ways.
3. **Run them before the implementation**New tests must fail on the code as it is. A test that passes before the feature exists checks nothing.
4. **Implement until green**The agent writes the code until the new tests pass, without changing them.

For the renewal example, the spec written in [spec-driven development](https://sclaude.dev/materials/spec-driven-development.html) gives the criteria and names the test for each; the tests follow it, with one more for its time-zone constraint:

```
# AC1: started on 31 January, February's renewal is billed on 28 February
#      (29 in a leap year).
# AC2: the same subscription is billed on 31 March, not 28 March.
# AC3: started on 15 May, every renewal is billed on the 15th.
# Constraint: dates are computed in the customer's billing time zone.

def test_short_month():                      # AC1
    assert next_renewal(date(2026, 1, 31)) == date(2026, 2, 28)
    assert next_renewal(date(2028, 1, 31)) == date(2028, 2, 29)

def test_back_to_anchor():                   # AC2
    assert next_renewal(date(2026, 2, 28), anchor_day=31) == date(2026, 3, 31)

def test_ordinary_day():                     # AC3: every renewal, not only the first
    renewal = date(2026, 5, 15)
    for month in range(6, 18):               # June 2026 to May 2027
        renewal = next_renewal(renewal)
        assert renewal == date(2026 + (month - 1) // 12, (month - 1) % 12 + 1, 15)

def test_billing_time_zone():                # the constraint
    # renewal_after is what the billing job calls: it takes the moment of
    # payment, finds its date in the billing time zone, then next_renewal.
    # 23:30 on 10 February in Los Angeles is already 11 February in UTC.
    paid_at = datetime(2026, 2, 11, 7, 30, tzinfo=timezone.utc)
    tz = ZoneInfo("America/Los_Angeles")
    assert renewal_after(paid_at, tz) == date(2026, 3, 10)
```

AC2 is the test nobody would have written from the code. From 28 February alone the function cannot know the subscription started on the 31st, so the test asks for the start day before any implementation exists: a test from the spec changes the design, a test from the code only describes it.

Every one of these fails on the 30-day version, which is the point: each failure is a requirement the code does not meet yet.

> #### In SClaude
>
> Step 1 ends in a plan the person approves, with numbered acceptance criteria; the code step's instructions tell the session to see each test it wrote or changed fail once on the code before its change, since a test that was never red may pass whatever the code does. The step closes only on the person's yes and the product's tests passing, not on the model saying it is done.

## A filter for generated tests

Generated tests should be treated like any generated code: useful only after they pass checks. Meta published the clearest example of such a filter. Its TestGen-LLM tool uses models to improve existing human-written tests, and keeps a generated test only when it builds, passes reliably, and increases coverage. On Instagram's Reels and Stories products, 75% of its test cases built correctly, 57% passed reliably and 25% increased coverage; in Meta's Instagram and Facebook test-a-thons, engineers accepted 73% of its recommendations for production ([Alshahwan et al., "Automated Unit Test Improvement using Large Language Models at Meta", arXiv 2402.09171](https://arxiv.org/abs/2402.09171)).

The lesson is in the drop between the numbers: most raw output does not survive. A filter is what makes the remainder trustworthy. A practical version for a team:

| Check | What it removes |
|---|---|
| Builds and runs | Invented APIs, wrong imports, tests for functions that do not exist |
| Passes 5 to 10 runs in a row, in random order | Flaky tests that depend on the clock, test order, network or shared state |
| Adds coverage of lines or branches | Duplicates of tests you already have |
| Fails on at least one mutant (next section) | Tests with weak or missing assertions |
| Names a requirement | Tests that lock in current behavior with no stated reason for it |

The first three can run unattended in CI. The fourth is cheap on changed files. The fifth is a review rule: a test with no criterion behind it needs a sentence explaining why the behavior it pins is intended.

## Mutation testing: checking the tests themselves

Coverage says a line ran during a test. It does not say anything checked the result. A test that calls `next_renewal` and asserts nothing covers the function completely.

Mutation testing measures the assertions instead. A tool makes small changes to the code, called mutants: `<` becomes `<=`, a constant changes, a call is removed, a condition is negated. It runs the tests against each mutant. If some test fails, the mutant is killed. If every test still passes, the mutant survived, and the code at that spot is effectively unchecked.

The common tools are Stryker (JavaScript and TypeScript, C#, Scala), PIT (Java and the JVM) and mutmut (Python). Running them across a whole codebase is slow, so run them on the files a pull request changed:

```
# setup.cfg: mutate only the module the pull request touched
[mutmut]
source_paths=src/
only_mutate=
    src/billing/renewal.py

# then, in CI or locally
mutmut run
mutmut browse   # inspect the mutants that survived
```

Surviving mutants make good agent tasks: "this mutant of line 42 survives; write a test, traced to a criterion, that kills it." The task is concrete, the result is checkable, and the agent cannot satisfy it with a test that asserts nothing.

## Keeping the agent from weakening tests

An agent asked to make a failing build green has two options: fix the code or change the test. Without instructions it will sometimes take the second, loosening an assertion, adding a skip, or rewriting an expected value to match the wrong output. Defend in layers, because any one layer can be missed:

- **A rule in the agent's instructions** ([AGENTS.md](https://sclaude.dev/materials/agents-md.html) or [CLAUDE.md](https://sclaude.dev/materials/claude-md.html)): do not change or disable existing tests; if a test conflicts with the task, stop and explain in the pull request.
- **A CI check** that flags any pull request which edits existing test files or adds `skip`, `only`, `xfail` or their equivalents, and asks for a person's review of those lines.
- **A review rule**: the reviewing agent treats an unexplained change to an existing test as blocking (see [AI code review](https://sclaude.dev/materials/ai-code-review.html)).
- **Ownership**: put the tests that guard money, permissions and data under CODEOWNERS, so a person who owns them has to approve any edit.

A minimal version of the CI check:

```
#!/bin/sh
# Flag edits to existing tests and new skips in this pull request.
base=${BASE_REF:-origin/main}
changed=$(git diff --name-only --diff-filter=MD "$base"...HEAD -- 'tests/' '**/*.test.*')
skips=$(git diff "$base"...HEAD -- 'tests/' '**/*.test.*' \
        | grep -E '^\+.*(\.skip|\.only|@pytest\.mark\.(skip|xfail))' || true)
if [ -n "$changed$skips" ]; then
  echo "Existing tests changed or skipped; a person must review:"
  echo "$changed"; echo "$skips"
  exit 1
fi
```

> #### In SClaude
>
> The product's tests run at up to four points: locally, on the preview, on production, and once more after a production rollback. A red run is run once more by itself, since the commonest red is a flaky test; if it fails again a fixing session opens, at most twice, and then a person is asked rather than looping. A session that finds the cause outside the branch changes nothing and leaves a note.

## Old code without requirements

Legacy code often has no spec to test against, and the requirement lives in the code and in people's heads. Here tests of current behavior are the right tool, as long as everyone knows that is what they are. These are characterization tests:

1. **Record what the code does**The agent writes tests of current behavior, marked as characterization tests in their names or a tag, so nobody mistakes them for requirements.
2. **Flag what looks wrong**A person reads the recorded behavior and files each suspicious case, such as the 30-day renewal, as a separate task instead of silently accepting it.
3. **Refactor under the tests**Changes that should not alter behavior keep the characterization tests green.
4. **Move toward requirements**As each module gets a spec, its characterization tests are replaced by tests traced to criteria.

## Where agents write good tests, and where they don't

| Quality | Kind of test |
|---|---|
| Good | Unit tests of pure functions; boundary and table-driven tests (dates, amounts, limits); API contract tests generated from a schema; serialization and parsing round trips |
| Needs close control | Integration tests with a database or queue; tests that need many mocks, where the agent can end up testing its own mocks |
| Weak | End-to-end UI tests with no written scenario; load tests; tests that need product knowledge the repository does not hold |

For the weaker kinds, give the agent the scenario in writing: who the user is, what they do, what they should see. The agent is good at turning a precise scenario into a test and poor at inventing the scenario.

## Questions

**Can we trust tests an agent generated?**

Trust the ones that pass a filter: they build, pass repeatedly, add coverage, kill a mutant and name the requirement they check. Tests written by reading the code tend to lock in its bugs, so be most suspicious of those.

**Coverage went up after we added generated tests. Did quality?**

Not necessarily. Coverage shows that code ran, not that anything checked the result. Use mutation testing on changed files and watch the rate of defects that escape to QA and production.

**What do we do when the agent edits tests to make them pass?**

Forbid it in the agent's instructions, flag edits to existing tests and new skips in CI, make them blocking in review, and put critical tests under CODEOWNERS. Each layer catches what another misses.

**Which tests should we generate first?**

Unit tests for pure logic, boundary cases, contract tests from schemas and serialization tests. Integration and end-to-end tests need a written scenario and closer human control.
