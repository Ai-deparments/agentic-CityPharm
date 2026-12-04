"""Capability contracts: the questions every connector of a capability answers, and the shape of the answers.

marketplace/capabilities/<capability>.yaml lists its tools: how each is asked (input_schema), what every answer looks
like (returns, a JSON-schema subset), a demo answer and sample arguments. A connector names the contract tools it
implements, so a department works with whichever system the company has (BILLZ, iiko, MoySklad…); tests/test_contracts.py
checks every connector's demo answers against the contract, and `agentco check` checks a real one with the company's
own key. How to add a system: docs/integrations.md.
"""

from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .catalog import DEFAULT_MARKETPLACE
from .schema import CapabilityDef

TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool,
         "null": type(None)}


def problems(schema: Dict[str, Any], value: Any, path: str = "answer") -> List[str]:
    """Where `value` does not fit `schema` (type, required, properties, items, enum). [] = it fits. An answer that is a
    refusal ({"error": …}, or {"needs_access": …} with what access is missing) is never checked against the shape:
    every tool may refuse."""
    if path == "answer" and isinstance(value, dict) and (value.get("error") or value.get("needs_access")):
        return []
    if not schema:
        return []
    kinds = schema.get("type")
    if kinds:
        allowed = kinds if isinstance(kinds, list) else [kinds]
        if not any(isinstance(value, TYPES[k]) and not (k in ("integer", "number") and isinstance(value, bool)) for k in allowed):
            return [f"{path}: expected {' or '.join(allowed)}, got {type(value).__name__}"]
    out: List[str] = []
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, dict):
        out += [f"{path}: '{key}' is missing" for key in schema.get("required", []) if key not in value]
        for key, sub in (schema.get("properties") or {}).items():
            if key in value:
                out += problems(sub, value[key], f"{path}.{key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value[:100]):
            out += problems(schema["items"], item, f"{path}[{i}]")
    return out


@lru_cache(maxsize=None)
def load(capability: str, root: str = str(DEFAULT_MARKETPLACE)) -> Optional[CapabilityDef]:
    path = Path(root) / "capabilities" / f"{capability}.yaml"
    if not path.exists():
        return None
    return CapabilityDef(**(yaml.safe_load(path.read_text(encoding="utf-8")) or {}))


def tool(capability: str, name: str, root: str = str(DEFAULT_MARKETPLACE)):
    contract = load(capability, root)
    return next((t for t in (contract.tools if contract else []) if t.name == name), None)


def check_answer(capability: str, name: str, answer: Any, root: str = str(DEFAULT_MARKETPLACE)) -> List[str]:
    t = tool(capability, name, root)
    return problems(t.returns, answer) if t else [f"{capability} has no contract tool '{name}'"]


def demo(capability: str, name: str, root: str = str(DEFAULT_MARKETPLACE)) -> Any:
    """The contract's demo answer, marked "demo": true: what a generated connector answers in mock mode."""
    t = tool(capability, name, root)
    if t is None or t.demo is None:
        return {"error": f"no demo answer for {capability}:{name}"}
    answer = copy.deepcopy(t.demo)
    if isinstance(answer, dict):
        answer["demo"] = True
    return answer
