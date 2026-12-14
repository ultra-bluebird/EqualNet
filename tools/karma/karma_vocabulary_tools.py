#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Karma vocabulary tools: lint corpus and parity, name-collision inventory, spectral experiment.

Every list, class, and setting is loaded from policy/karma_vocabulary_v1.aln.
Lint text is ASCII only. Lua and Rego mirrors read generated exports of the same lists.

Run:  python3 tools/karma/karma_vocabulary_tools.py --export policy/generated
      python3 tools/karma/karma_vocabulary_tools.py --check-corpus
      python3 tools/karma/karma_vocabulary_tools.py --diff        (runs Lua and OPA only if installed)
      python3 tools/karma/karma_vocabulary_tools.py --inventory ROOT | --selftest-inventory
      python3 tools/karma/karma_vocabulary_tools.py --spectral
"""
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_SHARD = Path("policy/karma_vocabulary_v1.aln")
WS = re.compile(r"[ \t\n\r\f\v]+")


# ---------- shard loading ----------
def _value(raw):
    raw = raw.strip()
    if raw == "UNRESOLVED":
        return None
    if raw.startswith("["):
        return [_value(x) for x in re.findall(r'"[^"]*"|[^,\s\[\]]+', raw)]
    if raw.startswith('"'):
        return raw[1:-1]
    return float(raw) if re.fullmatch(r"-?[0-9]+\.[0-9]+", raw) else int(raw)


def load_shard(path):
    text = re.sub(r"(?m)#.*$", "", Path(path).read_text(encoding="utf-8"))
    out = {}
    for name in ("lint", "collision", "spectral"):
        m = re.search(rf"\b{name}\s*=\s*\{{(.*?)\}};", text, re.S)
        if not m:
            raise ValueError(f"block missing: {name}")
        out[name] = {k: _value(v) for k, v in re.findall(r"(\w+)\s*=\s*(\[.*?\]|\"[^\"]*\"|[^;]+?)\s*;", m.group(1), re.S)}
    L = out["lint"]
    for k in ("subjects", "verbs", "objects", "forbidden_phrases", "deed_types", "allowed_uses", "forbidden_uses", "effects"):
        if not isinstance(L.get(k), list) or not L[k]:
            raise ValueError(f"lint list missing: {k}")
    return out


# ---------- lint (reference implementation) ----------
def _norm(text):
    return WS.sub(" ", text).strip(" ")


def lint(kind, text, L):
    if not text.isascii():
        return "deny", "malformed"
    n = _norm(text)
    if n == "" or len(n) > L["max_length"]:
        return "deny", "malformed"
    if kind == "statement":
        t = n.lower()
        t = t[:-1] if t.endswith(".") else t
        for p in L["forbidden_phrases"]:
            if p in t:
                return "deny", f"forbidden_phrase:{p}"
        scope = L["scope"]
        for s in L["subjects"]:
            for v in L["verbs"]:
                for o in L["objects"]:
                    if t in (f"{s} {v} {o}", f"{s} {v} {o} {scope}"):
                        return "allow", "ok"
        pre, suf = "the host may read ", " without control"
        if t.startswith(pre) and t.endswith(suf) and len(t) > len(pre) + len(suf):
            if re.fullmatch(r"[a-z0-9_]+", t[len(pre):len(t) - len(suf)]):
                return "allow", "ok"
        return "deny", "not_in_grammar"
    if kind == "field":
        for ns, types in ((L["namespace_deed"], L["deed_types"]), (L["namespace_risk"], L["risk_types"])):
            if n.startswith(ns + "."):
                m = re.fullmatch(r"([a-z][a-z0-9_]*): ([a-z_]+)", n[len(ns) + 1:])
                if not m:
                    return "deny", "malformed"
                ident, ty = m.groups()
                if ns == L["namespace_deed"]:
                    if any(part in ident for part in L["forbidden_identifier_parts"]):
                        return "deny", "forbidden_identifier"
                    if ty in L["numeric_types"]:
                        return "deny", "numeric_type_in_deed_namespace"
                if ty not in types:
                    return "deny", "type_not_allowed_for_namespace"
                return "allow", "ok"
        return "deny", "malformed"
    if kind == "use":
        if not (n.startswith("use ") and n.endswith(";")):
            return "deny", "malformed"
        body = n[4:-1]
        kindname, _, rest = body.partition(" effect ")
        effect, needs = "none", False
        if rest:
            toks = rest.split(" ")
            if len(toks) > 2 or toks[0] not in L["effects"] or (len(toks) == 2 and toks[1] != "needs_host_authority"):
                return "deny", "malformed"
            effect, needs = toks[0], len(toks) == 2
        elif " effect" in body:
            return "deny", "malformed"
        if not re.fullmatch(r"[a-z_]+", kindname):
            return "deny", "malformed"
        if kindname in L["forbidden_uses"]:
            return "deny", f"forbidden_use:{kindname}"
        if kindname not in L["allowed_uses"]:
            return "deny", "use_not_listed"
        if effect in L["effects_needing_authority"] and not needs:
            return "deny", "host_authority_required"
        return "allow", "ok"
    return "deny", "malformed"


# ---------- corpus with expectations derived by construction ----------
def corpus(L):
    c = []
    scopes = ("", " within its own scope")
    for s in L["subjects"]:
        for v in L["verbs"]:
            for o in L["objects"]:
                for sc in scopes:
                    c.append(("statement", f"{s.capitalize()} {v} {o}{sc}.", "allow", "ok"))
    c += [("statement", "The host may read record_ref_7 without control.", "allow", "ok"),
          ("statement", "THE COMPANION   JUDGES a deed", "allow", "ok"),
          ("statement", "The host may read without control.", "deny", "not_in_grammar")]
    for p in L["forbidden_phrases"]:
        for tpl in ("The companion observes a deed to {p}.", "{P} is available.", "Users {p} daily"):
            c.append(("statement", tpl.format(p=p, P=p.upper()), "deny", f"forbidden_phrase:{p}"))
    for text in ("The platform scores a deed.", "The companion observes the host's inner speech.",
                 "Karma is a currency.", "The companion observes a deed within scope.", "Observes a deed."):
        c.append(("statement", text, "deny", "not_in_grammar"))
    c += [("statement", "", "deny", "malformed"), ("statement", "a" * 201, "deny", "malformed"),
          ("statement", "The companion judges a d\u00e9ed.", "deny", "malformed")]
    deed_ok = set(L["deed_types"])
    for ns, okset in ((L["namespace_deed"], deed_ok), (L["namespace_risk"], set(L["risk_types"]))):
        for ty in ("text", "enum", "timestamp", "ref", "scalar_unit_interval", "number", "int", "float", "decimal", "string"):
            if ns == L["namespace_deed"] and ty in L["numeric_types"]:
                exp = ("deny", "numeric_type_in_deed_namespace")
            elif ty in okset:
                exp = ("allow", "ok")
            else:
                exp = ("deny", "type_not_allowed_for_namespace")
            c.append(("field", f"{ns}.note: {ty}", *exp))
    for ident in ("points", "karma_score", "rank_value"):
        c.append(("field", f"{L['namespace_deed']}.{ident}: text", "deny", "forbidden_identifier"))
    c.append(("field", f"{L['namespace_risk']}.score: scalar_unit_interval", "allow", "ok"))
    for text in ("Karma.deed.note: text", "karma.deed.note text", "other.ns.x: text", "karma.deed.1x: text"):
        c.append(("field", text, "deny", "malformed"))
    forms = ("", " effect none", " effect host_body", " effect host_body needs_host_authority",
             " effect host_device needs_host_authority")
    for kind in L["allowed_uses"] + L["forbidden_uses"] + ["frobnicate", "audit_override", "public_display"]:
        for f in forms:
            if kind in L["forbidden_uses"]:
                exp = ("deny", f"forbidden_use:{kind}")
            elif kind not in L["allowed_uses"]:
                exp = ("deny", "use_not_listed")
            elif f in (" effect host_body",):
                exp = ("deny", "host_authority_required")
            else:
                exp = ("allow", "ok")
            c.append(("use", f"use {kind}{f};", *exp))
    for text in ("use ;", "use Score;", "use definition effect fly;", "definition;", "use definition effect;"):
        c.append(("use", text, "deny", "malformed"))
    return c


def check_corpus(cfg):
    cases = corpus(cfg["lint"])
    wrong = [(k, t, e, lint(k, t, cfg["lint"])) for k, t, d, r in cases for e in [(d, r)]
             if lint(k, t, cfg["lint"]) != (d, r)]
    kinds = {k: sum(1 for c in cases if c[0] == k) for k in ("statement", "field", "use")}
    print(f"corpus: {len(cases)} cases {kinds}; forbidden phrases covered: {len(cfg['lint']['forbidden_phrases'])}")
    print(f"python lint vs constructed expectations: {len(cases) - len(wrong)}/{len(cases)} agree")
    for w in wrong[:5]:
        print("  mismatch:", w)
    return cases, not wrong


def export(cfg, outdir):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    L = cfg["lint"]
    (out / "karma_vocabulary_v1.json").write_text(json.dumps({"lint": L}, sort_keys=True, indent=1), encoding="utf-8")
    def lua(v):
        if isinstance(v, list):
            return "{" + ",".join(lua(x) for x in v) + "}"
        return json.dumps(v) if isinstance(v, str) else str(v)
    body = ",\n".join(f"  {k} = {lua(v)}" for k, v in L.items())
    (out / "karma_vocabulary_v1.lua").write_text("return {\n" + body + "\n}\n", encoding="utf-8")
    print("exported", out)


def diff(cfg):
    cases, ok = check_corpus(cfg)
    ref = [f"{d}\t{r}" for d, r in (lint(k, t, cfg["lint"]) for k, t, *_ in cases)]
    with tempfile.TemporaryDirectory() as d:
        export(cfg, d)
        tsv = "\n".join(f"{k}\t{t}" for k, t, *_ in cases) + "\n"
        status = {}
        if shutil.which("lua"):
            r = subprocess.run(["lua", "tools/karma/karma_vocabulary_lint.lua", f"{d}/karma_vocabulary_v1.lua"],
                               input=tsv, capture_output=True, text=True)
            status["lua"] = r.stdout.splitlines() == ref
        else:
            status["lua"] = "not run: lua not installed"
        if shutil.which("opa"):
            payload = json.dumps({"cases": [{"kind": k, "text": t} for k, t, *_ in cases]})
            r = subprocess.run(["opa", "eval", "-I", "-f", "raw", "-d", "policy/karma_vocabulary_lint_v1.rego",
                                "-d", f"{d}/karma_vocabulary_v1.json", "data.pnex.karma_lint.results"],
                               input=payload, capture_output=True, text=True)
            got = [f"{a}\t{b}" for a, b in json.loads(r.stdout)] if r.returncode == 0 else None
            status["rego"] = got == ref
        else:
            status["rego"] = "not run: opa not installed"
    print("parity with python:", status)
    return 0 if ok and all(v is True for v in status.values()) else 1


# ---------- name-collision inventory ----------
def inventory(root, cfg):
    C = cfg["collision"]
    classes = [("risk_scalar", re.compile(C["class_risk"], re.I)), ("ledger_delta", re.compile(C["class_ledger"], re.I)),
               ("deed_observation", re.compile(C["class_deed"], re.I))]
    token = re.compile(r"[A-Za-z0-9_.\-]*karma[A-Za-z0-9_.\-]*", re.I)
    rows = []
    for p in sorted(Path(root).rglob("*")):
        if not p.is_file() or p.suffix not in {".aln", ".rs", ".sol", ".lua", ".py", ".rego", ".md", ".toml", ".json", ".yaml", ".yml", ".csv"}:
            continue
        rel = p.relative_to(root).as_posix()
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for tok in token.findall(line):
                cls = next((n for n, rx in classes if rx.search(tok)), None)
                if cls is None:
                    cls = "definition" if rel in C["definition_paths"] else "ambiguous"
                alias = next((n for o, n in zip(C["alias_old"], C["alias_new"]) if o.lower() in tok.lower()), "")
                rows.append((rel, i, tok, cls, alias))
    return rows


def report_inventory(rows):
    counts = {}
    for r in rows:
        counts[r[3]] = counts.get(r[3], 0) + 1
    print("occurrences by class:", counts or "none")
    for rel, i, tok, cls, alias in rows:
        if cls == "ambiguous" or alias:
            print(f"  {cls}: {rel}:{i} {tok}" + (f"  -> alias {alias}" if alias else ""))
    return counts.get("ambiguous", 0)


def selftest_inventory(cfg):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        for rel, text in (("shards/a.aln", "S = BioKarma_scalar;\n"), ("shards/b.sol", "uint EcoKarma_delta;\n"),
                          ("companion/c.py", "x = karma_deed_note\n"), ("shards/d.rs", "let karma = 1;\n"),
                          ("spec/karma/Karma.md", "Karma is defined here.\n")):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        rows = inventory(root, cfg)
        counts = report_inventory(rows)
        ok = counts == 1 and {r[3] for r in rows} == {"risk_scalar", "ledger_delta", "deed_observation", "ambiguous", "definition"}
        print("inventory classifies every synthetic case:", ok)
        return 0 if ok else 1


# ---------- spectral experiment (simulation only) ----------
def run_spectral(cfg):
    import numpy as np
    S = cfg["spectral"]
    T, seg, hop, b = S["window_s"], S["segment_s"], S["hop_s"], S["bin_s"]
    m = S["mod_depth_percent"] / 100.0
    nb = int(seg / b)
    freqs = np.arange(1, nb // 2 + 1) / seg
    rng = np.random.default_rng(S["seed"])
    starts = np.arange(0, T - seg + 1e-9, hop)

    def make(n, f):
        ts = np.empty(0)
        while len(ts) < n:
            t = rng.uniform(0, T, 4 * n)
            keep = rng.random(4 * n) < (1 + m * np.sin(2 * np.pi * f * t)) / (1 + m)
            ts = np.concatenate([ts, t[keep]])
        return np.sort(ts[:n])

    def binned(ts):
        acc, w = np.zeros(len(freqs)), np.hanning(nb)
        for t0 in starts:
            sel = ts[(ts >= t0) & (ts < t0 + seg)]
            if len(sel):
                x = np.histogram(sel - t0, bins=nb, range=(0, seg))[0].astype(float)
                acc += np.abs(np.fft.rfft((x - x.mean()) * w))[1:nb // 2 + 1] ** 2
        return acc

    def unbinned(ts):
        acc = np.zeros(len(freqs))
        for t0 in starts:
            sel = ts[(ts >= t0) & (ts < t0 + seg)] - t0
            if len(sel):
                acc += np.abs(np.exp(-2j * np.pi * np.outer(freqs, sel)).sum(axis=1)) ** 2 / len(sel)
        return acc

    def js(p, q):
        mm = (p + q) / 2
        f = lambda a: float(np.sum(a[a > 0] * np.log(a[a > 0] / mm[a > 0])))
        return 0.5 * f(p) + 0.5 * f(q)

    def prob(a):
        s = a.sum()
        return a / s if s > 0 else None

    print(f"{'N':>5} {'estimator':>9} {'bias(same)':>11} {'sd(same)':>9} {'sep(diff)':>10} {'sep/bias':>9} {'max JS':>7}")
    worst = 0.0
    for n in S["event_counts"]:
        for name, est in (("binned", binned), ("unbinned", unbinned)):
            same, sep = [], []
            for _ in range(S["reps"]):
                a1, a2, bb = (prob(est(make(n, f))) for f in (S["freq_a"], S["freq_a"], S["freq_b"]))
                if a1 is None or a2 is None or bb is None:
                    continue
                same.append(js(a1, a2))
                sep.append(js(a1, bb))
            worst = max([worst] + same + sep)
            print(f"{n:>5} {name:>9} {np.mean(same):>11.4f} {np.std(same):>9.4f} {np.mean(sep):>10.4f} "
                  f"{np.mean(sep) / max(np.mean(same), 1e-12):>9.2f} {max(same + sep):>7.3f}")
    print(f"largest JS value observed {worst:.4f}; bound ln2 = {math.log(2):.4f}")
    return 0 if worst <= math.log(2) + 1e-9 else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", default=str(DEFAULT_SHARD))
    ap.add_argument("--export")
    ap.add_argument("--check-corpus", action="store_true")
    ap.add_argument("--diff", action="store_true")
    ap.add_argument("--inventory")
    ap.add_argument("--selftest-inventory", action="store_true")
    ap.add_argument("--spectral", action="store_true")
    a = ap.parse_args(argv)
    try:
        cfg = load_shard(a.shard)
    except (OSError, ValueError) as e:
        print("REFUSED:", e, file=sys.stderr)
        return 2
    rc = 0
    if a.export:
        export(cfg, a.export)
    if a.check_corpus:
        rc |= 0 if check_corpus(cfg)[1] else 1
    if a.diff:
        rc |= diff(cfg)
    if a.inventory:
        rc |= 1 if report_inventory(inventory(a.inventory, cfg)) else 0
    if a.selftest_inventory:
        rc |= selftest_inventory(cfg)
    if a.spectral:
        rc |= run_spectral(cfg)
    return rc


if __name__ == "__main__":
    sys.exit(main())
