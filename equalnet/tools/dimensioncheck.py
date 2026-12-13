"""Lightweight dimension and unit-scale checker with a seeded-error benchmark.

It tracks the exponents of eight base dimensions and a scale factor relative to SI units. It catches
inconsistent sums, comparisons and results, transcendental functions of a quantity with units, and unit
prefix mismatches. It cannot catch an error that keeps the dimensions and scale intact, such as a wrong
constant or a swapped plus and minus. Offset units such as degrees Celsius are not supported.

Usage:
  python dimensioncheck.py --selftest
  python dimensioncheck.py --benchmark
  python dimensioncheck.py --expr "ln(10)/k" --var k=1/day --result day
Exit codes: 0 success, 1 a self-test failed or the expression has issues, 2 malformed input.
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
from typing import Optional

BASES = ("m", "kg", "s", "A", "K", "mol", "cd", "person")
ZERO = tuple(Fraction(0) for _ in BASES)
SEED = 20261213


class UnitError(ValueError):
    """Raised for an unknown or malformed unit."""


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
}
ALTERNATES = {
    "mg": ["g", "kg", "ug"], "g": ["mg", "kg"], "kg": ["g", "mg"], "ug": ["mg"],
    "mm": ["m", "cm"], "cm": ["m", "mm"], "m": ["cm", "mm", "km"], "km": ["m"],
    "s": ["min", "h"], "min": ["s", "h"], "h": ["s", "min", "day"], "day": ["h", "s"],
    "mmol": ["mol"], "mol": ["mmol"],
}
POOL = ("s", "m", "kg", "mol", "K")
FUNCS = {"ln": math.log, "log10": math.log10, "exp": math.exp, "sqrt": math.sqrt, "abs": abs, "min": min, "max": max}


def close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9)


def mul(a: Quantity, b: Quantity) -> Quantity:
    return Quantity(tuple(x + y for x, y in zip(a.dims, b.dims)), a.scale * b.scale)


def div(a: Quantity, b: Quantity) -> Quantity:
    return Quantity(tuple(x - y for x, y in zip(a.dims, b.dims)), a.scale / b.scale)


def power(a: Quantity, p: Fraction) -> Quantity:
    return Quantity(tuple(x * p for x in a.dims), a.scale ** float(p))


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


class Evaluator:
    def __init__(self) -> None:
        self.issues = []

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
            if left.dims != right.dims:
                self.flag("compare_dimension", "the two sides of a comparison differ in dimension")
            elif not close(left.scale, right.scale):
                self.flag("compare_scale", "the two sides of a comparison differ in unit scale")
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
            if left.dims != right.dims:
                self.flag("add_dimension", "terms of a sum differ in dimension")
            elif not close(left.scale, right.scale):
                self.flag("add_scale", "terms of a sum differ in unit scale")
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
            for other in args[1:]:
                if other.dims != args[0].dims:
                    self.flag("minmax_dimension", f"{name} arguments differ in dimension")
                elif not close(other.scale, args[0].scale):
                    self.flag("minmax_scale", f"{name} arguments differ in unit scale")
        return args[0]


def parseunit(text: str) -> Quantity:
    try:
        tree = ast.parse(text.replace("^", "**"), mode="eval")
    except SyntaxError as err:
        raise UnitError(f"cannot read unit {text!r}") from err
    ev = Evaluator()
    result = ev.quantity(tree.body, UNITS)
    if ev.issues:
        raise UnitError(f"unknown or malformed unit {text!r}")
    return result


def check(expr: str, variables: dict, result: str) -> tuple:
    env = {name: parseunit(text) for name, text in variables.items()}
    try:
        tree = ast.parse(expr.replace("^", "**"), mode="eval")
    except SyntaxError as err:
        raise UnitError(f"cannot read expression {expr!r}") from err
    ev = Evaluator()
    got = ev.quantity(tree.body, env)
    want = parseunit(result)
    if got.dims != want.dims:
        ev.flag("result_dimension", "the result has a different dimension from the declared unit")
    elif not close(got.scale, want.scale):
        ev.flag("result_scale", "the result has a different unit scale from the declared unit")
    return ev.issues, got


FORMULAS = [
    {"name": "t90", "expr": "ln(10)/k", "vars": {"k": "1/day"}, "result": "day"},
    {"name": "residualmargin", "expr": "(1 - g) - abs(x - c)/w", "vars": {"x": "mg/L", "c": "mg/L", "w": "mg/L", "g": "1"}, "result": "1"},
    {"name": "langmuir", "expr": "qmax*K*C/(1 + K*C)", "vars": {"qmax": "mg/g", "K": "L/mg", "C": "mg/L"}, "result": "mg/g"},
    {"name": "freshness", "expr": "exp(-dt/tau)", "vars": {"dt": "day", "tau": "day"}, "result": "1"},
    {"name": "remaining", "expr": "exp(-k*t)", "vars": {"k": "1/day", "t": "day"}, "result": "1"},
    {"name": "massbalance", "expr": "C*V", "vars": {"C": "mg/L", "V": "L"}, "result": "mg"},
    {"name": "residencetime", "expr": "V/Q", "vars": {"V": "m^3", "Q": "m^3/day"}, "result": "day"},
    {"name": "lagmodel", "expr": "100*(1 - exp(-k*(t - lag)))", "vars": {"k": "1/day", "t": "day", "lag": "day"}, "result": "1"},
    {"name": "burden", "expr": "(E + ld*D + lc*C)/(P + eps)", "vars": {"E": "kWh", "ld": "kWh/h", "D": "h", "lc": "kWh", "C": "1", "P": "person", "eps": "person"}, "result": "kWh/person"},
    {"name": "dose", "expr": "C*V/m", "vars": {"C": "mg/L", "V": "L", "m": "kg"}, "result": "mg/kg"},
    {"name": "logreduction", "expr": "log10(C0/C1)", "vars": {"C0": "mg/L", "C1": "mg/L"}, "result": "1"},
    {"name": "speed", "expr": "sqrt(2*g*h)", "vars": {"g": "m/s^2", "h": "m"}, "result": "m/s"},
]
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
    base = ast.parse(formula["expr"], mode="eval")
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


def numeric(expr: str, values: dict):
    return eval(compile(expr, "<formula>", "eval"), {"__builtins__": {}}, {**FUNCS, **values})


def changesbehaviour(original: str, mutated: str, names: list, rng: random.Random) -> bool:
    for _ in range(6):
        values = {name: rng.uniform(0.5, 3.0) for name in names}
        before = numeric(original, values)
        try:
            after = numeric(mutated, values)
        except (ValueError, ZeroDivisionError, OverflowError):
            return True
        if not close(before, after):
            return True
    return False


def benchmark(seed: int = SEED) -> dict:
    rng = random.Random(seed)
    falsepositives = [f["name"] for f in FORMULAS if check(f["expr"], f["vars"], f["result"])[0]]
    stats = {kind: [0, 0, 0] for kind in KINDS + ("unitswap", "unitprefix")}
    misses = {}
    for formula in FORMULAS:
        names = list(formula["vars"])
        for kind, expr, variables in expressionmutants(formula):
            if not changesbehaviour(formula["expr"], expr, names, rng):
                stats[kind][2] += 1
                continue
            stats[kind][0] += 1
            issues, _ = check(expr, variables, formula["result"])
            if issues:
                stats[kind][1] += 1
            else:
                misses.setdefault(kind, []).append(f"{formula['name']}: {expr}")
        for kind, expr, variables in declarationmutants(formula):
            stats[kind][0] += 1
            issues, _ = check(expr, variables, formula["result"])
            if issues:
                stats[kind][1] += 1
            else:
                misses.setdefault(kind, []).append(f"{formula['name']}: {variables}")
    return {"seed": seed, "formulas": len(FORMULAS), "falsepositives": falsepositives, "stats": stats, "misses": misses}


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
]


def selftest() -> int:
    failed = 0
    for expr, variables, result, expected in SELFTESTS:
        got = {code for code, _ in check(expr, variables, result)[0]}
        ok = got == expected
        failed += not ok
        print(("pass " if ok else "FAIL ") + f"{expr!r} expected {sorted(expected)} got {sorted(got)}")
    try:
        parseunit("furlong")
        failed += 1
        print("FAIL unknown unit was accepted")
    except UnitError:
        print("pass unknown unit refused")
    print("problems", failed)
    return 1 if failed else 0


def report(result: dict) -> None:
    print(f"seed {result['seed']}, {result['formulas']} correct formulas, false positives: {result['falsepositives'] or 'none'}")
    print("operator | behaviour-changing mutants | detected | rate | equivalent mutants set aside")
    total = detected = 0
    for kind, (count, hits, equivalent) in result["stats"].items():
        rate = f"{hits / count:.2f}" if count else "n/a"
        print(f"{kind} | {count} | {hits} | {rate} | {equivalent}")
        total += count
        detected += hits
    print(f"overall | {total} | {detected} | {detected / total:.2f}")
    for kind, examples in sorted(result["misses"].items()):
        print(f"missed {kind}: {len(examples)}, for example {examples[0]}")


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Dimension and unit-scale checker.")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--expr")
    parser.add_argument("--var", action="append", default=[], help="name=unit")
    parser.add_argument("--result", default="1")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if args.benchmark:
            report(benchmark())
            return 0
        if args.expr:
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
