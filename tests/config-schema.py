#!/usr/bin/env python3
"""The schema of a product's config, https://sclaude.dev/schema/config.json.

- docs/schema/config.json is what sclaude/lib/core/config_schema.py writes
  (tests/site.py checks it too, but `tests/run --changed` picks this test,
  not that one, for a change to config_schema.py);
- every top-level key of sclaude/config.example.json, every key a
  `project_get` in the shell reads at the top level, and every choice of
  CHOICES (config_menu.py) is a property, a choice with its values and its
  default; the top level takes no other key;
- with the jsonschema package at hand: the schema is a valid draft-07 one, the
  example passes it, and a misspelt key or an unknown choice does not;
- `sclaude new`'s proposal (project_init.py) opens with "$schema" naming it,
  and an empty proposal stays empty.

Run it with: python3 tests/config-schema.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "sclaude", "lib", "core")
sys.path.insert(0, CORE)
import config_menu  # noqa: E402
import config_schema  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import benchlib  # noqa: E402

failures = []


def fail(msg):
    failures.append(msg)


schema = config_schema.schema()
props = schema["properties"]

with open(os.path.join(ROOT, "docs", "schema", "config.json"), encoding="utf-8") as f:
    if f.read() != config_schema.text():
        fail("docs/schema/config.json is stale — run python3 site/build.py "
             "(python3 sclaude/lib/core/config_schema.py > docs/schema/config.json where the site is not checked out)")

if schema.get("$id") != "https://sclaude.dev/schema/config.json" or schema.get("additionalProperties") is not False:
    fail("the schema's $id or its closed top level changed")

with open(os.path.join(ROOT, "sclaude", "config.example.json"), encoding="utf-8") as f:
    example = json.load(f)
if example.get("$schema") != config_schema.ADDRESS:
    fail("sclaude/config.example.json does not name the schema in $schema")
for key in example:
    if key not in props:
        fail(f"the example's key {key!r} is not in the schema")

for key, values in config_menu.CHOICES.items():
    node = props.get(key, {})
    if node.get("enum") != [v for v, _ in values]:
        fail(f"choice {key}: the schema's values {node.get('enum')} are not CHOICES'")
    if node.get("default") != config_menu.default(key):
        fail(f"choice {key}: the schema's default is not config_menu.default's")

seen = {key.split(".")[0] for key in benchlib.config_reads()}
if len(seen) < 10:
    fail(f"only {len(seen)} key(s) read by the shell were found: {sorted(seen)}")
for key in sorted(seen):
    if key not in props:
        fail(f"the shell reads {key!r}, which the schema does not take")

try:
    import jsonschema
except ImportError:
    jsonschema = None
if jsonschema:
    v = jsonschema.Draft7Validator
    try:
        v.check_schema(schema)
    except jsonschema.SchemaError as e:
        fail(f"not a valid draft-07 schema: {e.message}")
    else:
        errors = [e.message for e in v(schema).iter_errors(example)]
        if errors:
            fail(f"the example does not pass the schema: {errors}")
        for bad in ({"reveiw": "local"}, {"qa": "maybe"}, {"board": {"columns": {"dnoe": "Done"}}},
                    {"reviewBlocks": {"size": "big"}}):
            if not list(v(schema).iter_errors(bad)):
                fail(f"the schema lets {bad} pass")
        for good in ({"commands": {"my-check": "make check"}},
                     {"environments": {"staging": {"env": ".env.staging"}}},
                     {"database": {"local": {"env": {"MY_URL": "API_URL"}}}}):
            errors = [e.message for e in v(schema).iter_errors(good)]
            if errors:
                fail(f"the schema refuses the product's own names in {good}: {errors}")
else:
    print("note: no jsonschema package; the schema's validity was not checked")

with tempfile.TemporaryDirectory() as tmp:
    def propose(root):
        out = subprocess.run([sys.executable, os.path.join(CORE, "project_init.py"), root],
                             capture_output=True, text=True, timeout=30,
                             env=dict(os.environ, SCLAUDE_INIT_OFFLINE="1"))
        return json.loads(out.stdout or "null")

    product = os.path.join(tmp, "product")
    os.makedirs(product)
    with open(os.path.join(product, "package.json"), "w") as f:
        json.dump({"scripts": {"lint": "eslint .", "build": "next build"}}, f)
    got = propose(product)
    if not isinstance(got, dict) or next(iter(got), None) != "$schema" or got["$schema"] != config_schema.ADDRESS:
        fail(f"project_init.py's proposal does not open with the schema's address: {got}")
    empty = os.path.join(tmp, "empty")
    os.makedirs(empty)
    if propose(empty) != {}:
        fail("project_init.py: a repository with nothing to read no longer proposes {}")

for f in failures:
    print("FAIL:", f)
print("config-schema: %s" % ("ok" if not failures else f"{len(failures)} failure(s)"))
sys.exit(1 if failures else 0)
