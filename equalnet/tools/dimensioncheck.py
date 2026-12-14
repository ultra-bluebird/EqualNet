"""Lightweight dimension and unit-scale checker with a seeded-error benchmark.

It tracks the exponents of ten base dimensions and a scale factor relative to SI units. It catches
inconsistent sums, comparisons and results, transcendental functions of a quantity with units, and unit
prefix mismatches. A bare non-zero number combined with a quantity that has units is reported separately
as bare_literal, because project code often keeps units only in a variable name. Zero is compatible with
any unit. It cannot catch an error that keeps the dimensions and scale intact, such as a wrong constant or
a swapped plus and minus. Offset units such as degrees Celsius are not supported.

Corpus expressions and unit texts are untrusted input. Before anything is read or computed, each one must
pass a whitelist of syntax nodes (numbers, names, + - * / **, comparisons and the listed functions), a
length limit and a size limit. The caret is read as a power everywhere. Numbers are computed by a small
evaluator that never calls eval, exec or compile. A corpus is checked as a whole before any formula is used:
ids are unique, variable names are plain identifiers, every unit parses and every list has the right type.

Exposure units. mJ, uJ, kJ, kcal, mW, uW and kW are defined, and token is a counted base dimension. The
UV index is the dimensionless unit uvi. One index stands for 0.025 W/m2 of erythemally weighted irradiance,
a constant the checker cannot see, so a formula must declare it as a variable with units. A power of a
quantity with units, such as (h/href)**1.3, is only unit-free when h and href share a scale, and the
checker reports a mismatch as result_scale.

Benchmark. Each formula is mutated one operator at a time. A mutant that does not change the number on
random inputs is set aside as equivalent. A draw where the original formula itself cannot be evaluated is
skipped. Formulas with an unexpected finding or a declared known finding are reported and not mutated.

Usage:
  python dimensioncheck.py --selftest
  python dimensioncheck.py --benchmark [--corpus PATH]
  python dimensioncheck.py --expr "ln(10)/k" --var k=1/day --result day
  python dimensioncheck.py --units
Exit codes: 0 success, 1 a self-test failed, the expression has issues or a corpus formula is flagged,
2 malformed or refused input.
"""
import argparse
import ast
import copy
import math
import random
import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Optional

import yaml

BASES = ("m", "kg", "s", "A", "K", "mol", "cd", "person", "co2e", "token")
ZERO = tuple(Fraction(0) for _ in BASES)
SEED = 20261213
DEFAULTCORPUS = Path(__file__).resolve().parent.parent / "examples" / "formulacorpus.yaml"
MAXEXPR = 500
MAXNODES = 200
MAXFILE = 1_000_000
MAXFORMULAS = 2000
IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9]*")


class UnitError(ValueError):
    """Raised for an unknown, malformed or refused unit, expression or corpus."""


@dataclass(frozen=True)
class Quantity:
    dims: tuple
    scale: float


def unit(scale: float, **exponents: int) -> Quantity:
    dims = [Fraction(0)] * len(BASES)
    for name, value in exponents.items():
        dims[BASES.index(name)] = Fraction(value)
    return Quantity(tuple(dims), float(scale))


ONE = Quantity(ZERO, 1.0)
UNITS = {
    "s": unit(1, s=1), "min": unit(60, s=1), "h": unit(3600, s=1), "day": unit(86400, s=1),
    "m": unit(1, m=1), "cm": unit(1e-2, m=1), "mm": unit(1e-3, m=1), "km": unit(1e3, m=1),
    "kg": unit(1, kg=1), "g": unit(1e-3, kg=1), "mg": unit(1e-6, kg=1), "ug": unit(1e-9, kg=1),
    "L": unit(1e-3, m=3), "mol": unit(1, mol=1), "mmol": unit(1e-3, mol=1), "K": unit(1, K=1),
    "kWh": unit(3.6e6, kg=1, m=2, s=-2), "person": unit(1, person=1),
    "W": unit(1, kg=1, m=2, s=-3), "Pa": unit(1, kg=1, m=-1, s=-2), "kgco2e": unit(1, co2e=1),
    "J": unit(1, kg=1, m=2, s=-2), "ppm": unit(1e-6),
    "mJ": unit(1e-3, kg=1, m=2, s=-2), "uJ": unit(1e-6, kg=1, m=2, s=-2), "kJ": unit(1e3, kg=1, m=2, s=-2),
    "kcal": unit(4184, kg=1, m=2, s=-2), "mW": unit(1e-3, kg=1, m=2, s=-3), "uW": unit(1e-6, kg=1, m=2, s=-3),
    "kW": unit(1e3, kg=1, m=2, s=-3), "uvi": unit(1), "token": unit(1, token=1),
}
ALTERNATES = {
    "mg": ["g", "kg", "ug"], "g": ["mg", "kg"], "kg": ["g", "mg"], "ug": ["mg"],
    "mm": ["m", "cm"], "cm": ["m", "mm"], "m": ["cm", "mm", "km"], "km": ["m"],
    "s": ["min", "h"], "min": ["s", "h"], "h": ["s", "min", "day"], "day": ["h", "s"],
    "mmol": ["mol"], "mol": ["mmol"],
    "mJ": ["J", "uJ", "kJ"], "uJ": ["mJ", "J"], "kJ": ["J", "mJ", "kcal"], "kcal": ["J", "kJ"],
    "mW": ["W", "uW", "kW"], "uW": ["mW", "W"], "kW": ["W", "mW"],
}
POOL = ("s", "m", "kg", "mol", "K")
FUNCS = {"ln": math.log, "log10": math.log10, "exp": math.exp, "sqrt": math.sqrt, "abs": abs, "min": min, "max": max}

SAFENODES = (
    ast.Expression, ast.Constant, ast.Name, ast.Load, ast.UnaryOp, ast.USub, ast.UAdd,
    ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Call,
    ast.Compare, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq,
)
COMPARES = {ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b,
            ast.GtE: lambda a, b: a >= b, ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b}


def close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9)


def mul(a: Quantity, b: Quantity) -> Quantity:
    return Quantity(tuple(x + y for x, y in zip(a.dims, b.dims)), a.scale * b.scale)


def div(a: Quantity, b: Quantity) -> Quantity:
    return Quantity(tuple(x - y for x, y in zip(a.dims, b.dims)), a.scale / b.scale)


def power(a: Quantity, p: Fraction) -> Quantity:
    return Quantity(tuple(x * p for x in a.dims), a.scale ** float(p))


@lru_cache(maxsize=2048)
def safetree(expr: str) -> ast.Expression:
    if not isinstance(expr, str) or not expr.strip() or len(expr) > MAXEXPR:
        raise UnitError(f"an expression must be text of 1 to {MAXEXPR} characters")
    try:
        tree = ast.parse(expr.replace("^", "**"), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as err:
        raise UnitError(f"cannot read expression {expr[:60]!r}") from err
    count = 0
    for node in ast.walk(tree):
        count += 1
        if count > MAXNODES:
            raise UnitError(f"expression has more than {MAXNODES} parts")
        if not isinstance(node, SAFENODES):
            raise UnitError(f"expression uses {type(node).__name__}, which is not allowed")
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise UnitError("only plain numbers are allowed as constants")
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCS or node.keywords or not 1 <= len(node.args) <= 4:
                raise UnitError("only the listed functions with 1 to 4 plain arguments are allowed")
        elif isinstance(node, ast.Compare) and len(node.ops) != 1:
            raise UnitError("chained comparisons are not allowed")
    return tree


def numeric(expr: str, values: dict):
    tree = safetree(expr)

    def walk(node: ast.AST):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            return values[node.id]
        if isinstance(node, ast.UnaryOp):
            inner = walk(node.operand)
            return -inner if isinstance(node.op, ast.USub) else inner
        if isinstance(node, ast.BinOp):
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            return left ** right
        if isinstance(node, ast.Call):
            return FUNCS[node.func.id](*[walk(arg) for arg in node.args])
        return COMPARES[type(node.ops[0])](walk(node.left), walk(node.comparators[0]))

    try:
        result = walk(tree)
    except (ArithmeticError, ValueError, KeyError, TypeError, RecursionError) as err:
        raise ValueError(f"cannot evaluate {expr[:60]!r}: {type(err).__name__}") from err
    if isinstance(result, complex):
        raise ValueError(f"cannot evaluate {expr[:60]!r}: the result is complex")
    return result


def literalvalue(node: ast.AST) -> Optional[Fraction]:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        inner = literalvalue(node.operand)
        if inner is None:
            return None
        return -inner if isinstance(node.op, ast.USub) else inner
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        top, bottom = literalvalue(node.left), literalvalue(node.right)
        if top is not None and bottom not in (None, 0):
            return top / bottom
    return None


def bareliteral(node: ast.AST) -> Optional[Fraction]:
    if isinstance(node, ast.Constant) or (isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Constant)):
        return literalvalue(node)
    return None


class Evaluator:
    def __init__(self) -> None:
        self.issues = []

    def compatible(self, left: Quantity, right: Quantity, lnode: ast.AST, rnode: ast.AST,
                   dimcode: str, scalecode: str, what: str) -> None:
        if left.dims != right.dims:
            for node in (lnode, rnode):
                literal = bareliteral(node)
                if literal is not None:
                    if literal != 0:
                        self.flag("bare_literal", f"{what}: a bare number is combined with a quantity that has units")
                    return
            self.flag(dimcode, f"{what} differ in dimension")
        elif not close(left.scale, right.scale):
            self.flag(scalecode, f"{what} differ in unit scale")

    def flag(self, code: str, message: str) -> None:
        self.issues.append((code, message))

    def quantity(self, node: ast.AST, env: dict) -> Quantity:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return ONE
        if isinstance(node, ast.Name):
            if node.id not in env:
                self.flag("unknown_variable", f"{node.id} has no declared unit")
                return ONE
            return env[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return self.quantity(node.operand, env)
        if isinstance(node, ast.BinOp):
            return self.binary(node, env)
        if isinstance(node, ast.Call):
            return self.call(node, env)
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, right = self.quantity(node.left, env), self.quantity(node.comparators[0], env)
            self.compatible(left, right, node.left, node.comparators[0], "compare_dimension", "compare_scale", "the two sides of a comparison")
            return ONE
        self.flag("unsupported_syntax", type(node).__name__)
        return ONE

    def binary(self, node: ast.BinOp, env: dict) -> Quantity:
        op = type(node.op)
        if op is ast.Pow:
            base = self.quantity(node.left, env)
            exponent = literalvalue(node.right)
            if exponent is None:
                self.quantity(node.right, env)
                if base.dims != ZERO or not close(base.scale, 1.0):
                    self.flag("nonliteral_exponent", "a quantity with units is raised to a non-literal power")
                return base if base.dims != ZERO else ONE
            return power(base, exponent)
        left, right = self.quantity(node.left, env), self.quantity(node.right, env)
        if op in (ast.Add, ast.Sub):
            self.compatible(left, right, node.left, node.right, "add_dimension", "add_scale", "terms of a sum")
            return left
        if op is ast.Mult:
            return mul(left, right)
        if op is ast.Div:
            return div(left, right)
        self.flag("unsupported_syntax", op.__name__)
        return ONE

    def call(self, node: ast.Call, env: dict) -> Quantity:
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCS or not node.args:
            self.flag("unsupported_syntax", "call")
            return ONE
        name = node.func.id
        args = [self.quantity(arg, env) for arg in node.args]
        if name in ("ln", "log10", "exp"):
            if args[0].dims != ZERO:
                self.flag("arg_dimension", f"{name} needs a dimensionless argument")
            elif not close(args[0].scale, 1.0):
                self.flag("arg_scale", f"{name} argument is dimensionless but carries a unit scale")
            return ONE
        if name == "sqrt":
            return power(args[0], Fraction(1, 2))
        if name in ("min", "max"):
            for index in range(1, len(args)):
                self.compatible(args[0], args[index], node.args[0], node.args[index], "minmax_dimension", "minmax_scale", f"{name} arguments")
        return args[0]


def parseunit(text: str) -> Quantity:
    tree = safetree(text)
    ev = Evaluator()
    result = ev.quantity(tree.body, UNITS)
    if ev.issues:
        raise UnitError(f"unknown or malformed unit {text[:60]!r}")
    return result


def check(expr: str, variables: dict, result: str) -> tuple:
    env = {name: parseunit(text) for name, text in variables.items()}
    tree = safetree(expr)
    ev = Evaluator()
    got = ev.quantity(tree.body, env)
    want = parseunit(result)
    if got.dims != want.dims:
        ev.flag("result_dimension", "the result has a different dimension from the declared unit")
    elif not close(got.scale, want.scale):
        ev.flag("result_scale", "the result has a different unit scale from the declared unit")
    return ev.issues, got


def validatecorpus(formulas) -> list:
    if not isinstance(formulas, list) or not 1 <= len(formulas) <= MAXFORMULAS:
        raise UnitError(f"the corpus formulas must be a list of 1 to {MAXFORMULAS} items")
    needed = {"formulaid", "expr", "vars", "result", "provenance", "source"}
    seen = set()
    for formula in formulas:
        if not isinstance(formula, dict):
            raise UnitError("every corpus formula must be a mapping")
        if not needed <= set(formula):
            raise UnitError(f"formula {formula.get('formulaid')} lacks {sorted(needed - set(formula))}")
        label = formula["formulaid"]
        if not isinstance(label, str) or not label or label in seen:
            raise UnitError(f"formula id {label!r} must be unique text")
        seen.add(label)
        if not isinstance(formula["vars"], dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in formula["vars"].items()):
            raise UnitError(f"formula {label}: vars must map names to unit text")
        if any(not IDENTIFIER.fullmatch(name) or name in FUNCS for name in formula["vars"]):
            raise UnitError(f"formula {label}: variable names must be plain identifiers that are not function names")
        if not isinstance(formula["result"], str) or not isinstance(formula["provenance"], str) or not isinstance(formula["source"], str):
            raise UnitError(f"formula {label}: result, provenance and source must be text")
        known = formula.get("knownissues", [])
        if not isinstance(known, list) or not all(isinstance(code, str) for code in known):
            raise UnitError(f"formula {label}: knownissues must be a list of text")
        try:
            safetree(formula["expr"])
            for text in (*formula["vars"].values(), formula["result"]):
                parseunit(text)
        except UnitError as err:
            raise UnitError(f"formula {label} is refused: {err}") from err
    return formulas


def loadcorpus(path: Path) -> list:
    try:
        if path.stat().st_size > MAXFILE:
            raise UnitError(f"the corpus {path} is larger than {MAXFILE} bytes")
        formulas = yaml.safe_load(path.read_text(encoding="utf-8"))["formulas"]
    except (OSError, yaml.YAMLError, KeyError, TypeError) as err:
        raise UnitError(f"cannot read the corpus {path}: {err}") from err
    return validatecorpus(formulas)


KINDS = ("dropfactor", "exponent", "swapmuldiv", "muladd", "swapaddsub", "wrongconstant")


class Rewriter(ast.NodeTransformer):
    def __init__(self, kind: str, target: int) -> None:
        self.kind, self.target, self.seen, self.skip = kind, target, 0, set()

    def hit(self) -> bool:
        index = self.seen
        self.seen += 1
        return index == self.target

    def visit_Call(self, node: ast.Call) -> ast.AST:
        if isinstance(node.func, ast.Name):
            self.skip.add(id(node.func))
        return self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if id(node) in self.skip:
            return node
        if self.kind == "dropfactor" and self.hit():
            return ast.Constant(1)
        if self.kind == "exponent" and self.hit():
            return ast.BinOp(left=node, op=ast.Pow(), right=ast.Constant(2))
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        op = type(node.op)
        if self.kind == "swapmuldiv" and op in (ast.Mult, ast.Div) and self.hit():
            node.op = ast.Div() if op is ast.Mult else ast.Mult()
        elif self.kind == "muladd" and op in (ast.Mult, ast.Div) and self.hit():
            node.op = ast.Add() if op is ast.Mult else ast.Sub()
        elif self.kind == "swapaddsub" and op in (ast.Add, ast.Sub) and self.hit():
            node.op = ast.Sub() if op is ast.Add else ast.Add()
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if self.kind == "wrongconstant" and isinstance(node.value, (int, float)) and not isinstance(node.value, bool) and self.hit():
            return ast.Constant(node.value * 2)
        return node


def expressionmutants(formula: dict):
    base = safetree(formula["expr"])
    for kind in KINDS:
        probe = Rewriter(kind, -1)
        probe.visit(copy.deepcopy(base))
        for index in range(probe.seen):
            tree = Rewriter(kind, index).visit(copy.deepcopy(base))
            ast.fix_missing_locations(tree)
            yield kind, ast.unparse(tree.body), formula["vars"]


def declarationmutants(formula: dict):
    seen = set()
    for name, text in formula["vars"].items():
        original = parseunit(text)
        for pooled in POOL:
            if parseunit(pooled).dims != original.dims:
                seen.add(("unitswap", name, pooled))
        for token in re.findall(r"[A-Za-z]+", text):
            for alt in ALTERNATES.get(token, []):
                seen.add(("unitprefix", name, re.sub(rf"\b{token}\b", alt, text, count=1)))
    for kind, name, text in sorted(seen):
        yield kind, formula["expr"], {**formula["vars"], name: text}


def changesbehaviour(original: str, mutated: str, names: list, rng: random.Random) -> bool:
    for _ in range(6):
        values = {name: rng.uniform(0.5, 3.0) for name in names}
        try:
            before = numeric(original, values)
        except ValueError:
            continue
        try:
            after = numeric(mutated, values)
        except ValueError:
            return True
        if not close(before, after):
            return True
    return False


def benchmark(formulas: list, seed: int = SEED) -> dict:
    rng = random.Random(seed)
    flagged = {}
    known = {}
    for formula in formulas:
        codes = sorted({code for code, _ in check(formula["expr"], formula["vars"], formula["result"])[0]})
        expected = sorted(formula.get("knownissues", []))
        if codes and codes == expected:
            known[formula["formulaid"]] = codes
        elif codes or expected:
            flagged[formula["formulaid"]] = codes
    skipped = set(known) | set(flagged)
    mutated = [f for f in formulas if f["formulaid"] not in skipped]
    stats = {kind: [0, 0, 0] for kind in KINDS + ("unitswap", "unitprefix")}
    groups = {}
    misses = {}

    def tally(kind: str, formula: dict, detected: bool, example: str) -> None:
        stats[kind][0] += 1
        stats[kind][1] += detected
        group = groups.setdefault(formula["provenance"], [0, 0, 0])
        group[0] += 1
        group[1] += detected
        if not detected:
            group[2] += 1
            misses.setdefault(kind, []).append(f"{formula['formulaid']}: {example}")

    for formula in mutated:
        names = list(formula["vars"])
        for kind, expr, variables in expressionmutants(formula):
            if not changesbehaviour(formula["expr"], expr, names, rng):
                stats[kind][2] += 1
                continue
            tally(kind, formula, bool(check(expr, variables, formula["result"])[0]), expr)
        for kind, expr, variables in declarationmutants(formula):
            tally(kind, formula, bool(check(expr, variables, formula["result"])[0]), str(variables))
    return {"seed": seed, "formulas": len(mutated), "flagged": flagged, "known": known, "stats": stats, "groups": groups, "misses": misses}


SELFTESTS = [
    ("ln(10)/k", {"k": "1/day"}, "day", set()),
    ("ln(10)*k", {"k": "1/day"}, "day", {"result_dimension"}),
    ("a + b", {"a": "mg/L", "b": "day"}, "mg/L", {"add_dimension"}),
    ("a + b", {"a": "mg/L", "b": "g/L"}, "mg/L", {"add_scale"}),
    ("exp(t)", {"t": "day"}, "1", {"arg_dimension"}),
    ("log10(a/b)", {"a": "mg/L", "b": "g/L"}, "1", {"arg_scale"}),
    ("sqrt(2*g*h)", {"g": "m/s^2", "h": "m"}, "m/s", set()),
    ("a**b", {"a": "m", "b": "m"}, "m", {"nonliteral_exponent"}),
    ("a <= b", {"a": "m", "b": "s"}, "1", {"compare_dimension"}),
    ("x", {"x": "mg/L"}, "g/L", {"result_scale"}),
    ("abs(x - c)/w", {"x": "mg/L", "c": "mg/L", "w": "mg/L"}, "1", set()),
    ("x*y", {"x": "mg/L"}, "mg/L", {"unknown_variable"}),
    ("min(a, b)", {"a": "m", "b": "s"}, "m", {"minmax_dimension"}),
    ("a^2", {"a": "m"}, "m^2", set()),
    ("x < 250.0", {"x": "kg/m/s"}, "1", {"bare_literal"}),
    ("x > 0", {"x": "kg/m/s"}, "1", set()),
    ("max(a, 1.0)", {"a": "m^3"}, "m^3", {"bare_literal"}),
    ("old - sev*dk/scale", {"old": "ppm", "sev": "ppm", "dk": "ppm", "scale": "ppm"}, "ppm", set()),
    ("old - sev*dk", {"old": "ppm", "sev": "ppm", "dk": "ppm"}, "ppm", {"add_scale"}),
    ("cap/(uvi*rate)", {"cap": "mJ/cm^2", "uvi": "uvi", "rate": "mJ/cm^2/s"}, "s", set()),
    ("cap/(uvi*rate)", {"cap": "mJ/cm^2", "uvi": "uvi", "rate": "J/cm^2/s"}, "s", {"result_scale"}),
    ("(h/href)**1.3", {"h": "mJ/cm^2", "href": "mJ/cm^2"}, "1", set()),
    ("(h/href)**1.3", {"h": "mJ/cm^2", "href": "J/cm^2"}, "1", {"result_scale"}),
    ("a + b", {"a": "mJ/cm^2", "b": "J/cm^2"}, "mJ/cm^2", {"add_scale"}),
    ("a + b", {"a": "mJ/cm^2", "b": "mW/cm^2"}, "mJ/cm^2", {"add_dimension"}),
    ("n*e", {"n": "token", "e": "J/token"}, "J", set()),
    ("x", {"x": "kcal"}, "J", {"result_scale"}),
    ("uvi*e", {"uvi": "uvi", "e": "W/m^2"}, "W/m^2", set()),
]
HOSTILE = [
    "().__class__",
    "__import__('os').system('x')",
    "[x for x in y]",
    "x.real",
    "(lambda: 1)()",
    "x if y else z",
    "'text'",
    "1j",
    "True",
    "ln(x, key=1)",
    "open(x)",
    "a < b < c",
    "x // y",
    "x % y",
    "x @ y",
    "not x",
    "x and y",
    "(1, 2)",
    "ln(x)(y)",
    "-" * 400 + "1",
    "a" * 600,
    "",
]
NUMERIC = [
    ("x + 1", {"x": 2.0}, 3.0),
    ("max(x, 5) - min(x, 1)", {"x": 2.0}, 4.0),
    ("x < 3", {"x": 2.0}, True),
    ("x^2", {"x": 3.0}, 9.0),
]
NUMERICFAIL = ["x / 0", "9 ** 9 ** 9 ** 9", "(0 - 8) ** 0.5", "unknown + 1", "ln(0)", "sqrt(0 - 1)"]
GOODFORMULA = {"formulaid": "g", "expr": "a*b", "vars": {"a": "m", "b": "s"}, "result": "m*s", "provenance": "test", "source": "test"}
BADCORPORA = [
    ("an empty corpus", []),
    ("a duplicate id", [GOODFORMULA, dict(GOODFORMULA)]),
    ("a variable name that is not an identifier", [{**GOODFORMULA, "vars": {"1a": "m", "b": "s"}}]),
    ("a variable named as a function", [{**GOODFORMULA, "vars": {"ln": "m", "b": "s"}}]),
    ("a hostile expression", [{**GOODFORMULA, "expr": "a.real*b"}]),
    ("an unknown unit", [{**GOODFORMULA, "vars": {"a": "furlong", "b": "s"}}]),
    ("known issues that are not a list", [{**GOODFORMULA, "knownissues": "add_scale"}]),
    ("a missing field", [{k: v for k, v in GOODFORMULA.items() if k != "source"}]),
    ("a formula that is not a mapping", ["a*b"]),
]


def selftest() -> int:
    failed = 0

    def expect(label: str, ok: bool) -> None:
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    for expr, variables, result, expected in SELFTESTS:
        got = {code for code, _ in check(expr, variables, result)[0]}
        expect(f"{expr!r} expected {sorted(expected)} got {sorted(got)}", got == expected)
    expect("unknown unit refused", _refused(lambda: parseunit("furlong")))
    expect("hostile unit text refused", _refused(lambda: parseunit("__import__('os')")) and _refused(lambda: parseunit("")))
    expect("hostile expression refused by check", _refused(lambda: check("x.real", {"x": "m"}, "m")))
    for expr in HOSTILE:
        expect(f"hostile expression refused: {expr[:40]!r}", _refused(lambda e=expr: safetree(e)))
    for expr, values, expected in NUMERIC:
        got = numeric(expr, values)
        expect(f"numeric {expr!r} expected {expected} got {got}", got == expected)
    for expr in NUMERICFAIL:
        expect(f"numeric {expr!r} refused", _refused(lambda e=expr: numeric(e, {"x": 1.0})))
    for label, corpus in BADCORPORA:
        expect(f"corpus with {label} refused", _refused(lambda c=corpus: validatecorpus(c)))
    expect("a good corpus is accepted", validatecorpus([GOODFORMULA]) == [GOODFORMULA])
    expect("a formula whose original cannot be evaluated is set aside", changesbehaviour("sqrt(x - 5)", "sqrt(x - 6)", ["x"], random.Random(1)) is False)
    expect("a mutant that cannot be evaluated counts as behaviour-changing", changesbehaviour("x + 1", "ln(0 - x)", ["x"], random.Random(1)) is True)
    print("problems", failed)
    return 1 if failed else 0


def _refused(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def describe(quantity: Quantity) -> str:
    parts = [f"{base}^{exp}" for base, exp in zip(BASES, quantity.dims) if exp != 0]
    return " ".join(parts) or "dimensionless"


def listunits() -> None:
    print("unit | dimensions | scale to SI")
    for name in sorted(UNITS):
        print(f"{name} | {describe(UNITS[name])} | {UNITS[name].scale:g}")


def report(result: dict) -> None:
    print(f"seed {result['seed']}, {result['formulas']} formulas mutated, unexpected findings in the corpus: {result['flagged'] or 'none'}")
    print(f"known findings, not mutated: {result['known'] or 'none'}")
    print("operator | behaviour-changing mutants | detected | rate | equivalent mutants set aside")
    total = detected = 0
    for kind, (count, hits, equivalent) in result["stats"].items():
        rate = f"{hits / count:.2f}" if count else "n/a"
        print(f"{kind} | {count} | {hits} | {rate} | {equivalent}")
        total += count
        detected += hits
    print(f"overall | {total} | {detected} | {detected / total:.2f}" if total else "overall | 0 | 0 | n/a")
    print("provenance | mutants | detected | rate")
    for name, (count, hits, _) in sorted(result["groups"].items()):
        print(f"{name} | {count} | {hits} | {hits / count:.2f}")
    for kind, examples in sorted(result["misses"].items()):
        print(f"missed {kind}: {len(examples)}, for example {examples[0]}")


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Dimension and unit-scale checker.")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--units", action="store_true")
    parser.add_argument("--corpus", default=str(DEFAULTCORPUS))
    parser.add_argument("--expr")
    parser.add_argument("--var", action="append", default=[], help="name=unit")
    parser.add_argument("--result", default="1")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if args.units:
            listunits()
            return 0
        if args.benchmark:
            result = benchmark(loadcorpus(Path(args.corpus)))
            report(result)
            return 1 if result["flagged"] else 0
        if args.expr:
            if any("=" not in item for item in args.var):
                raise UnitError("each --var must look like name=unit")
            variables = dict(item.split("=", 1) for item in args.var)
            issues, _ = check(args.expr, variables, args.result)
            for code, message in issues:
                print(f"{code}: {message}")
            print("no issues" if not issues else f"{len(issues)} issue(s)")
            return 1 if issues else 0
    except (UnitError, ValueError) as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
