"""A small, safe formula language for the payroll sheet's own columns (owner 20.11: "как в Google Sheets").

    =oklad*0.1        =bonus+kpi        =ROUND(oklad_davomat/ish_kuni, 0)        =IF(kelmagan>2, 0, 500000)

Numbers, column keys (case-insensitive), + - * / and parentheses, comparisons (< > <= >= = <> !=) for IF, and the
functions SUM, MIN, MAX, IF, ROUND, ABS. A leading "=" is optional. Parsed by a recursive-descent parser into a tuple
tree and evaluated with Decimal — never eval(), never Python names: anything else is a FormulaError at save time.
A division by zero (or an empty input such as a missing 1C amount) makes that row's value empty (None), not an error.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

MAX_LENGTH = 300
MAX_DEPTH = 32
FUNCTIONS = frozenset({"SUM", "MIN", "MAX", "IF", "ROUND", "ABS"})
_TOKEN = re.compile(r"\s*(?:(\d+(?:[.,]\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(<=|>=|<>|!=|[-+*/(),<>=;]))")


class FormulaError(ValueError):
    pass


class _Empty(Exception):
    """A value is missing or a division by zero: the row's result is empty."""


Node = Tuple[Any, ...]


def _tokens(text: str) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    pos, n = 0, len(text)
    while pos < n:
        if text[pos:].strip() == "":
            break
        m = _TOKEN.match(text, pos)
        if not m:
            raise FormulaError(f"tushunarsiz belgi: {text[pos:pos + 10]!r}")
        if m.group(1) is not None:
            out.append(("num", m.group(1).replace(",", ".")))
        elif m.group(2) is not None:
            out.append(("name", m.group(2)))
        else:
            op = m.group(3)
            out.append(("op", "," if op == ";" else op))           # ; as Sheets in some locales
        pos = m.end()
    return out


class _Parser:
    def __init__(self, tokens: List[Tuple[str, str]]):
        self.t, self.i, self.depth = tokens, 0, 0

    def peek(self) -> Optional[Tuple[str, str]]:
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, kind: str, value: Optional[str] = None) -> Optional[str]:
        tok = self.peek()
        if tok and tok[0] == kind and (value is None or tok[1] == value):
            self.i += 1
            return tok[1]
        return None

    def expect(self, value: str) -> None:
        if self.take("op", value) is None:
            raise FormulaError(f"«{value}» kutilgan edi")

    def parse(self) -> Node:
        node = self.compare()
        if self.peek() is not None:
            raise FormulaError(f"ortiqcha: {self.peek()[1]!r}")
        return node

    def compare(self) -> Node:
        left = self.additive()
        tok = self.peek()
        if tok and tok[0] == "op" and tok[1] in ("<", ">", "<=", ">=", "=", "<>", "!="):
            self.i += 1
            return ("cmp", "<>" if tok[1] == "!=" else tok[1], left, self.additive())
        return left

    def additive(self) -> Node:
        node = self.term()
        while True:
            tok = self.peek()
            if tok and tok[0] == "op" and tok[1] in "+-" and len(tok[1]) == 1:
                self.i += 1
                node = ("bin", tok[1], node, self.term())
            else:
                return node

    def term(self) -> Node:
        node = self.unary()
        while True:
            tok = self.peek()
            if tok and tok[0] == "op" and tok[1] in ("*", "/"):
                self.i += 1
                node = ("bin", tok[1], node, self.unary())
            else:
                return node

    def unary(self) -> Node:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise FormulaError("formula juda chuqur")
        try:
            if self.take("op", "-") is not None:
                return ("neg", self.unary())
            if self.take("op", "+") is not None:
                return self.unary()
            return self.primary()
        finally:
            self.depth -= 1

    def primary(self) -> Node:
        tok = self.peek()
        if tok is None:
            raise FormulaError("formula tugallanmagan")
        if tok[0] == "num":
            self.i += 1
            return ("num", Decimal(tok[1]))
        if tok[0] == "name":
            self.i += 1
            name = tok[1]
            if self.take("op", "(") is not None:
                fn = name.upper()
                if fn not in FUNCTIONS:
                    raise FormulaError(f"nomaʼlum funksiya: {name}")
                args: List[Node] = []
                if self.take("op", ")") is None:
                    while True:
                        args.append(self.compare())
                        if self.take("op", ",") is None:
                            break
                    self.expect(")")
                _arity(fn, len(args))
                return ("fn", fn, tuple(args))
            return ("var", name.lower())
        if self.take("op", "(") is not None:
            node = self.compare()
            self.expect(")")
            return node
        raise FormulaError(f"kutilmagan: {tok[1]!r}")


def _arity(fn: str, n: int) -> None:
    ok = {"IF": n == 3, "ROUND": n in (1, 2), "ABS": n == 1}.get(fn, n >= 1)
    if not ok:
        raise FormulaError(f"{fn}: argumentlar soni notoʻgʻri")


def parse(text: str) -> Node:
    if not isinstance(text, str):
        raise FormulaError("formula matn boʻlishi kerak")
    body = text.strip()
    if body.startswith("="):
        body = body[1:]
    if not body.strip():
        raise FormulaError("formula boʻsh")
    if len(body) > MAX_LENGTH:
        raise FormulaError(f"formula {MAX_LENGTH} belgidan uzun")
    return _Parser(_tokens(body)).parse()


def names(node: Node) -> FrozenSet[str]:
    kind = node[0]
    if kind == "var":
        return frozenset({node[1]})
    if kind == "num":
        return frozenset()
    if kind == "neg":
        return names(node[1])
    if kind in ("bin", "cmp"):
        return names(node[2]) | names(node[3])
    out: FrozenSet[str] = frozenset()
    for a in node[2]:
        out |= names(a)
    return out


def check(text: str, known: Iterable[str]) -> Node:
    """Parse and make sure every column it reads is one of `known` (keys, lower case)."""
    node = parse(text)
    unknown = sorted(names(node) - {k.lower() for k in known})
    if unknown:
        raise FormulaError("nomaʼlum ustun: " + ", ".join(unknown))
    return node


def _num(v: Any) -> Decimal:
    if v is None:
        raise _Empty()
    if isinstance(v, bool):
        return Decimal(int(v))
    if isinstance(v, Decimal):
        return v
    try:
        return Decimal(str(v))
    except InvalidOperation:
        raise _Empty()


def _eval(node: Node, env: Dict[str, Any]) -> Decimal:
    kind = node[0]
    if kind == "num":
        return node[1]
    if kind == "var":
        return _num(env.get(node[1]))
    if kind == "neg":
        return -_eval(node[1], env)
    if kind == "bin":
        a, b = _eval(node[2], env), _eval(node[3], env)
        op = node[1]
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if b == 0:
            raise _Empty()
        return a / b
    if kind == "cmp":
        a, b = _eval(node[2], env), _eval(node[3], env)
        op = node[1]
        res = {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b, "=": a == b, "<>": a != b}[op]
        return Decimal(1 if res else 0)
    fn, args = node[1], node[2]
    if fn == "IF":
        return _eval(args[1], env) if _eval(args[0], env) != 0 else _eval(args[2], env)
    vals = [_eval(a, env) for a in args]
    if fn == "SUM":
        return sum(vals, Decimal(0))
    if fn == "MIN":
        return min(vals)
    if fn == "MAX":
        return max(vals)
    if fn == "ABS":
        return abs(vals[0])
    places = int(vals[1]) if len(vals) > 1 else 0
    places = max(-9, min(places, 6))
    return vals[0].quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def evaluate(node: Node, env: Dict[str, Any]) -> Optional[Decimal]:
    """The formula's value for one row (`env`: column key → number or None), or None when it has no value."""
    try:
        return _eval(node, env)
    except _Empty:
        return None
    except (InvalidOperation, OverflowError):
        return None
