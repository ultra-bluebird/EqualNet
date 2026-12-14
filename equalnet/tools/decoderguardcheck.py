"""Advisory differential decoding matrix and fail-open comparison checks.

Design proposal. It measures how the decoders available on this machine treat hostile inputs, shows
where numeric comparisons fail open, and reports the nesting depth of data files. It proposes no depth
bound: the depth shown is data for the host's choice. It decodes only the inputs it builds or the files
you name, and it never executes them.

Decoders measured when present
  pyjson default     the Python json module as shipped
  pyjson strict      the same module refusing duplicate keys, NaN, Infinity, overflowing numbers and
                     structures deeper than the depth argument
  sqlite json        the SQLite json_valid and json_extract functions
  node               JSON.parse in Node, run once per batch
  yaml safe          PyYAML safe_load
  yaml strict        safe_load refusing duplicate keys, merge keys and non-finite floats
A decoder that is not installed is shown as unavailable and is never guessed. Lua and serde_json are
not available here, so they are not measured. jsonschema validates decoded data and is not a decoder.

Fail-open checks
  guards   a property test of the naive form (deny when x is over the maximum) against the guarded form
           (finite and between both bounds) on NaN, the infinities, overflowing text and random floats.
  scan     a heuristic scan of Python files for ordering comparisons to numeric constants in a function
           with no finiteness test. It flags candidates and has many harmless hits.
  depth    the nesting depth of parsed JSON and YAML files, with a cap on visited nodes.

Usage:
  python decoderguardcheck.py [--fuzz N] [--depth N] [--files PATH ...]
  python decoderguardcheck.py --selftest
Exit codes: 0 all checks passed, 1 a check failed, 2 a usage or input error.
"""
import argparse
import ast
import json
import math
import random
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import yaml

MAXBYTES = 2_000_000
MAXNODES = 1_000_000
JSONCASES = (
    ("valid object", '{"a":1}', False),
    ("duplicate key", '{"a":1,"a":2}', True),
    ("NaN", '{"a":NaN}', False),
    ("Infinity", '{"a":Infinity}', False),
    ("negative Infinity", '{"a":-Infinity}', False),
    ("overflowing number", '{"a":1e9999}', False),
    ("overflowing negative", '{"a":-1e9999}', False),
    ("trailing comma", "[1,]", False),
    ("single quotes", "{'a':1}", False),
    ("comment", '{"a":1}/*x*/', False),
    ("leading zero", '{"a":01}', False),
    ("plus sign", '{"a":+1}', False),
    ("raw newline in string", '{"a":"x\ny"}', False),
    ("lone surrogate escape", '{"a":"\\ud800"}', False),
    ("5000 digit integer", '{"a":' + "9" * 5000 + "}", False),
    ("depth 1500 arrays", "[" * 1500 + "]" * 1500, False),
    ("empty text", "", False),
)
YAMLCASES = (
    ("valid mapping", "a: 1", False),
    ("duplicate key", "a: 1\na: 2", True),
    ("dot nan", "a: .nan", False),
    ("dot inf", "a: .inf", False),
    ("negative dot inf", "a: -.inf", False),
    ("overflowing float", "a: 1.0e+9999", False),
    ("alias", "a: &x [1]\nb: *x", False),
    ("python object tag", "a: !!python/object/apply:os.getcwd []", False),
    ("merge key", "base: &b {a: 1}\nc:\n  <<: *b", False),
    ("depth 5000 flow", "a: " + "[" * 5000 + "]" * 5000, False),
)
NODESCRIPT = (
    "const t=JSON.parse(require('fs').readFileSync(0,'utf8'));"
    "const nf=x=>typeof x==='number'?!isFinite(x):(x&&typeof x==='object')?Object.values(x).some(nf):false;"
    "console.log(JSON.stringify(t.map(([s,p])=>{try{const v=JSON.parse(s);"
    "if(nf(v))return 'accept:nonfinite';"
    "if(p&&v&&typeof v==='object'&&!Array.isArray(v)&&'a' in v)return 'accept:a='+String(v.a);"
    "return 'accept'}catch(e){return 'reject'}})))"
)


def nonfinite(value) -> bool:
    stack = [value]
    seen = 0
    while stack and seen < MAXNODES:
        item = stack.pop()
        seen += 1
        if isinstance(item, float) and not math.isfinite(item):
            return True
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return False


def depth(value) -> tuple:
    best = visited = 0
    stack = [(value, 0)]
    while stack and visited < MAXNODES:
        item, level = stack.pop()
        visited += 1
        children = list(item.values()) if isinstance(item, dict) else list(item) if isinstance(item, (list, tuple)) else []
        if children or isinstance(item, (dict, list, tuple)):
            level += 1
        best = max(best, level)
        stack.extend((c, level) for c in children)
    return best, visited >= MAXNODES


def strictjson(text: str, maxdepth: int = 64):
    def pairs(items):
        keys = [k for k, _ in items]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate key")
        return dict(items)

    def constant(name):
        raise ValueError("non-finite constant")

    def number(raw):
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError("overflowing number")
        return value

    value = json.loads(text, object_pairs_hook=pairs, parse_constant=constant, parse_float=number)
    if depth(value)[0] > maxdepth:
        raise ValueError("too deep")
    return value


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        seen = set()
        for knode, _ in node.value:
            if knode.tag == "tag:yaml.org,2002:merge":
                raise yaml.constructor.ConstructorError(None, None, "merge key refused", knode.start_mark)
            key = self.construct_object(knode, deep=True)
            if key in seen:
                raise yaml.constructor.ConstructorError(None, None, "duplicate key", knode.start_mark)
            seen.add(key)
        return super().construct_mapping(node, deep)


def strictfloat(loader, node):
    value = yaml.SafeLoader.construct_yaml_float(loader, node)
    if not math.isfinite(value):
        raise yaml.constructor.ConstructorError(None, None, "non-finite float", node.start_mark)
    return value


StrictLoader.add_constructor("tag:yaml.org,2002:float", strictfloat)


def pycell(loader, text: str, probe: bool) -> str:
    try:
        value = loader(text)
    except Exception:
        return "reject"
    if nonfinite(value):
        return "accept:nonfinite"
    if probe and isinstance(value, dict) and "a" in value:
        return f"accept:a={value['a']}"
    return "accept"


def sqlitecell(text: str, probe: bool) -> str:
    con = sqlite3.connect(":memory:")
    try:
        if not con.execute("select json_valid(?)", (text,)).fetchone()[0]:
            return "reject"
        value = con.execute("select json_extract(?, '$.a')", (text,)).fetchone()[0]
    except sqlite3.Error:
        return "reject"
    finally:
        con.close()
    if isinstance(value, float) and not math.isfinite(value):
        return "accept:nonfinite"
    return f"accept:a={value}" if probe and value is not None else "accept"


def nodecells(cases) -> list:
    if not shutil.which("node"):
        return ["unavailable"] * len(cases)
    try:
        out = subprocess.run(["node", "-e", NODESCRIPT], input=json.dumps([[t, p] for _, t, p in cases]), capture_output=True, text=True, timeout=20, check=True)
        return json.loads(out.stdout)
    except (subprocess.SubprocessError, ValueError, OSError):
        return ["unavailable"] * len(cases)


def jsonmatrix(cases) -> list:
    nodes = nodecells(cases)
    rows = []
    for (label, text, probe), node in zip(cases, nodes):
        cells = {
            "pyjson default": pycell(json.loads, text, probe),
            "pyjson strict": pycell(strictjson, text, probe),
            "sqlite json": sqlitecell(text, probe),
            "node": node,
            "yaml safe": pycell(yaml.safe_load, text, probe),
        }
        rows.append((label, cells))
    return rows


def yamlmatrix(cases) -> list:
    return [(label, {"yaml safe": pycell(yaml.safe_load, text, probe), "yaml strict": pycell(lambda t: yaml.load(t, Loader=StrictLoader), text, probe)}) for label, text, probe in cases]


def fuzz(count: int, seed: int) -> dict:
    rng = random.Random(seed)
    seeds = ['{"a":[1,2,{"b":null}],"c":"x"}', '[true,false,1.5,-2e3]', '{"k":{"k":{"k":[]}}}', '"text"', '{"a":1,"b":2}']
    alphabet = '{}[]",:0123456789.eE+-nulltrfaNIy \t\\/*\x00'
    texts = []
    for _ in range(count):
        chars = list(rng.choice(seeds))
        for _ in range(rng.randint(1, 3)):
            spot = rng.randrange(len(chars) + 1)
            action = rng.choice("dir")
            if action == "d" and chars:
                del chars[min(spot, len(chars) - 1)]
            elif action == "i":
                chars.insert(spot, rng.choice(alphabet))
            elif chars:
                chars[min(spot, len(chars) - 1)] = rng.choice(alphabet)
        texts.append("".join(chars))
    cases = [("fuzz", t, False) for t in texts]
    nodes = nodecells(cases)
    strict = sum(pycell(strictjson, t, False).startswith("accept") for t in texts)
    odd = {"default python": 0, "sqlite json": 0, "node": 0}
    for text, node in zip(texts, nodes):
        if not pycell(strictjson, text, False).startswith("accept"):
            continue
        odd["default python"] += pycell(json.loads, text, False) == "reject"
        odd["sqlite json"] += sqlitecell(text, False) == "reject"
        odd["node"] += node == "reject"
    return {"count": count, "strict accepted": strict, "strict accepted but rejected by": odd, "node ran": nodes[0] != "unavailable" if nodes else False}


def naivedeny(x: float, maximum: float) -> bool:
    return not (x > maximum)


def guarded(x: float, low: float, high: float) -> bool:
    return math.isfinite(x) and low <= x <= high


def guardtest(trials: int, seed: int) -> dict:
    rng = random.Random(seed)
    specials = [float("nan"), float("inf"), float("-inf"), float("1e9999"), float("-1e9999"), -0.0, 0.0, 1.0, 100.0, 100.0000001]
    values = specials + [rng.uniform(-1e6, 1e6) for _ in range(trials)] + [rng.choice(specials) for _ in range(trials)]
    wrong = sum(guarded(v, 0.0, 100.0) != (math.isfinite(v) and 0.0 <= v <= 100.0) for v in values)
    passed_nonfinite = sum(guarded(v, 0.0, 100.0) for v in values if not math.isfinite(v))
    naive_allows_nonfinite = [repr(v) for v in specials if not math.isfinite(v) and not (v > 100.0)]
    return {"values": len(values), "guard disagreements": wrong, "guard allows non-finite": passed_nonfinite, "naive form allows": naive_allows_nonfinite}


def scan_failopen(source: str, name: str) -> list:
    sites = []
    for fn in ast.walk(ast.parse(source)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls = {n.func.id if isinstance(n.func, ast.Name) else n.func.attr for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, (ast.Name, ast.Attribute))}
        if calls & {"isfinite", "isnan", "isinf", "finite"}:
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Compare) and any(isinstance(op, (ast.Gt, ast.GtE, ast.Lt, ast.LtE)) for op in node.ops):
                parts = [node.left, *node.comparators]
                number = any(isinstance(p, ast.Constant) and isinstance(p.value, (int, float)) and not isinstance(p.value, bool) for p in parts)
                variable = any(isinstance(p, (ast.Name, ast.Attribute, ast.Subscript)) for p in parts)
                if number and variable:
                    sites.append((name, node.lineno, fn.name))
    return sites


def inspect_files(paths: list) -> tuple:
    sites, depths = [], []
    for name in paths:
        target = Path(name).resolve()
        target.relative_to(Path.cwd().resolve())
        if target.stat().st_size > MAXBYTES:
            raise ValueError(f"{name} is over the size limit")
        text = target.read_text(encoding="utf-8")
        if target.suffix == ".py":
            sites += scan_failopen(text, name)
        elif target.suffix in (".yaml", ".yml"):
            depths.append((name, *depth(yaml.load(text, Loader=StrictLoader))))
        elif target.suffix == ".json":
            depths.append((name, *depth(strictjson(text, 10**6))))
        else:
            raise ValueError(f"{name} is not a python, yaml or json file")
    return sites, depths


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    rows = dict(jsonmatrix(JSONCASES))
    expect("strict refuses duplicates, NaN, Infinity, overflow and depth", all(rows[k]["pyjson strict"] == "reject" for k in ("duplicate key", "NaN", "Infinity", "negative Infinity", "overflowing number", "overflowing negative", "depth 1500 arrays")))
    expect("strict accepts the valid object", rows["valid object"]["pyjson strict"].startswith("accept"))
    expect("the default Python decoder accepts NaN and overflow as non-finite", rows["NaN"]["pyjson default"] == "accept:nonfinite" and rows["overflowing number"]["pyjson default"] == "accept:nonfinite")
    expect("decoders disagree on the duplicate key", len({c for c in rows["duplicate key"].values() if c != "unavailable"}) > 1)
    ymatrix = dict(yamlmatrix(YAMLCASES))
    expect("safe_load accepts a duplicate key and .nan, and the strict loader refuses both", ymatrix["duplicate key"]["yaml safe"].startswith("accept") and ymatrix["dot nan"]["yaml safe"] == "accept:nonfinite" and ymatrix["duplicate key"]["yaml strict"] == "reject" and ymatrix["dot nan"]["yaml strict"] == "reject")
    expect("the strict loader refuses an overflowing float, a python tag and a merge key", ymatrix["overflowing float"]["yaml strict"] == "reject" and ymatrix["python object tag"]["yaml strict"] == "reject" and ymatrix["merge key"]["yaml strict"] == "reject")
    first, second = fuzz(300, 20261213), fuzz(300, 20261213)
    expect("the fuzz run is repeatable", first == second)
    expect("strict accepts nothing the default Python decoder rejects", first["strict accepted but rejected by"]["default python"] == 0)
    guards = guardtest(5000, 20261213)
    expect("the guarded form never allows a non-finite value and agrees with the reference", guards["guard allows non-finite"] == 0 and guards["guard disagreements"] == 0)
    expect("the naive deny form allows NaN and negative infinity", "nan" in guards["naive form allows"] and "-inf" in guards["naive form allows"])
    expect("the scan flags an unguarded comparison", len(scan_failopen("def f(x):\n    return x > 100\n", "t")) == 1)
    expect("the scan skips a guarded comparison", not scan_failopen("import math\ndef f(x):\n    return math.isfinite(x) and x > 100\n", "t"))
    expect("depth counts nesting", depth([[[]]])[0] == 3 and depth(5)[0] == 0 and depth({"a": [1]})[0] == 2)
    print("problems", failed)
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory decoding matrix and fail-open checks.")
    parser.add_argument("--fuzz", type=int, default=1500)
    parser.add_argument("--depth", type=int, default=64)
    parser.add_argument("--files", nargs="+")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not 1 <= args.fuzz <= 20000:
        print("fuzz must be 1 to 20000", file=sys.stderr)
        return 2
    for title, rows in (("JSON texts", jsonmatrix(JSONCASES)), ("YAML texts", yamlmatrix(YAMLCASES))):
        print(title)
        for label, cells in rows:
            odd = " (decoders differ)" if len({c for c in cells.values() if c != "unavailable"}) > 1 else ""
            print(f"{label}: " + "; ".join(f"{k}={v}" for k, v in cells.items()) + odd)
    print("fuzz", fuzz(args.fuzz, 20261213))
    print("guards", guardtest(5000, 20261213))
    if args.files:
        try:
            sites, depths = inspect_files(args.files)
        except (OSError, ValueError, SyntaxError, UnicodeDecodeError, yaml.YAMLError) as err:
            print(f"cannot inspect an input: {err}", file=sys.stderr)
            return 2
        for site in sites:
            print("CANDIDATE comparison without a finiteness test", site)
        for name, level, capped in depths:
            print(f"depth {name}: {level}{' (node cap reached)' if capped else ''}{' over ' + str(args.depth) if level > args.depth else ''}")
        print(f"candidates {len(sites)}; the depth bound of {args.depth} is a proposal and stays unresolved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
