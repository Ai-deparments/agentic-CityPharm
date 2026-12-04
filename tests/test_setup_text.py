"""The texts people read (agentco/setup_text.py): one meaning per key."""

from __future__ import annotations

import ast
from pathlib import Path


def test_no_key_is_written_twice():
    # a second entry silently replaces the first: `agentco data connect` once printed the Data page's message
    source = Path(__file__).resolve().parent.parent / "agentco" / "setup_text.py"
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Dict):
            keys = [k.value for k in node.keys if isinstance(k, ast.Constant)]
            assert len(keys) == len(set(keys)), sorted({k for k in keys if keys.count(k) > 1})
