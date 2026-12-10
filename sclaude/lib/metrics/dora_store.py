# Where the DORA page and its cache live in the product's main checkout, and
# reading and writing them.
#
# Part of sclaude/lib/metrics/dora.py.

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
import state_file  # noqa: E402


DIR = os.path.join(".sclaude", "local", "dora")
PAGE = "index.html"


def out_dir(repo):
    return os.path.join(repo, DIR)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def save(path, data):
    """Written whole, under a temporary name of its own: two builds at once
    sharing one <path>.tmp would rename each other's half into place."""
    state_file.write(path, data, indent=1)
