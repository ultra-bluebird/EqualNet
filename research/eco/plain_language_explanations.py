# SPDX-License-Identifier: MIT OR Apache-2.0
"""Plain-language explanations: colour-free, numeric, short, with automated screen-reader and reading-level pre-checks.

Automated checks cover: no colour words, no symbols or abbreviations that speech output reads badly, units spelled out,
numbers in plain decimal form (negative numbers read as the word minus), the decision stated first, at most 60 words,
sentences of at most 20 words, and a Flesch-Kincaid grade of at most 8 (the WCAG reading-level bound is lower secondary
education, 7 to 9 years of school). These checks are approximate and do not replace review by people who use assistive
tools; a record template for that review is included and no such review has been done. Tier A (assumed).
Standard library only.
"""
import re, unittest
from decimal import Decimal

COLOUR_WORDS = {"red", "green", "amber", "yellow", "orange", "blue", "purple", "pink", "grey", "gray", "black", "white", "brown", "colour", "color", "highlighted", "shaded"}
JARGON = {"non-compensatory", "noncompensatory", "unresolved", "lattice", "tighten", "tightening", "corridor", "envelope", "commitment", "provenance", "classification"}
UNIT_WORDS = {"mg/L": "milligrams per litre", "degC": "degrees Celsius", "K": "kelvin", "m3/day": "cubic metres per day", "Pa": "pascals", "mm/day": "millimetres per day",
              "ratio": "ratio", "percent": "percent", "NTU": "nephelometric turbidity units", "m/s": "metres per second", "kg/m3": "kilograms per cubic metre"}
MAX_WORDS, MAX_SENTENCE_WORDS, MAX_GRADE = 60, 20, 8.0
ALLOWED = re.compile(r"^[A-Za-z0-9 .,:'?-]+$")
DENY_KEYS = {"name", "email", "diagnosis", "disability", "age", "address", "phone"}


def say_number(x):
    s = format(Decimal(repr(float(x))), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return ("minus " + s[1:]) if s.startswith("-") else s


def explain(label, value, unit_code, floor, ceiling, classification):
    if unit_code not in UNIT_WORDS:
        raise ValueError("unknown unit code; a raw abbreviation is never emitted")
    unit = UNIT_WORDS[unit_code]
    head = {"ALLOW": "Result: inside the allowed range.", "DENY": "Result: outside the allowed range. Hold. A person must review this.",
            "UNRESOLVED": "Result: we cannot decide yet. A person must review this."}[classification]
    parts = [head]
    parts.append(("%s is %s %s." % (label, say_number(value), unit)) if value is not None else "No value was recorded for %s." % label.lower())
    if floor is not None and ceiling is not None:
        parts.append("The allowed range is %s to %s %s." % (say_number(floor), say_number(ceiling), unit))
    elif floor is not None:
        parts.append("The lowest allowed value is %s %s." % (say_number(floor), unit))
    elif ceiling is not None:
        parts.append("The highest allowed value is %s %s." % (say_number(ceiling), unit))
    else:
        parts.append("No allowed range is declared.")
    parts.append("This tool takes no action.")
    return " ".join(parts)


def sentences(text):
    return [s for s in re.split(r"(?<=[A-Za-z0-9])[.?!](?=\s|$)", text) if s.strip()]


def words(text):
    return re.findall(r"[A-Za-z0-9]+(?:\.[0-9]+)?(?:'[a-z]+)?", text)


def syllables(word):
    if word[0].isdigit():
        return 2
    w = re.sub(r"[^a-z]", "", word.lower())
    n = len(re.findall(r"[aeiouy]+", w))
    if w.endswith("e") and not w.endswith(("le", "ee")) and n > 1:
        n -= 1
    return max(1, n)


def grade(text):
    ws, ss = words(text), sentences(text)
    syl = sum(syllables(w) for w in ws)
    return 0.39 * len(ws) / len(ss) + 11.8 * syl / len(ws) - 15.59


def reading_ease(text):
    ws, ss = words(text), sentences(text)
    syl = sum(syllables(w) for w in ws)
    return 206.835 - 1.015 * len(ws) / len(ss) - 84.6 * syl / len(ws)


def check_text(text):
    p = []
    if not ALLOWED.match(text):
        p.append("contains symbols or characters that speech output may misread")
    low = set(re.findall(r"[a-z-]+", text.lower()))
    if low & COLOUR_WORDS:
        p.append("mentions colour: " + ",".join(sorted(low & COLOUR_WORDS)))
    if low & JARGON:
        p.append("uses jargon: " + ",".join(sorted(low & JARGON)))
    ws, ss = words(text), sentences(text)
    if not ws:
        return ["empty text"]
    if len(ws) > MAX_WORDS:
        p.append("longer than %d words" % MAX_WORDS)
    if max(len(words(s)) for s in ss) > MAX_SENTENCE_WORDS:
        p.append("a sentence is longer than %d words" % MAX_SENTENCE_WORDS)
    if grade(text) > MAX_GRADE:
        p.append("reading grade above %.0f" % MAX_GRADE)
    if not text.lstrip().startswith("Result:"):
        p.append("the decision is not stated first")
    return p


REVIEW_FIELDS = ("review_id", "tasks", "comprehension", "issues_text", "consent_basis", "tool_family")


def validate_review(rec):
    p = [("field_not_allowed:" + k) for k in rec if k.lower() in DENY_KEYS or k not in REVIEW_FIELDS]
    if not rec.get("review_id"):
        p.append("missing:review_id")
    if rec.get("consent_basis") not in ("consent_on_file", "written_agreement"):
        p.append("consent_basis_not_recognised")
    for t in rec.get("tasks", []):
        if set(t) != {"task_id", "completed"} or not isinstance(t["completed"], bool):
            p.append("task_record_malformed")
    return p


def summarise(reviews):
    if not reviews:
        return {"status": "no user review with assistive tools has been done", "evidence": "not obtained"}
    done = sum(1 for r in reviews for t in r["tasks"] if t["completed"])
    total = sum(len(r["tasks"]) for r in reviews)
    return {"status": "reviews recorded", "reviews": len(reviews), "tasks_completed": done, "tasks_total": total}


class Tests(unittest.TestCase):
    def test_generated_explanations_pass_every_automated_check(self):
        cases = [("Dissolved oxygen", 7.9, "mg/L", 5.0, None, "ALLOW"), ("Water temperature rise", 3.4, "K", None, 3.0, "DENY"), ("Bed shear", None, "Pa", None, 1.0, "UNRESOLVED"),
                 ("Evaporation capacity", 4.8, "m3/day", 3.0, 10.0, "ALLOW"), ("Temperature", -2.5, "degC", -5.0, 40.0, "ALLOW"), ("Flow speed", 0.00001, "m/s", None, None, "UNRESOLVED")]
        for c in cases:
            t = explain(*c)
            self.assertEqual(check_text(t), [], t)

    def test_numbers_read_plainly(self):
        self.assertEqual(say_number(0.00001), "0.00001")
        self.assertEqual(say_number(-2.5), "minus 2.5")
        self.assertEqual(say_number(1e6), "1000000")
        self.assertEqual(say_number(7.0), "7")
        self.assertIn("milligrams per litre", explain("Dissolved oxygen", 7.9, "mg/L", 5.0, None, "ALLOW"))

    def test_bad_text_is_caught(self):
        bad = {"colour": "Result: the light is red.", "symbols": "Result: oxygen \u2265 5 mg/L \u2713", "jargon": "Result: the non-compensatory corridor is unresolved.",
               "no decision first": "Dissolved oxygen is 7.9 milligrams per litre. Result: inside the allowed range.",
               "long sentence": "Result: " + " ".join(["word"] * 25) + ".", "too long": "Result: ok. " + " ".join(["Short words here." for _ in range(25)])}
        for name, t in bad.items():
            self.assertTrue(check_text(t), name)

    def test_reading_level_metrics_are_computed_and_bounded(self):
        t = explain("Dissolved oxygen", 7.9, "mg/L", 5.0, None, "ALLOW")
        self.assertLessEqual(grade(t), MAX_GRADE)
        self.assertGreater(reading_ease(t), reading_ease("Notwithstanding methodological heterogeneity, the aforementioned classification demonstrates considerable epistemological uncertainty."))
        hard = "Notwithstanding methodological heterogeneity, the aforementioned classification demonstrates considerable epistemological uncertainty."
        self.assertGreater(grade(hard), 12)

    def test_unknown_unit_is_refused(self):
        with self.assertRaises(ValueError):
            explain("X", 1.0, "furlong", None, None, "ALLOW")

    def test_review_record_asks_for_no_personal_or_health_details(self):
        ok = {"review_id": "R1", "tasks": [{"task_id": "t1", "completed": True}], "comprehension": [], "issues_text": "", "consent_basis": "consent_on_file", "tool_family": "screen reader"}
        self.assertEqual(validate_review(ok), [])
        self.assertTrue(validate_review(dict(ok, disability="x")))
        self.assertTrue(validate_review(dict(ok, name="x")))
        self.assertEqual(summarise([])["evidence"], "not obtained")
        self.assertEqual(summarise([ok])["tasks_completed"], 1)


if __name__ == "__main__":
    unittest.main()
