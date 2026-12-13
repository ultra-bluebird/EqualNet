"""Lightweight dimension and unit-scale checker with a seeded-error benchmark.

It tracks the exponents of nine base dimensions and a scale factor relative to SI units. It catches
inconsistent sums, comparisons and results, transcendental functions of a quantity with units, and unit
prefix mismatches. A bare non-zero number combined with a quantity that has units is reported separately
as bare_literal, because project code often keeps units only in a variable name. Zero is compatible with
any unit. It cannot catch an error that keeps the dimensions and scale intact, such as a wrong constant or
a swapped plus and minus. Offset units such as degrees Celsius are not supported.

Usage:
  python dimensioncheck.py --selftest
  python dimensioncheck.py --benchmark [--corpus PATH]
  python dimensioncheck.py --expr "ln(10)/k" --var k=1/day --result day
Exit codes: 0 success, 1 a self-test failed, the expression has issues or a corpus formula is flagged,
2 malformed input.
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
from pathlib import Path
from typing import Optional

import yaml

BASES = ("m", "kg", "s", "A", "K", "mol", "cd", "person", "co2e")
ZERO = tuple(Fraction(0) for _ in BASES)
SEED = 20261213
DEFAULTCORPUS = Path(__file__).resolve().parent.parent / "examples" / "formulacorpus.yaml"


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
    "W": unit(1, kg=1, m=2, s=-3), "Pa": unit(1, kg=1, m=-1, s=-2), "kgco2e": unit(1, co2e=1),
    "J": unit(1, kg=1, m=2, s=-2), "ppm": unit(1e-6),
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


def loadcorpus(path: Path) -> list:
    try:
        formulas = yaml.safe_load(path.read_text(encoding="utf-8"))["formulas"]
    except (OSError, yaml.YAMLError, KeyError, TypeError) as err:
        raise UnitError(f"cannot read the corpus {path}: {err}") from err
    needed = {"formulaid", "expr", "vars", "result", "provenance", "source"}
    for formula in formulas:
        if not needed <= set(formula):
            raise UnitError(f"formula {formula.get('formulaid')} lacks {sorted(needed - set(formula))}")
    return formulas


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
    formulas = [f for f in formulas if f["formulaid"] not in known]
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

    for formula in formulas:
        names = list(formula["vars"])
        for kind, expr, variables in expressionmutants(formula):
            if not changesbehaviour(formula["expr"], expr, names, rng):
                stats[kind][2] += 1
                continue
            tally(kind, formula, bool(check(expr, variables, formula["result"])[0]), expr)
        for kind, expr, variables in declarationmutants(formula):
            tally(kind, formula, bool(check(expr, variables, formula["result"])[0]), str(variables))
    return {"seed": seed, "formulas": len(formulas), "flagged": flagged, "known": known, "stats": stats, "groups": groups, "misses": misses}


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
    print(f"seed {result['seed']}, {result['formulas']} formulas mutated, unexpected findings in the corpus: {result['flagged'] or 'none'}")
    print(f"known findings, not mutated: {result['known'] or 'none'}")
    print("operator | behaviour-changing mutants | detected | rate | equivalent mutants set aside")
    total = detected = 0
    for kind, (count, hits, equivalent) in result["stats"].items():
        rate = f"{hits / count:.2f}" if count else "n/a"
        print(f"{kind} | {count} | {hits} | {rate} | {equivalent}")
        total += count
        detected += hits
    print(f"overall | {total} | {detected} | {detected / total:.2f}")
    print("provenance | mutants | detected | rate")
    for name, (count, hits, _) in sorted(result["groups"].items()):
        print(f"{name} | {count} | {hits} | {hits / count:.2f}")
    for kind, examples in sorted(result["misses"].items()):
        print(f"missed {kind}: {len(examples)}, for example {examples[0]}")


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Dimension and unit-scale checker.")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--corpus", default=str(DEFAULTCORPUS))
    parser.add_argument("--expr")
    parser.add_argument("--var", action="append", default=[], help="name=unit")
    parser.add_argument("--result", default="1")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if args.benchmark:
            result = benchmark(loadcorpus(Path(args.corpus)))
            report(result)
            return 1 if result["flagged"] else 0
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
