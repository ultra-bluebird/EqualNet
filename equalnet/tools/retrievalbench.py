"""Advisory retrieval benchmark harness: BM25 baseline, recall at k, reciprocal rank and citation correctness.

Design proposal. A harness and smoke test. It runs no chat agent. The shipped queries were written by the harness author, so
scores on them are a development check and not an independent benchmark, which needs queries from other authors and gold labels
judged by two annotators whose agreement is reported (gold_agreement).
Two corpora. Queries with a span are scored against the paragraphs of a text file (blank-line separated, at least 40 characters),
and the gold passages are all that contain the span. Queries with a relevant list are scored against the entries of a YAML
corpus, and the gold is the listed entry ids. A relevant id that is not in the corpus is reported and left out, never guessed,
and a query with no valid gold is dropped and listed.
Metrics, all higher is better. Recall at k is the share of queries with a gold item in the first k results. MRR is the mean
reciprocal rank of the first gold item. Citation correct at 1 is the share whose first result is gold. The random baseline
shows the floor, and the oracle shows the ceiling. Queries share words with their targets, which flatters lexical retrieval.

Usage:
  python retrievalbench.py [--queries PATH] [--corpus TEXTPATH] [--entries YAMLPATH] [--selftest]
Exit codes: 0 success, 1 a self-test failed, 2 a usage or input error, or nothing could be scored.
"""
import argparse
import math
import random
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

from agreement import kappa

STOP = set("a an and are as at be by for from how in is it of on or that the this to was what when which who with does do did".split())
MAXBYTES = 3_000_000
KS = (1, 3, 5, 10)
ROOT = Path(__file__).resolve().parent.parent
DEFAULTQUERIES = ROOT / "examples" / "retrievalqueries.yaml"
DEFAULTENTRIES = ROOT / "examples" / "coveragecorpus.yaml"
ENTRYFIELDS = ("label", "kind", "existencestatus", "selfdescription", "needs", "context", "communication", "embodiment")
QUERYKEYS = {"id", "query", "span", "relevant"}


def tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP]


def norm(text):
    return " ".join(text.lower().split())


def split_passages(text, minlen=40):
    out = []
    for part in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        flat = " ".join(part.split())
        if len(flat) >= minlen:
            out.append((f"p{len(out):04d}", flat))
    return out


def entry_text(entry):
    parts = []
    for field in ENTRYFIELDS:
        value = entry.get(field)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(v for v in value if isinstance(v, str))
    return " ".join(parts)


def entries_to_passages(entries):
    if not isinstance(entries, list) or not entries or not all(isinstance(e, dict) and isinstance(e.get("entryid"), str) for e in entries):
        raise ValueError("an entries corpus is a non-empty list of mappings with an entryid")
    ids = [e["entryid"] for e in entries]
    if len(set(ids)) != len(ids):
        raise ValueError("entry ids must be unique")
    return [(e["entryid"], entry_text(e)) for e in entries]


class BM25:
    def __init__(self, passages, k1=1.5, b=0.75):
        self.ids = [pid for pid, _ in passages]
        self.docs = [Counter(tokens(t)) for _, t in passages]
        self.len = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.len) / max(1, len(self.len))
        self.k1, self.b = k1, b
        df = Counter(w for d in self.docs for w in d)
        n = len(self.docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def rank(self, query, k=10):
        q = tokens(query)
        scores = []
        for i, d in enumerate(self.docs):
            s = 0.0
            for w in q:
                f = d.get(w, 0)
                if f:
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            scores.append((-s, self.ids[i]))
        scores.sort()
        return [pid for _, pid in scores[:k]]


def gold_for(passages, span):
    return {pid for pid, t in passages if norm(span) in norm(t)}


def evaluate(rankings, golds):
    n = len(golds)
    out = {f"recall@{k}": sum(bool(set(r[:k]) & g) for r, g in zip(rankings, golds)) / n for k in KS}
    out["mrr"] = sum(next((1 / (i + 1) for i, p in enumerate(r) if p in g), 0.0) for r, g in zip(rankings, golds)) / n
    out["citation_correct@1"] = sum(bool(r[:1] and r[0] in g) for r, g in zip(rankings, golds)) / n
    return out


def gold_agreement(gold_a, gold_b, passage_ids):
    queries = sorted(set(gold_a) | set(gold_b))
    a = [int(p in gold_a.get(q, set())) for q in queries for p in passage_ids]
    b = [int(p in gold_b.get(q, set())) for q in queries for p in passage_ids]
    return kappa(a, b, [0, 1])


def validate_queries(queries):
    if not isinstance(queries, list) or not queries:
        raise ValueError("the queries file is a non-empty list")
    seen = set()
    for q in queries:
        if not isinstance(q, dict) or set(q) - QUERYKEYS:
            raise ValueError(f"a query is a mapping with only these keys: {sorted(QUERYKEYS)}")
        if not isinstance(q.get("id"), str) or not q["id"] or q["id"] in seen:
            raise ValueError("every query needs a unique text id")
        seen.add(q["id"])
        if not isinstance(q.get("query"), str) or not q["query"].strip():
            raise ValueError(f"{q['id']}: the query text is empty")
        has_span, has_rel = "span" in q, "relevant" in q
        if has_span == has_rel:
            raise ValueError(f"{q['id']}: give exactly one of span and relevant")
        if has_span and not (isinstance(q["span"], str) and q["span"].strip()):
            raise ValueError(f"{q['id']}: the span is empty")
        if has_rel and not (isinstance(q["relevant"], list) and q["relevant"] and all(isinstance(r, str) and r for r in q["relevant"])):
            raise ValueError(f"{q['id']}: relevant is a non-empty list of entry ids")
    return queries


def baselines(passages, usable, golds, seed):
    bm = BM25(passages)
    rng = random.Random(seed)
    ids = [p for p, _ in passages]
    pool = min(10, len(ids))
    return {"bm25": evaluate([bm.rank(q["query"]) for q in usable], golds),
            "random": evaluate([rng.sample(ids, pool) for _ in usable], golds),
            "oracle": evaluate([sorted(g) + [i for i in ids if i not in g][:10] for g in golds], golds)}


def run_passages(text, queries, seed=20261213):
    passages = split_passages(text)
    if len(passages) < 5:
        raise ValueError("the corpus has fewer than five passages")
    usable, golds = [], []
    for q in queries:
        g = gold_for(passages, q["span"])
        if g:
            usable.append(q)
            golds.append(g)
    if not usable:
        raise ValueError("no query has a gold passage in this corpus")
    return {"corpus": "passages", "items": len(passages), "queries": len(usable), "dropped": [q["id"] for q in queries if q not in usable], "unknown": {}, **baselines(passages, usable, golds, seed)}


run = run_passages


def run_entries(entries, queries, seed=20261213):
    passages = entries_to_passages(entries)
    ids = {p for p, _ in passages}
    if len(passages) < 5:
        raise ValueError("the corpus has fewer than five entries")
    usable, golds, unknown = [], [], {}
    for q in queries:
        missing = sorted(set(q["relevant"]) - ids)
        if missing:
            unknown[q["id"]] = missing
        valid = set(q["relevant"]) & ids
        if valid:
            usable.append(q)
            golds.append(valid)
    if not usable:
        raise ValueError("no query has a relevant entry in this corpus")
    return {"corpus": "entries", "items": len(passages), "queries": len(usable), "dropped": [q["id"] for q in queries if q not in usable], "unknown": unknown, **baselines(passages, usable, golds, seed)}


def read(path):
    p = Path(path)
    if p.stat().st_size > MAXBYTES:
        raise ValueError(f"{path} is too large")
    return p.read_text(encoding="utf-8", errors="replace")


def show(result):
    print(f"{result['corpus']}: {result['items']} items, {result['queries']} scored queries, dropped {result['dropped'] or 'none'}")
    for q, ids in result["unknown"].items():
        print(f"  {q}: relevant ids not in the corpus: {', '.join(ids)}")
    for name in ("bm25", "random", "oracle"):
        print(name + " | " + " | ".join(f"{k} {v:.3f}" for k, v in result[name].items()))


def selftest():
    failed = 0

    def expect(label, ok, detail=""):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    words = ["coolant", "oxygen", "nitrogen", "fuel", "ballast", "cabin", "bilge", "scrubber", "heater", "pump", "vent", "intake"]
    text = "\n\n".join(f"Valve code Q{i} controls the {w} line and is reviewed every {i + 3} days by the station crew." for i, w in enumerate(words))
    queries = [{"id": f"s{i}", "query": f"Which line does valve code Q{i} control?", "span": f"Valve code Q{i} controls the"} for i in range(12)]
    r = run_passages(text, queries)
    expect("the oracle scores 1 on every metric", all(v == 1.0 for v in r["oracle"].values()))
    expect("BM25 finds the passage at rank 1 for distinctive queries", r["bm25"]["recall@1"] >= 0.9 and r["bm25"]["mrr"] >= 0.9)
    expect("the random baseline is far below BM25", r["random"]["recall@1"] < 0.4 and r["random"]["recall@10"] < 1.0)
    expect("metrics rise with k", r["bm25"]["recall@1"] <= r["bm25"]["recall@3"] <= r["bm25"]["recall@5"] <= r["bm25"]["recall@10"])
    expect("a query whose span is not in the corpus is dropped and listed", run_passages(text, queries + [{"id": "x", "query": "none", "span": "absent phrase"}])["dropped"] == ["x"])
    p = split_passages("short\n\n" + "x" * 50 + "\r\n\r\n" + "y" * 60)
    expect("short blocks are skipped and Windows line endings are handled", [t[:1] for _, t in p] == ["x", "y"])
    expect("two identical annotators agree fully and a different gold set lowers kappa", gold_agreement({"q": {"p1"}}, {"q": {"p1"}}, ["p1", "p2", "p3", "p4"]) == 1.0 and gold_agreement({"q": {"p1"}}, {"q": {"p2"}}, ["p1", "p2", "p3", "p4"]) < 0.5)
    entries = [{"entryid": "honeybee", "kind": "species", "label": "Western honeybee", "needs": ["forage", "nesting cavity"], "communication": ["waggle dance", "pheromones"]},
               {"entryid": "bat", "kind": "species", "label": "Little brown bat", "communication": ["echolocation"], "needs": ["roost"]},
               {"entryid": "kelpforest", "kind": "ecosystem", "label": "Kelp forest", "needs": ["light", "cold water"]},
               {"entryid": "seaturtle", "kind": "species", "label": "Green sea turtle", "needs": ["nesting beach", "seagrass"]},
               {"entryid": "stellersseacow", "kind": "species", "label": "Steller's sea cow", "existencestatus": "extinct"},
               {"entryid": "reefswimmer", "kind": "individual", "label": "Reef swimmer", "existencestatus": "hypothetical"}]
    eq = [{"id": "e1", "query": "echolocation", "relevant": ["bat"]}, {"id": "e2", "query": "extinct species", "relevant": ["stellersseacow", "ghostentry"]},
          {"id": "e3", "query": "what needs light", "relevant": ["kelpforest"]}, {"id": "e4", "query": "nesting needs", "relevant": ["honeybee", "seaturtle"]}, {"id": "e5", "query": "anything", "relevant": ["missing"]}]
    re_ = run_entries(entries, eq)
    expect("entry queries are scored, an unknown relevant id is reported and left out, and a query with no valid gold is dropped", re_["unknown"] == {"e2": ["ghostentry"], "e5": ["missing"]} and re_["dropped"] == ["e5"] and re_["queries"] == 4)
    expect("BM25 finds the entries and the oracle scores 1", re_["bm25"]["recall@3"] >= 0.75 and all(v == 1.0 for v in re_["oracle"].values()))
    bad = [[], "text", [{"id": "a", "query": "q"}], [{"id": "a", "query": "q", "span": "s", "relevant": ["x"]}], [{"id": "a", "query": "q", "spam": "s"}], [{"id": "a", "query": "q", "span": "s"}, {"id": "a", "query": "q", "span": "s"}], [{"id": "a", "query": " ", "span": "s"}], [{"id": "a", "query": "q", "relevant": []}]]
    expect("malformed query files are refused", all(_raises(lambda b=b: validate_queries(b)) for b in bad))
    expect("malformed corpora are refused", all(_raises(c) for c in (lambda: run_passages("tiny", queries), lambda: run_entries([], eq), lambda: run_entries([{"entryid": "a"}, {"entryid": "a"}], eq), lambda: run_entries(entries[:3], eq))))
    if DEFAULTQUERIES.exists():
        shipped = validate_queries(yaml.safe_load(read(DEFAULTQUERIES)))
        expect("the shipped queries file is valid, with 14 entry queries and 16 passage queries and unique ids", len(shipped) == 30 and sum("relevant" in q for q in shipped) == 14 and sum("span" in q for q in shipped) == 16)
    print("problems", failed)
    return 1 if failed else 0


def _raises(call):
    try:
        call()
    except ValueError:
        return True
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description="Advisory retrieval benchmark harness.")
    parser.add_argument("--queries", default=str(DEFAULTQUERIES))
    parser.add_argument("--corpus")
    parser.add_argument("--entries")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    try:
        queries = validate_queries(yaml.safe_load(read(args.queries)))
        span_q = [q for q in queries if "span" in q]
        rel_q = [q for q in queries if "relevant" in q]
        scored = 0
        if span_q:
            if args.corpus:
                show(run_passages(read(args.corpus), span_q))
                scored += 1
            else:
                print(f"{len(span_q)} passage queries not scored: no --corpus text file given")
        if rel_q:
            path = Path(args.entries) if args.entries else DEFAULTENTRIES
            if path.exists():
                show(run_entries(yaml.safe_load(read(path)), rel_q))
                scored += 1
            elif args.entries:
                raise ValueError(f"the entries corpus {path} does not exist")
            else:
                print(f"{len(rel_q)} entry queries not scored: the coverage corpus {path} does not exist")
    except (OSError, ValueError, yaml.YAMLError, KeyError, TypeError) as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    return 0 if scored else 2


if __name__ == "__main__":
    sys.exit(main())
