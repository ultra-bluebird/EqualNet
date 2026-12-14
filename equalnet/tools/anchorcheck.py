"""Advisory validators for bech32 anchors and digest commitments.

Design proposal. Output is advisory only. A well-formed anchor or digest shows only that a string has a
valid form. It is never identity, consent, authority or proof of authenticity, and attribution stays
credit only. The checker holds no list of authorised anchors: any anchor compared against is supplied by
the caller, and it does not decide which spelling is the right one.

Checks
  anchor       lowercase bech32 (checksum constant 1) with the stated prefix; the data part length is
               noted when it differs from the 38 characters of an ordinary 20-byte account address.
  commitment   64 lowercase hex digits, or the cc256 prefix followed by exactly 64 lowercase hex digits.
  near miss    Levenshtein distance of 1 or 2 from a supplied known anchor, reported as advisory.

Usage:
  python anchorcheck.py [--prefix PREFIX] [--known ANCHOR] [--known ANCHOR] VALUE [VALUE ...]
  python anchorcheck.py --selftest
Exit codes: 0 every value well formed with no near miss, 1 an advisory was raised or a self-test failed,
2 a usage error.
"""
import argparse
import random
import re
import sys

CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
GENERATORS = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
HEX64 = re.compile(r"[0-9a-f]{64}")
MAXLEN = 200


def polymod(values) -> int:
    chk = 1
    for value in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ value
        for i in range(5):
            if (top >> i) & 1:
                chk ^= GENERATORS[i]
    return chk


def expand(prefix: str) -> list:
    return [ord(c) >> 5 for c in prefix] + [0] + [ord(c) & 31 for c in prefix]


def encode(prefix: str, data: list) -> str:
    check = polymod(expand(prefix) + data + [0] * 6) ^ 1
    return prefix + "1" + "".join(CHARSET[d] for d in data + [(check >> 5 * (5 - i)) & 31 for i in range(6)])


def anchor_status(value: str, prefix: str = "bostrom") -> dict:
    notes = []
    if len(value) > MAXLEN or not value:
        return {"wellformed": False, "notes": ["empty or over the length limit"]}
    if value != value.lower():
        return {"wellformed": False, "notes": ["mixed or upper case is not accepted"]}
    cut = value.rfind("1")
    if cut < 1 or value[:cut] != prefix:
        return {"wellformed": False, "notes": [f"the prefix is not {prefix}"]}
    data = value[cut + 1:]
    if len(data) < 6 or any(c not in CHARSET for c in data):
        return {"wellformed": False, "notes": ["a character outside the bech32 set or a data part under 6"]}
    if polymod(expand(prefix) + [CHARSET.index(c) for c in data]) != 1:
        return {"wellformed": False, "notes": ["the checksum does not match"]}
    if len(data) != 38:
        notes.append(f"data part is {len(data)} characters, not the 38 of an ordinary 20-byte address")
    return {"wellformed": True, "notes": notes}


def commitment_status(value: str) -> dict:
    body = value[6:] if value.startswith("cc256:") else value
    if HEX64.fullmatch(body):
        return {"wellformed": True, "notes": []}
    notes = []
    if body != body.lower():
        notes.append("upper case hex is not accepted")
    if any(c not in "0123456789abcdefABCDEF" for c in body):
        notes.append("a character is not a hex digit")
    elif len(body) != 64:
        notes.append(f"{len(body)} hex digits; a 256-bit digest has 64")
    return {"wellformed": False, "notes": notes or ["not a 64-digit hex commitment"]}


def distance(a: str, b: str, limit: int = 2) -> int:
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            row.append(min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (ca != cb)))
        if min(row) > limit:
            return limit + 1
        previous = row
    return previous[-1]


def near_misses(value: str, known: list, limit: int = 2) -> list:
    return [(k, d) for k in known if 0 < (d := distance(value, k, limit)) <= limit]


def assess(value: str, known: list, prefix: str = "bostrom") -> dict:
    kind = "commitment" if value.startswith("cc256:") or re.fullmatch(r"[0-9A-Fa-f]{40,70}", value) else "anchor"
    result = anchor_status(value, prefix) if kind == "anchor" else commitment_status(value)
    result["kind"] = kind
    result["nearmiss"] = near_misses(value, known) if kind == "anchor" else []
    return result


SAMPLE = "bostrom18sd2ujv24ual9c9pshtxys6j8knh6xaead9ye7"


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    good = assess(SAMPLE, [SAMPLE])
    expect("the sample anchor is well formed with no near miss", good["wellformed"] and not good["nearmiss"] and not good["notes"])
    short = SAMPLE.replace("6j8knh6", "6j8kh6")
    result = assess(short, [SAMPLE])
    expect("a one-letter-short variant is flagged and found near the known anchor", not result["wellformed"] and result["nearmiss"] == [(SAMPLE, 1)])
    swapped = SAMPLE[:-3] + ("q" if SAMPLE[-3] != "q" else "p") + SAMPLE[-2:]
    expect("a same-length substitution fails the checksum and is found near", not assess(swapped, [SAMPLE])["wellformed"] and assess(swapped, [SAMPLE])["nearmiss"])
    expect("a mixed-case anchor is refused", not anchor_status(SAMPLE[:-1] + "Q")["wellformed"])
    expect("a wrong prefix is refused", not anchor_status(SAMPLE.replace("bostrom", "cosmos", 1))["wellformed"])
    digit64 = "a1" * 32
    expect("64 lowercase hex digits are well formed", assess(digit64, [])["wellformed"])
    expect("the cc256 prefix with 64 digits is well formed", assess("cc256:" + digit64, [])["wellformed"])
    refused = assess(digit64[:-1], [])
    expect("63 hex digits are refused with the count", not refused["wellformed"] and "63 hex digits" in refused["notes"][0])
    expect("the cc256 prefix with 63 digits is refused", not assess("cc256:" + digit64[:-1], [])["wellformed"])
    expect("upper case hex is refused", not assess(digit64.upper(), [])["wellformed"])
    rng = random.Random(20261213)
    valid = total = 0
    for _ in range(10000):
        address = encode("bostrom", [rng.randrange(32) for _ in range(32)])
        item = assess(address, [SAMPLE])
        total += 1
        valid += item["wellformed"] and not item["nearmiss"]
    expect(f"random valid addresses are accepted with no near miss ({valid} of {total})", valid == total)
    positions = list(range(len(SAMPLE)))
    caught = trials = 0
    for _ in range(10000):
        spot = rng.choice(positions[8:])
        old = SAMPLE[spot]
        new = rng.choice([c for c in CHARSET if c != old])
        trials += 1
        caught += not anchor_status(SAMPLE[:spot] + new + SAMPLE[spot + 1:])["wellformed"]
    expect(f"single-character substitutions are caught by the checksum ({caught} of {trials})", caught == trials)
    print("problems", failed)
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory anchor and commitment validators.")
    parser.add_argument("values", nargs="*")
    parser.add_argument("--known", action="append", default=[])
    parser.add_argument("--prefix", default="bostrom")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.values:
        print("give values or --selftest", file=sys.stderr)
        return 2
    raised = 0
    for value in args.values:
        item = assess(value, args.known, args.prefix)
        flagged = (not item["wellformed"]) or item["nearmiss"] or item["notes"]
        raised += bool(flagged)
        print(f"{item['kind']} wellformed={item['wellformed']} notes={item['notes']} nearmiss={[(k[:12] + '..', d) for k, d in item['nearmiss']]}")
    print("advisory only: form checks, not identity, consent or authority")
    return 1 if raised else 0


if __name__ == "__main__":
    sys.exit(main())
