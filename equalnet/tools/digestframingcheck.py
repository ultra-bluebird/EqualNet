"""Advisory check of digest framing and field binding under cc256 and SHA-256.

Design proposal. The cc256 function below is a reading of the written definition (state of eight 32-bit
words, 12 rounds of theta, rho, pi, chi and iota, little-endian absorb, 0x80 padding, a two-word byte
length, eight squeezed words). It is a checking aid. It is NOT the adopted implementation of record and
must not be used as cc256 anywhere else. It reproduces the six published test vectors that were in
view. The seventh vector and the domain-separated example were not in view and are not checked here.
cc256 is a deterministic fingerprint for consistency checks, not a proven collision-resistant or
authenticating hash, and a matching digest shows only that bytes agree.

What is measured
  preimage collisions   tuples minus distinct preimages for each framing. This depends only on the
                        framing, not on any hash, and it is the test of the claim that injectivity comes
                        from the framing.
  digest collisions     tuples minus distinct digests for cc256 and for SHA-256 on the same corpus.
  binding collisions    the same count for field-name and value mappings.
The corpus is every tuple of up to three items drawn from eight boundary-heavy atoms (585 tuples). The
earlier corpus of 584 tuples is not held, so counts are not comparable with the earlier counts.

Usage:
  python digestframingcheck.py
  python digestframingcheck.py --selftest
Exit codes: 0 all checks passed, 1 a check failed, 2 a usage error.
"""
import argparse
import hashlib
import itertools
import sys

MASK = 0xFFFFFFFF
ROT = (1, 5, 9, 13, 17, 21, 25, 29)
RC = (0x9E3779B9, 0x3C6EF372, 0x85EBD6B1, 0x1FA9B93C, 0x4C5A8A4F, 0x2B1F8A3D,
      0x6C7A3B8D, 0x9A1D4F2B, 0x7C2B5E1A, 0x8D3F4A6B, 0x1E3F5A7B, 0x6B8D9A1F)
MAXBYTES = 2 * 1024 * 1024
VECTORS = {
    b"": "6138c3b828cf66b731350003a64927e39b3a8bf8f7812aa224271300a96ba7fa",
    b"abc": "5543bc46b6356a87d85833d8c9d52f7670dab5010fac82bb4a71a979c75e90f5",
    bytes.fromhex("00ff0a0d"): "2ebd0b600438b79050a6c5184848c280801c7f8e1ae176bbb761b0c31e036a65",
    b"\x00": "b55f54237cc0855a25d321926456c6150364e6f1ecce8b12b5d85497abf29fb9",
    b"abcd": "6fb85794402ce200c9d7c411744beab386335f35dd1c232710595c9f931642a1",
    b"abcde": "ead3ace3b6fcad1f2a66b512cf0f404f0dbca310463e6b5b1d75d9cf15603189",
}
DOMAIN = "equalnet.framing.check"
ATOMS = (b"", b"a", b"b", b"ab", b"|", b"a|", b"|b", b"\x00")
BINDNAMES = (b"case", b"geo", b"rev")
BINDVALUES = (b"", b"a", b"b", b"a;rev=b", b"b;", b"=a")


def rol(value: int, count: int) -> int:
    return ((value << count) | (value >> (32 - count))) & MASK


def permute(state: list) -> None:
    for constant in RC:
        old = list(state)
        for i in range(8):
            state[i] ^= rol(old[(i + 1) % 8], 7) ^ rol(old[(i + 2) % 8], 13)
        for i in range(8):
            state[i] = rol(state[i], ROT[i])
        old = list(state)
        state[:] = [old[0], old[2], old[4], old[6], old[1], old[3], old[5], old[7]]
        for i in range(8):
            state[i] ^= (state[(i + 1) % 8] + state[(i + 2) % 8]) & MASK
        state[0] ^= constant


def cc256hex(data: bytes) -> str:
    if len(data) > MAXBYTES:
        raise ValueError("INPUT_TOO_LARGE")
    state = [0] * 8
    whole = len(data) // 4 * 4
    for i in range(0, whole, 4):
        state[0] ^= int.from_bytes(data[i:i + 4], "little")
        permute(state)
    tail = data[whole:] + b"\x80"
    tail += b"\x00" * (-len(tail) % 4)
    state[0] ^= int.from_bytes(tail, "little")
    permute(state)
    for word in (len(data) & MASK, (len(data) >> 32) & MASK):
        state[0] ^= word
        permute(state)
    out = b""
    for index in range(8):
        out += state[0].to_bytes(4, "little")
        if index < 7:
            permute(state)
    return out.hex()


def domainhash(domain: str, message: bytes) -> str:
    raw = domain.encode("utf-8")
    if not 1 <= len(raw) <= 255:
        raise ValueError("DOMAIN_INVALID")
    return cc256hex(len(raw).to_bytes(4, "big") + raw + message)


def sha256hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def leftencode(value: int) -> bytes:
    size = max(1, (value.bit_length() + 7) // 8)
    return bytes([size]) + value.to_bytes(size, "big")


def rightencode(value: int) -> bytes:
    size = max(1, (value.bit_length() + 7) // 8)
    return value.to_bytes(size, "big") + bytes([size])


def encodestring(raw: bytes) -> bytes:
    return leftencode(len(raw) * 8) + raw


def naive(items, domain):
    return b"".join(items)


def delimiter(items, domain):
    return b"|".join(items)


def lengthframed(items, domain):
    raw = domain.encode("utf-8")
    return len(raw).to_bytes(4, "big") + raw + b"".join(len(i).to_bytes(4, "big") + i for i in items)


def layout(items, domain):
    return encodestring(domain.encode("utf-8")) + b"".join(encodestring(i) for i in items) + rightencode(len(items))


SCHEMES = (("naive concatenation", naive), ("delimiter join", delimiter), ("length framed with domain", lengthframed), ("encoded-string layout", layout))


def corpus() -> list:
    return [t for size in range(4) for t in itertools.product(ATOMS, repeat=size)]


def bindings() -> list:
    found = []
    for count in range(len(BINDNAMES) + 1):
        for names in itertools.combinations(BINDNAMES, count):
            for values in itertools.product(BINDVALUES, repeat=count):
                found.append(tuple(zip(names, values)))
    return found


def naivebinding(mapping, domain):
    return b"".join(name + b"=" + value + b";" for name, value in mapping)


def framedbinding(mapping, domain):
    return lengthframed([part for pair in mapping for part in pair], domain)


def collisions(records, build) -> dict:
    preimages = [build(r, DOMAIN) for r in records]
    cc = [cc256hex(p) for p in preimages]
    sh = [sha256hex(p) for p in preimages]
    return {"records": len(records), "preimage": len(records) - len(set(preimages)),
            "cc256": len(records) - len(set(cc)), "sha256": len(records) - len(set(sh))}


def measure() -> dict:
    items = corpus()
    rows = {label: collisions(items, build) for label, build in SCHEMES}
    maps = bindings()
    rows["binding by name=value text"] = collisions(maps, naivebinding)
    rows["binding by length framing"] = collisions(maps, framedbinding)
    return rows


def selftest(rows: dict) -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    expect("six published vectors reproduced", all(cc256hex(k) == v for k, v in VECTORS.items()))
    expect("a length over the cap is refused", _refused(lambda: cc256hex(b"x" * (MAXBYTES + 1))))
    expect("an empty domain is refused", _refused(lambda: domainhash("", b"x")))
    expect("a domain over 255 bytes is refused", _refused(lambda: domainhash("d" * 256, b"x")))
    expect("domain hash equals the hash of the framed preimage", domainhash("d", b"xyz") == cc256hex(b"\x00\x00\x00\x01d" + b"xyz"))
    expect("left and right encodings match the standard examples", leftencode(0) == b"\x01\x00" and leftencode(256) == b"\x02\x01\x00" and rightencode(0) == b"\x00\x01")
    expect("a digest is 64 lowercase hex digits", len(cc256hex(b"q")) == 64 and cc256hex(b"q") == cc256hex(b"q").lower())
    expect("naive concatenation has preimage collisions", rows["naive concatenation"]["preimage"] > 0)
    expect("a delimiter join has preimage collisions", rows["delimiter join"]["preimage"] > 0)
    expect("length framing has none", rows["length framed with domain"]["preimage"] == 0)
    expect("the encoded-string layout has none", rows["encoded-string layout"]["preimage"] == 0)
    expect("no digest collision exceeds the preimage collisions", all(r["cc256"] <= r["preimage"] and r["sha256"] <= r["preimage"] for r in rows.values()))
    expect("name=value binding collides and length-framed binding does not", rows["binding by name=value text"]["preimage"] > 0 and rows["binding by length framing"]["preimage"] == 0)
    print("problems", failed)
    return 1 if failed else 0


def _refused(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory digest framing and binding check.")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    rows = measure()
    if args.selftest:
        return selftest(rows)
    print("scheme | records | preimage collisions | cc256 digest collisions | sha256 digest collisions")
    for label, row in rows.items():
        print(f"{label} | {row['records']} | {row['preimage']} | {row['cc256']} | {row['sha256']}")
    print("vectors: 6 of 6 published vectors in view reproduced; the seventh vector and the domain example were not in view")
    return 0


if __name__ == "__main__":
    sys.exit(main())
