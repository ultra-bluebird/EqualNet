# SPDX-License-Identifier: MIT OR Apache-2.0
"""Waste-label classification: audit of substring rules and a token-set classifier with an UNRESOLVED outcome.

The audit reproduces a supplied rule list (first match wins, substring search, default NonBiodegradable).
The proposed classifier maps each recognised token or phrase to a SET of candidate categories and
intersects them; ambiguity, conflict and absence of evidence give UNRESOLVED, never a default category.
The labelled set below is authored for this audit by the same author as the lexicon, so it is a regression
and misfire set, not an independent accuracy estimate. Tier A (assumed). Standard library only.
"""
import csv, json, math, os, re, sys, hashlib, unittest

CATEGORIES = ("Biodegradable", "NonBiodegradable", "Hazardous", "EWaste", "Industrial", "Biomedical", "Radioactive", "Construction",
              "Agricultural", "Plastic", "BioGasFeedstock", "Alcohol", "PeriphytonBiomass", "SedimentSludge")
UNRESOLVED = "UNRESOLVED"

SUPPLIED_RULES = [
    (r"food|peel|compost|organic|vegetable|fruit", "Biodegradable"), (r"plastic|bottle|polyethylene|pet", "Plastic"),
    (r"battery|metal|glass|ceramic", "NonBiodegradable"), (r"e-waste|ewaste|circuit|phone|laptop", "EWaste"),
    (r"chemical|solvent|paint|hazard|oil", "Hazardous"), (r"industrial|slag|effluent", "Industrial"),
    (r"biomed|medical|syringe|bandage", "Biomedical"), (r"radioactive|isotope|nuclear", "Radioactive"),
    (r"concrete|brick|construction|demolition", "Construction"), (r"agricultural|manure|crop|straw", "Agricultural"),
    (r"biogas|bio-gas|methane|sludge|anaerobic", "BioGasFeedstock"), (r"alcohol|ethanol|methanol|isopropanol", "Alcohol"),
    (r"periphyton|biofilm|algae|mats|clog", "PeriphytonBiomass"), (r"sediment|sludge|fog|grease|tss", "SedimentSludge"),
]
SUPPLIED_DEFAULT = "NonBiodegradable"


def supplied_classify(label):
    low = label.lower()
    for pat, cat in SUPPLIED_RULES:
        m = re.search(pat, low)
        if m:
            kw = m.group(0)
            whole = re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", low) is not None
            return cat, kw, whole
    return SUPPLIED_DEFAULT, None, None


def shadowed_keywords():
    seen, out = [], []
    for i, (pat, cat) in enumerate(SUPPLIED_RULES):
        for kw in pat.split("|"):
            hit = next((e for e in seen if e in kw), None)
            if hit is not None:
                out.append({"rule_index": i + 1, "category": cat, "keyword": kw, "shadowed_by_earlier_keyword": hit, "never_reachable_as_the_first_match": True})
        seen += pat.split("|")
    return out


TOKENS = {}
def _add(cats, words):
    for w in words.split():
        TOKENS[w] = frozenset(cats)

_add(["Biodegradable"], "food peel peelings compost vegetable fruit leftovers trimmings")
_add(["Biodegradable", "NonBiodegradable", "Industrial"], "organic")
_add(["NonBiodegradable", "Industrial"], "inorganic")
_add(["Plastic"], "plastic polyethylene polypropylene polystyrene pvc")
_add(["Plastic", "NonBiodegradable"], "bottle")
_add(["NonBiodegradable"], "glass ceramic metal steel aluminium aluminum foil carpet copper iron")
_add(["Hazardous", "EWaste"], "battery")
_add(["EWaste"], "ewaste circuit laptop smartphone")
_add(["Hazardous"], "chemical solvent paint hazardous thinner pesticide herbicide petroleum asbestos mercury")
_add(["Hazardous", "BioGasFeedstock"], "oil")
_add(["Industrial"], "industrial slag boiler foundry")
_add(["Industrial", "Hazardous"], "effluent")
_add(["Biomedical"], "biomedical medical syringe bandage sharps")
_add(["Radioactive"], "radioactive isotope nuclear")
_add(["Construction"], "concrete brick brickwork construction demolition rubble masonry")
_add(["Construction", "Agricultural", "SedimentSludge"], "soil")
_add(["Agricultural"], "agricultural manure crop straw husks husk")
_add(["BioGasFeedstock"], "biogas methane anaerobic digester sewage biosolids")
_add(["BioGasFeedstock", "SedimentSludge", "PeriphytonBiomass"], "sludge")
_add(["Alcohol"], "alcohol ethanol methanol isopropanol")
_add(["PeriphytonBiomass"], "periphyton biofilm algae")
_add(["PeriphytonBiomass", "NonBiodegradable"], "mat mats doormat doormats")
_add(["PeriphytonBiomass", "SedimentSludge"], "clog clogs clogging")
_add(["SedimentSludge", "PeriphytonBiomass"], "canal")
_add(["SedimentSludge"], "sediment silt tss")
_add(["SedimentSludge", "BioGasFeedstock"], "grease fog")
PHRASES = {("pet", "bottle"): {"Plastic"}, ("pet", "flakes"): {"Plastic"}, ("pet", "tray"): {"Plastic"}, ("pet", "packaging"): {"Plastic"},
           ("motor", "oil"): {"Hazardous"}, ("waste", "oil"): {"Hazardous"}, ("e", "waste"): {"EWaste"}, ("circuit", "board"): {"EWaste"},
           ("crop", "residue"): {"Agricultural"}, ("cooking", "oil"): {"BioGasFeedstock", "Hazardous"}, ("mobile", "phone"): {"EWaste"}}


def _norm(tok):
    if tok in TOKENS:
        return tok
    for suf in ("es", "s"):
        if tok.endswith(suf) and tok[:-len(suf)] in TOKENS:
            return tok[:-len(suf)]
    return tok


def token_classify(label):
    toks = [_norm(t) for t in re.findall(r"[a-z0-9]+", label.lower())]
    sets, i = [], 0
    while i < len(toks):
        for n in (3, 2):
            ph = tuple(toks[i:i + n])
            if len(ph) == n and ph in PHRASES:
                sets.append(frozenset(PHRASES[ph]))
                i += n
                break
        else:
            if toks[i] in TOKENS:
                sets.append(TOKENS[toks[i]])
            i += 1
    if not sets:
        return UNRESOLVED, "no_evidence"
    inter = frozenset.intersection(*sets)
    if not inter:
        return UNRESOLVED, "conflict"
    if len(inter) > 1:
        return UNRESOLVED, "ambiguous"
    return next(iter(inter)), "resolved"


GOLD = (
    [(x, "Biodegradable") for x in ("food waste", "vegetable peelings", "fruit scraps", "compost bin contents", "organic kitchen waste", "banana peel", "restaurant food leftovers", "garden vegetable trimmings")] +
    [(x, "Plastic") for x in ("plastic bottle", "polyethylene bag", "pet bottle", "plastic film wrap", "polypropylene container", "polystyrene foam cup", "pvc pipe offcut", "pet packaging tray")] +
    [(x, "NonBiodegradable") for x in ("broken glass", "ceramic tile", "metal scrap", "steel cable", "aluminium foil", "carpet remnants", "glass bottle", "metal bottle cap", "doormats worn", "toilet seat", "copper wire", "aluminium cans")] +
    [(x, "EWaste") for x in ("old laptop", "circuit board offcuts", "mobile phone", "e-waste collection", "smartphone screens", "microphone cable")] +
    [(x, "Hazardous") for x in ("paint thinner", "chemical solvent drum", "motor oil", "hazardous chemical container", "pesticide container", "petroleum jelly", "waste oil", "mercury thermometer", "asbestos sheet")] +
    [(x, "Industrial") for x in ("industrial slag", "factory effluent", "boiler scale", "industrial waste", "foundry slag", "industrial cooling effluent")] +
    [(x, "Biomedical") for x in ("used syringe", "medical waste", "bandage rolls", "biomedical sharps", "medical gloves")] +
    [(x, "Radioactive") for x in ("isotope source", "nuclear waste", "radioactive sample")] +
    [(x, "Construction") for x in ("concrete rubble", "broken brick", "demolition debris", "construction waste", "brickwork rubble", "masonry offcuts", "roofing demolition waste")] +
    [(x, "Agricultural") for x in ("crop residue", "cow manure", "straw bales", "agricultural waste", "wheat husks", "manure slurry", "poultry manure")] +
    [(x, "BioGasFeedstock") for x in ("biogas digester feedstock", "anaerobic digester solids", "sewage sludge", "digester sludge", "methane-rich slurry", "biosolids cake", "anaerobic sludge", "wastewater biosolids")] +
    [(x, "Alcohol") for x in ("ethanol residue", "methanol waste", "isopropanol wipes", "denatured alcohol")] +
    [(x, "PeriphytonBiomass") for x in ("periphyton mat", "algae clog in screen", "biofilm scrapings", "filamentous algae", "periphyton sludge", "algae mats clogging screen", "green algae mass")] +
    [(x, "SedimentSludge") for x in ("canal sediment", "sediment from canal bed", "silt and sediment", "canal sludge", "sediment sludge from canal bed", "tss filter cake", "bed silt")] +
    [(x, UNRESOLVED) for x in ("sludge", "pet waste", "oil", "soil sample", "excavated soil", "garden soil", "bottle", "used battery", "organic sludge", "food waste digester",
                               "ethanol bottle", "agricultural plastic film", "wastewater effluent", "grease trap waste", "mixed waste", "unknown", "inorganic residue")]
)


def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - h) / d, (c + h) / d


def evaluate(pred, gold=GOLD):
    n = len(gold)
    cats = [c for c in CATEGORIES] + [UNRESOLVED]
    correct = sum(1 for p, g in zip(pred, gold) if p == g[1])
    confident_wrong = sum(1 for p, g in zip(pred, gold) if p != UNRESOLVED and p != g[1])
    should_defer = [(p, g) for p, g in zip(pred, gold) if g[1] == UNRESOLVED]
    confident_on_defer = sum(1 for p, g in should_defer if p != UNRESOLVED)
    cat_gold = [(p, g) for p, g in zip(pred, gold) if g[1] != UNRESOLVED]
    deferred = sum(1 for p, g in cat_gold if p == UNRESOLVED)
    per = []
    for c in cats:
        tp = sum(1 for p, g in zip(pred, gold) if p == c and g[1] == c)
        npred = sum(1 for p in pred if p == c)
        ngold = sum(1 for g in gold if g[1] == c)
        per.append({"category": c, "gold_n": ngold, "predicted_n": npred, "precision": tp / npred if npred else None, "recall": tp / ngold if ngold else None})
    lo, hi = wilson(confident_wrong, n)
    return {"n": n, "accuracy": correct / n, "confident_wrong_rate": confident_wrong / n, "confident_wrong_ci95": [lo, hi],
            "confident_when_gold_is_unresolved": confident_on_defer / max(1, len(should_defer)), "gold_unresolved_n": len(should_defer),
            "deferral_rate_when_gold_is_a_category": deferred / max(1, len(cat_gold)), "gold_category_n": len(cat_gold)}, per


def write_csv(path, rows):
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def run(outdir, gold=GOLD):
    os.makedirs(outdir, exist_ok=True)
    sup = [supplied_classify(l) for l, _ in gold]
    tok = [token_classify(l) for l, _ in gold]
    s_sum, s_per = evaluate([s[0] for s in sup], gold)
    t_sum, t_per = evaluate([t[0] for t in tok], gold)
    rows = [{"label": l, "gold": g, "supplied": s[0], "supplied_keyword": s[1], "keyword_is_whole_word": s[2], "token_set": t[0], "token_reason": t[1],
             "supplied_misfire": s[0] != g and g != UNRESOLVED, "supplied_unwarranted_confidence": g == UNRESOLVED} for (l, g), s, t in zip(gold, sup, tok)]
    write_csv(os.path.join(outdir, "label_classification_cases.csv"), rows)
    write_csv(os.path.join(outdir, "label_classification_summary.csv"), [dict(classifier="supplied_substring_rules", **s_sum), dict(classifier="token_set_with_unresolved", **t_sum)])
    write_csv(os.path.join(outdir, "label_classification_per_category.csv"), [dict(classifier="supplied", **r) for r in s_per] + [dict(classifier="token_set", **r) for r in t_per])
    write_csv(os.path.join(outdir, "supplied_shadowed_keywords.csv"), shadowed_keywords())
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump({"script_sha256": h.hexdigest(), "gold_n": len(gold), "supplied": s_sum, "token_set": t_sum,
                   "tier": "A (assumed); authored regression set, not an independent accuracy estimate"}, f, indent=1)
    return s_sum, t_sum


class Tests(unittest.TestCase):
    def test_supplied_rules_misfire_on_substrings_and_order(self):
        self.assertEqual(supplied_classify("carpet remnants")[0], "Plastic")
        self.assertEqual(supplied_classify("toilet seat")[0], "Hazardous")
        self.assertEqual(supplied_classify("doormats worn")[0], "PeriphytonBiomass")
        self.assertEqual(supplied_classify("inorganic residue")[0], "Biodegradable")
        self.assertEqual(supplied_classify("glass bottle")[0], "Plastic")
        self.assertEqual(supplied_classify("periphyton sludge")[0], "BioGasFeedstock")
        self.assertFalse(supplied_classify("carpet remnants")[2])

    def test_sludge_keyword_in_the_sediment_rule_is_unreachable(self):
        self.assertTrue(any(r["keyword"] == "sludge" and r["category"] == "SedimentSludge" for r in shadowed_keywords()))
        self.assertEqual(supplied_classify("canal sludge")[0], "BioGasFeedstock")
        self.assertEqual(supplied_classify("sediment sludge from canal bed")[0], "BioGasFeedstock")

    def test_token_classifier_resolves_defers_and_flags_conflicts(self):
        self.assertEqual(token_classify("glass bottle"), ("NonBiodegradable", "resolved"))
        self.assertEqual(token_classify("plastic bottle"), ("Plastic", "resolved"))
        self.assertEqual(token_classify("bottle"), (UNRESOLVED, "ambiguous"))
        self.assertEqual(token_classify("pet waste"), (UNRESOLVED, "no_evidence"))
        self.assertEqual(token_classify("pet bottle"), ("Plastic", "resolved"))
        self.assertEqual(token_classify("sewage sludge"), ("BioGasFeedstock", "resolved"))
        self.assertEqual(token_classify("periphyton sludge"), ("PeriphytonBiomass", "resolved"))
        self.assertEqual(token_classify("food waste digester"), (UNRESOLVED, "conflict"))
        self.assertEqual(token_classify("garden soil"), (UNRESOLVED, "ambiguous"))

    def test_gold_set_is_well_formed(self):
        self.assertGreaterEqual(len(GOLD), 100)
        self.assertTrue(all(g in CATEGORIES or g == UNRESOLVED for _, g in GOLD))
        self.assertEqual(len({l for l, _ in GOLD}), len(GOLD))
        self.assertTrue(all(c in CATEGORIES for cs in TOKENS.values() for c in cs))

    def test_token_classifier_has_far_fewer_confident_errors_on_the_authored_set(self):
        s, _ = evaluate([supplied_classify(l)[0] for l, _ in GOLD])
        t, _ = evaluate([token_classify(l)[0] for l, _ in GOLD])
        self.assertLess(t["confident_wrong_rate"], s["confident_wrong_rate"] / 2)
        self.assertEqual(t["confident_when_gold_is_unresolved"], 0.0)
        self.assertGreater(s["confident_when_gold_is_unresolved"], 0.8)

    def test_end_to_end_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        s, t = run(d)
        self.assertTrue(os.path.exists(d + "/supplied_shadowed_keywords.csv"))
        self.assertEqual(s["n"], t["n"])


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        unittest.main()
