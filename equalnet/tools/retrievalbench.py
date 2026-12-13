import math
import re
import sys
from pathlib import Path

import yaml

FIELDS = ("kind", "existencestatus", "selfdescription", "needs", "context", "communication",
          "embodiment", "relations", "claims", "privacyclass", "unresolved")


def aslist(value):
    return value if isinstance(value, list) else [value]


def plaintext(entry):
    parts = [entry["label"] + " is a " + entry["kind"] + " entry with existence status " + entry["existencestatus"] + "."]
    if "selfdescription" in entry:
        parts.append("Self description: " + entry["selfdescription"] + ".")
    if "needs" in entry:
        parts.append("Needs: " + ", ".join(entry["needs"]) + ".")
    if "context" in entry:
        parts.append("Context: " + entry["context"] + ".")
    if "communication" in entry:
        parts.append("Communicates by: " + ", ".join(entry["communication"]) + ".")
    if "embodiment" in entry:
        parts.append("Embodiment: " + entry["embodiment"] + ".")
    for rel in entry.get("relations", []):
        parts.append("Relation " + rel["relation"] + " " + rel["target"] + ".")
    for claim in entry.get("claims", []):
        parts.append("Claim of class " + claim["claimclass"] + ": " + claim["text"] + ".")
    if "unresolved" in entry:
        parts.append("Unresolved: " + "; ".join(entry["unresolved"]) + ".")
    return " ".join(parts)


def typedtext(entry):
    parts = ["entryid " + entry["entryid"]]
    for key in FIELDS:
        if key not in entry:
            continue
        value = entry[key]
        if key == "relations":
            value = [r["relation"] + " " + r["target"] for r in value]
        elif key == "claims":
            value = [c["claimclass"] + " " + c["text"] for c in value]
        elif isinstance(value, dict):
            value = [str(k) + " " + str(v) for k, v in value.items()]
        parts.append(key + " " + " ".join(str(v) for v in aslist(value)))
    return " ".join(parts)


def tokenize(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def buildindex(docs):
    count = len(docs)
    freq = {}
    for tokens in docs.values():
        for token in set(tokens):
            freq[token] = freq.get(token, 0) + 1
    idf = {t: math.log((1 + count) / (1 + n)) + 1.0 for t, n in freq.items()}
    vectors = {}
    for key, tokens in docs.items():
        weights = {}
        for token in tokens:
            weights[token] = weights.get(token, 0.0) + idf[token]
        norm = math.sqrt(sum(w * w for w in weights.values())) or 1.0
        vectors[key] = {t: w / norm for t, w in weights.items()}
    return idf, vectors


def rank(query, idf, vectors):
    weights = {}
    for token in tokenize(query):
        if token in idf:
            weights[token] = weights.get(token, 0.0) + idf[token]
    norm = math.sqrt(sum(w * w for w in weights.values())) or 1.0
    scored = []
    for key, vec in vectors.items():
        score = sum(w / norm * vec.get(t, 0.0) for t, w in weights.items())
        scored.append((-score, key))
    scored.sort()
    return [key for _, key in scored]


def evaluate(texts, queries, ks=(3, 5)):
    docs = {key: tokenize(text) for key, text in texts.items()}
    idf, vectors = buildindex(docs)
    recall = {k: 0.0 for k in ks}
    rr = 0.0
    for item in queries:
        ranked = rank(item["query"], idf, vectors)
        relevant = set(item["relevant"])
        for k in ks:
            recall[k] += len(relevant & set(ranked[:k])) / len(relevant)
        first = next((i + 1 for i, key in enumerate(ranked) if key in relevant), None)
        rr += 1.0 / first if first else 0.0
    count = len(queries)
    cost = sum(len(text.split()) for text in texts.values()) / len(texts)
    return {"recall": {k: recall[k] / count for k in ks}, "mrr": rr / count, "tokens": cost}


def syllables(word):
    groups = re.findall(r"[aeiouy]+", word.lower())
    count = len(groups)
    if word.lower().endswith("e") and count > 1:
        count -= 1
    return max(count, 1)


def readability(text):
    words = re.findall(r"[A-Za-z]+", text)
    sentences = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    if not words or not sentences:
        return {"fleschease": 0.0, "wordspersentence": 0.0, "longsentences": 0, "symbolhazards": 0, "capsterms": 0}
    syl = sum(syllables(w) for w in words)
    ease = 206.835 - 1.015 * (len(words) / len(sentences)) - 84.6 * (syl / len(words))
    longs = sum(1 for s in sentences if len(s.split()) > 25)
    symbols = sum(1 for ch in text if ord(ch) > 127)
    caps = sum(1 for w in re.findall(r"\b[A-Z]{2,}\b", text))
    return {"fleschease": ease, "wordspersentence": len(words) / len(sentences),
            "longsentences": longs, "symbolhazards": symbols, "capsterms": caps}


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for t in range(i, j + 1):
            out[order[t]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return out


def spearman(x, y):
    if len(x) != len(y) or len(x) < 3:
        raise ValueError("need equal lengths of at least 3")
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else 0.0


def wilson(correct, total, z=1.96):
    if total <= 0 or correct < 0 or correct > total:
        raise ValueError("invalid counts")
    p = correct / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return centre - half, centre + half


def comprehension(responses):
    table = {}
    for item in responses:
        row = table.setdefault(item["form"], [0, 0])
        row[0] += bool(item["correct"])
        row[1] += 1
    return {form: (c, n, wilson(c, n)) for form, (c, n) in table.items()}


def selftest():
    failures = 0
    checks = [
        ("spearman worked example", abs(spearman([1, 2, 3, 4, 5], [2, 1, 4, 3, 5]) - 0.8) < 1e-12),
        ("wilson 8 of 10 lower", abs(wilson(8, 10)[0] - 0.4902) < 5e-4),
        ("wilson 8 of 10 upper", abs(wilson(8, 10)[1] - 0.9433) < 5e-4),
        ("syllable floor", syllables("the") == 1),
    ]
    for name, ok in checks:
        failures += not ok
        print(("pass " if ok else "FAIL ") + name)
    return failures


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    corpus = yaml.safe_load((root / "examples" / "coveragecorpus.yaml").read_text(encoding="utf-8"))
    queries = yaml.safe_load((root / "examples" / "retrievalqueries.yaml").read_text(encoding="utf-8"))
    ids = {e["entryid"] for e in corpus}
    problems = selftest()
    for item in queries:
        if not set(item["relevant"]) <= ids:
            problems += 1
            print("FAIL unknown relevant id in query", item["query"])
    plain = {e["entryid"]: plaintext(e) for e in corpus}
    typed = {e["entryid"]: typedtext(e) for e in corpus}
    dual = {key: plain[key] + " " + typed[key] for key in plain}
    print("condition recall@3 recall@5 mrr meantokens")
    for name, texts in (("plain", plain), ("typed", typed), ("dual", dual)):
        res = evaluate(texts, queries)
        print(name, round(res["recall"][3], 3), round(res["recall"][5], 3), round(res["mrr"], 3), round(res["tokens"], 1))
    stats = [readability(t) for t in plain.values()]
    ease = [s["fleschease"] for s in stats]
    print("plain text flesch ease min", round(min(ease), 1), "mean", round(sum(ease) / len(ease), 1), "max", round(max(ease), 1))
    print("long sentences", sum(s["longsentences"] for s in stats), "symbol hazards", sum(s["symbolhazards"] for s in stats), "caps terms", sum(s["capsterms"] for s in stats))
    print("problems", problems)
    sys.exit(1 if problems else 0)


main()
