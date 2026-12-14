"""Advisory grammar checker: LL(1) test, LR(0) automaton, SLR(1) conflicts and a bounded derivation count.

Design proposal. The project's real grammar file was not available, so the self-test uses small grammars with
known results. The file format assumed is plain BNF: <name> ::= alternatives separated by |, terminals in single or
double quotes or as bare words, and the empty alternative written as epsilon, the character for it, or an empty
quoted string. Lines starting with # or // are comments, and a line starting with | continues the previous rule.
Other BNF dialects are not read and must be converted.
What the tables prove. If the SLR(1) table has no conflict the grammar is SLR(1), hence LR(1), and an LR(k) grammar is
unambiguous at every length, not just the lengths searched. A conflict does not prove ambiguity, and a grammar that
is not LL(1) can still be SLR(1). The bounded search counts leftmost derivations of every sentence up to a length,
merging identical sentential forms, and is only evidence about the lengths it covers. A grammar with a cycle such as
A -> A never finishes and is reported as incomplete.
Direction. More conflicts means less deterministic. More derivations of one sentence means more ambiguity.

Usage:
  python grammarcheck.py [--grammar PATH] [--maxlen N] [--selftest]
Exit codes: 0 success, 1 a conflict was found or a self-test failed, 2 a usage or input error.
"""
import argparse
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

START = "<$start>"
END = "$"
EMPTY = {"\u03b5", "epsilon", "eps", '""', "''"}
TOKEN = re.compile(r'<[^<>\s]+>|"[^"]*"|\'[^\']*\'|::=|\||\S+')
NAME = re.compile(r"<[^<>\s]+>")
MAXBYTES = 200_000
MAXLEN = 14


class GrammarError(ValueError):
    pass


def parse_bnf(source: str) -> list:
    if not isinstance(source, str) or len(source) > MAXBYTES:
        raise GrammarError("the grammar must be text of at most 200,000 characters")
    entries = []
    current = None
    for raw in source.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        if "::=" in line and not line.startswith("|"):
            head, _, rest = line.partition("::=")
            if not NAME.fullmatch(head.strip()):
                raise GrammarError(f"bad left side {head.strip()!r}")
            current = [head.strip(), TOKEN.findall(rest)]
            entries.append(current)
        elif current is not None:
            current[1].extend(TOKEN.findall(line))
        else:
            raise GrammarError("text before the first rule")
    rules = []
    for lhs, tokens in entries:
        alt = []
        for token in tokens + ["|"]:
            if token == "|":
                rules.append((lhs, tuple(alt)))
                alt = []
            elif token not in EMPTY:
                alt.append(token)
    if not rules:
        raise GrammarError("no rules")
    return rules


class Grammar:
    def __init__(self, rules: list) -> None:
        self.start = rules[0][0]
        self.rules = [(START, (self.start,))] + list(rules)
        self.nts = {lhs for lhs, _ in self.rules}
        for _, rhs in rules:
            for symbol in rhs:
                if NAME.fullmatch(symbol) and symbol not in self.nts:
                    raise GrammarError(f"{symbol} is used but never defined")
        self.byleft = defaultdict(list)
        for index, (lhs, _) in enumerate(self.rules):
            self.byleft[lhs].append(index)
        self.minlen = self._minlen()
        self.nullable = {n for n in self.nts if self.minlen[n] == 0}
        self.first = self._first()
        self.follow = self._follow()

    def isnt(self, symbol: str) -> bool:
        return symbol in self.nts

    def _minlen(self) -> dict:
        ml = {n: math.inf for n in self.nts}
        changed = True
        while changed:
            changed = False
            for lhs, rhs in self.rules:
                total = sum(ml[s] if s in self.nts else 1 for s in rhs)
                if total < ml[lhs]:
                    ml[lhs], changed = total, True
        return ml

    def firstseq(self, seq, first=None) -> tuple:
        first = self.first if first is None else first
        out = set()
        for symbol in seq:
            if symbol in self.nts:
                out |= first[symbol]
                if symbol not in self.nullable:
                    return out, False
            else:
                out.add(symbol)
                return out, False
        return out, True

    def _first(self) -> dict:
        first = {n: set() for n in self.nts}
        changed = True
        while changed:
            changed = False
            for lhs, rhs in self.rules:
                add, _ = self.firstseq(rhs, first)
                if not add <= first[lhs]:
                    first[lhs] |= add
                    changed = True
        return first

    def _follow(self) -> dict:
        follow = {n: set() for n in self.nts}
        follow[START].add(END)
        changed = True
        while changed:
            changed = False
            for lhs, rhs in self.rules:
                for i, symbol in enumerate(rhs):
                    if symbol not in self.nts:
                        continue
                    add, nullable = self.firstseq(rhs[i + 1:])
                    if nullable:
                        add = add | follow[lhs]
                    if not add <= follow[symbol]:
                        follow[symbol] |= add
                        changed = True
        return follow

    def ll1_conflicts(self) -> list:
        found = []
        for nt in sorted(self.nts - {START}):
            seen = {}
            for index in self.byleft[nt]:
                rhs = self.rules[index][1]
                predict, nullable = self.firstseq(rhs)
                if nullable:
                    predict = predict | self.follow[nt]
                for terminal in predict:
                    if terminal in seen and seen[terminal] != index:
                        found.append((nt, terminal))
                    seen.setdefault(terminal, index)
        return sorted(set(found))

    def automaton(self) -> tuple:
        def closure(items):
            items, stack = set(items), list(items)
            while stack:
                r, d = stack.pop()
                rhs = self.rules[r][1]
                if d < len(rhs) and rhs[d] in self.nts:
                    for new in self.byleft[rhs[d]]:
                        if (new, 0) not in items:
                            items.add((new, 0))
                            stack.append((new, 0))
            return frozenset(items)

        states = [closure({(0, 0)})]
        index = {states[0]: 0}
        trans = {}
        i = 0
        while i < len(states):
            moves = defaultdict(set)
            for r, d in states[i]:
                rhs = self.rules[r][1]
                if d < len(rhs):
                    moves[rhs[d]].add((r, d + 1))
            for symbol in sorted(moves):
                target = closure(moves[symbol])
                if target not in index:
                    index[target] = len(states)
                    states.append(target)
                trans[(i, symbol)] = index[target]
            i += 1
        return states, trans

    def slr_conflicts(self) -> dict:
        states, trans = self.automaton()
        actions = defaultdict(set)
        for i, state in enumerate(states):
            for r, d in state:
                lhs, rhs = self.rules[r]
                if d < len(rhs):
                    if rhs[d] not in self.nts:
                        actions[(i, rhs[d])].add(("shift", trans[(i, rhs[d])]))
                elif r == 0:
                    actions[(i, END)].add(("accept",))
                else:
                    for terminal in self.follow[lhs]:
                        actions[(i, terminal)].add(("reduce", r))
        conflicts = []
        for (i, terminal), acts in sorted(actions.items()):
            if len(acts) > 1:
                kinds = sorted({a[0] for a in acts})
                conflicts.append((i, terminal, "shift/reduce" if "shift" in kinds else "reduce/reduce"))
        return {"states": len(states), "conflicts": conflicts}

    def derivations(self, maxlen: int, maxforms: int = 1_000_000) -> dict:
        if not 1 <= maxlen <= MAXLEN:
            raise GrammarError(f"maxlen must be between 1 and {MAXLEN}")

        def cost(form):
            return sum(self.minlen[s] if s in self.nts else 1 for s in form)

        layer = {(self.start,): 1}
        finished = defaultdict(int)
        processed = 0
        for _ in range(8 * maxlen + 60):
            if not layer:
                break
            following = defaultdict(int)
            for form, count in layer.items():
                processed += 1
                if processed > maxforms:
                    return self._summary(finished, False)
                at = next((i for i, s in enumerate(form) if s in self.nts), None)
                if at is None:
                    finished[form] += count
                    continue
                for index in self.byleft[form[at]]:
                    new = form[:at] + self.rules[index][1] + form[at + 1:]
                    if cost(new) <= maxlen:
                        following[new] += count
            layer = following
        return self._summary(finished, not layer)

    @staticmethod
    def _summary(finished: dict, complete: bool) -> dict:
        ambiguous = sorted((s for s, c in finished.items() if c > 1), key=lambda s: (len(s), s))
        return {"sentences": len(finished), "max_derivations": max(finished.values(), default=0), "ambiguous": ambiguous[:5], "complete": complete}


def analyze(source: str, maxlen: int) -> dict:
    grammar = Grammar(parse_bnf(source))
    return {"ll1": grammar.ll1_conflicts(), "slr": grammar.slr_conflicts(), "search": grammar.derivations(maxlen), "unproductive": sorted(n for n in grammar.nts if grammar.minlen[n] == math.inf)}


G1 = '<S> ::= <C> <C>\n<C> ::= "c" <C> | "d"\n'
G2 = '# expressions\n<E> ::= <E> "+" <T> | <T>\n<T> ::= <T> "*" <F> | <F>\n<F> ::= "(" <E> ")" | "id"\n'
G3 = '<E> ::= <E> "+" <E> | "id"\n'
G4 = '<S> ::= "if" <B> "then" <S>\n  | "if" <B> "then" <S> "else" <S>\n  | "a"\n<B> ::= "b"\n'
G5 = '<A> ::= "a" <B>\n<B> ::= "b" | epsilon\n'
G6 = '<A> ::= <A> | "a"\n'


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    one = analyze(G1, 5)
    expect("the two-C grammar has 7 LR(0) states, no SLR(1) conflict and is LL(1)", one["slr"]["states"] == 7 and not one["slr"]["conflicts"] and not one["ll1"])
    expect("it has 10 sentences of up to 5 tokens, each with one derivation, and the search finished", one["search"]["sentences"] == 10 and one["search"]["max_derivations"] == 1 and one["search"]["complete"])
    two = analyze(G2, 7)
    expect("the expression grammar has 12 LR(0) states and no SLR(1) conflict", two["slr"]["states"] == 12 and not two["slr"]["conflicts"])
    expect("the expression grammar is not LL(1) as written but has no ambiguity up to 7 tokens", bool(two["ll1"]) and not two["search"]["ambiguous"] and two["search"]["complete"])
    three = analyze(G3, 5)
    expect("the ambiguous sum grammar has an SLR(1) shift/reduce conflict", any(c[2] == "shift/reduce" for c in three["slr"]["conflicts"]))
    expect("its sentence of 5 tokens has two leftmost derivations", three["search"]["max_derivations"] == 2 and three["search"]["ambiguous"] == [("\"id\"", "\"+\"", "\"id\"", "\"+\"", "\"id\"")])
    four = analyze(G4, 9)
    expect("the dangling else gives a conflict and a sentence with two derivations", bool(four["slr"]["conflicts"]) and four["search"]["max_derivations"] == 2)
    five = analyze(G5, 4)
    expect("an epsilon alternative is read and the grammar is LL(1) and SLR(1)", not five["ll1"] and not five["slr"]["conflicts"] and five["search"]["sentences"] == 2)
    six = analyze(G6, 3)
    expect("a cycle is reported as an incomplete search", not six["search"]["complete"])
    expect("a conflict-free SLR(1) result reports no conflicts, so the grammar is unambiguous at every length", not one["slr"]["conflicts"] and not two["slr"]["conflicts"])
    expect("malformed grammars are refused", all(_raises(lambda s=s: analyze(s, 3)) for s in ("", "text before a rule", "<A> ::= <B>\n", "A ::= x\n", "x" * 300000)))
    expect("an undefined symbol and a bad left side are refused", _raises(lambda: analyze("<A> ::= <B>\n", 3)) and _raises(lambda: analyze("A ::= x\n", 3)) and _raises(lambda: analyze("", 3)))
    expect("an out-of-range length is refused", _raises(lambda: analyze(G1, 0)) and _raises(lambda: analyze(G1, 99)))
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory grammar checker.")
    parser.add_argument("--grammar")
    parser.add_argument("--maxlen", type=int, default=9)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.grammar:
        parser.print_help()
        return 2
    try:
        path = Path(args.grammar)
        if path.stat().st_size > MAXBYTES:
            raise GrammarError("the file is too large")
        result = analyze(path.read_text(encoding="utf-8"), args.maxlen)
    except (OSError, UnicodeDecodeError, ValueError) as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    print(f"LL(1) conflicts: {result['ll1'] or 'none'}")
    print(f"LR(0) states: {result['slr']['states']}; SLR(1) conflicts: {result['slr']['conflicts'] or 'none'}")
    search = result["search"]
    print(f"sentences up to {args.maxlen} tokens: {search['sentences']}; most derivations of one sentence: {search['max_derivations']}; search complete: {search['complete']}")
    if search["ambiguous"]:
        print("sentences with more than one leftmost derivation: " + "; ".join(" ".join(s) for s in search["ambiguous"]))
    if result["unproductive"]:
        print(f"unproductive symbols: {result['unproductive']}")
    return 1 if result["slr"]["conflicts"] else 0


if __name__ == "__main__":
    sys.exit(main())
