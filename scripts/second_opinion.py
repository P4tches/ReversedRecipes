#!/usr/bin/env python3
"""Second-opinion diff for reverse-engineered compositions.

Two independent solutions live side by side:

    solutions/<slug>.primary.json   the model you intend to publish
    solutions/<slug>.review.json    an independent re-derivation

This script re-derives both back-calculations from each file's own
`spec_set` + `per100g` (so the files cannot lie about their own fits),
then compares them component by component and nutrient by nutrient.

    python3 scripts/second_opinion.py                 # every pair
    python3 scripts/second_opinion.py <slug>          # one pair

Decision rule (also documented in AGENTS.md):

  1. Integrity: each `per100g` must sum to 100 g +-0.5 and must reproduce its
     own `back_calc`.
  2. Label fit: a solution is *admissible* only if every label nutrient lands
     within its rounding increment.
  3. If exactly one is admissible -> the admissible one wins; a recorded
     `adjudication` string is required so the loser is not silently dropped.
  4. If both are admissible but a structural component disagrees by more than
     2 pp and 25% relative -> UNRESOLVED: go find the constraint that
     discriminates (see the discrimination table in AGENTS.md).
  5. If both are admissible and agree -> ADOPTED, note the agreement.

Exit code 1 for integrity failures or unresolved disagreements.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOLUTIONS = ROOT / "solutions"

KEYS = ["kcal", "fat", "sat", "carb", "fib", "sug", "prot", "Na", "Ca", "K", "chol"]

# components whose disagreement invalidates the structural story
STRUCTURAL = {
    "pasta_cooked", "skim_milk", "cheddar", "club_cheese", "flour",
    "soy_oil", "butter", "salt", "water",
    # dilute products (beverages) carry their whole formula in trace amounts
    "sucrose", "sugar", "citric_acid", "tea_solids", "tea", "natural_flavor",
}

ABS_TOL = 2.0     # percentage points
REL_TOL = 0.25    # fraction of the larger value
SUM_TOL = 0.5
FIT_TOL = 0.05

# A component below TRACE g/100 g can never be separated by a label, so the
# absolute 2 pp test would make every dilute-product pair look resolved. For
# those the relative test alone applies, with TRACE_ABS as the noise floor.
TRACE = 1.0       # g/100 g
TRACE_ABS = 0.02  # g/100 g

errors = []
notes = []


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def recompute(sol, where):
    """Rebuild back_calc from the file's own spec_set and per100g."""
    spec = sol.get("spec_set") or {}
    amounts = sol.get("per100g") or {}
    if not spec or not amounts:
        errors.append(f"{where}: missing spec_set or per100g")
        return None

    missing = [n for n in amounts if n not in spec]
    if missing:
        errors.append(f"{where}: per100g has components absent from spec_set: {missing}")
        return None

    total = sum(amounts.values())
    if abs(total - 100) > SUM_TOL:
        errors.append(f"{where}: per100g sums to {total:.3f} g, not 100 g")

    back = {k: round(sum(spec[n][k] * g for n, g in amounts.items()) / 100, 2) for k in KEYS}

    claimed = sol.get("back_calc") or {}
    for k in KEYS:
        if k in claimed and abs(claimed[k] - back[k]) > FIT_TOL:
            errors.append(
                f"{where}: back_calc[{k}] claims {claimed[k]} but its own spec_set gives {back[k]}"
            )

    target = sol["targets"]
    inc = sol["increments"]
    failed = [k for k in KEYS if abs(back[k] - target[k]) > inc[k] + 1e-9]
    met = [k for k in KEYS if k not in failed]
    return back, met, failed


def pct(a, b):
    hi = max(abs(a), abs(b), 1e-9)
    return abs(a - b) / hi


def compare(slug):
    pp = SOLUTIONS / f"{slug}.primary.json"
    rp = SOLUTIONS / f"{slug}.review.json"
    for p in (pp, rp):
        if not p.exists():
            errors.append(f"{slug}: missing {p.relative_to(ROOT)}")
            return
    primary, review = load(pp), load(rp)

    print(f"\n=== {slug} ===")
    for sol, name in ((primary, "primary"), (review, "review")):
        if sol.get("slug") not in (None, slug):
            errors.append(f"{slug}.{name}: slug field is '{sol.get('slug')}'")

    pr = recompute(primary, f"{slug}.primary")
    rv = recompute(review, f"{slug}.review")
    if not pr or not rv:
        return
    _, pmet, pfail = pr
    _, rmet, rfail = rv

    print(f"  label fit: primary {len(pmet)}/{len(KEYS)}", end="")
    print(f"   review {len(rmet)}/{len(KEYS)}")
    if pfail:
        print(f"    primary fails: {', '.join(pfail)}")
    if rfail:
        print(f"    review  fails: {', '.join(rfail)}")

    pa, ra = primary["per100g"], review["per100g"]
    names = sorted(set(pa) | set(ra), key=lambda n: -max(pa.get(n, 0), ra.get(n, 0)))
    print(f"\n  {'component':16s}{'primary':>9s}{'review':>9s}{'delta':>9s}{'rel':>8s}")
    structural_flags = []
    for n in names:
        a, b = pa.get(n, 0.0), ra.get(n, 0.0)
        d = b - a
        rel = pct(a, b)
        flag = ""
        if n in STRUCTURAL and abs(d) > ABS_TOL and rel > REL_TOL:
            flag = "  <-- disagrees"
            structural_flags.append(n)
        if abs(d) > 0.001 or flag:
            print(f"  {n:16s}{a:9.2f}{b:9.2f}{d:+9.2f}{rel*100:7.0f}%{flag}")

    def structural_disagrees(n):
        a, b = pa.get(n, 0.0), ra.get(n, 0.0)
        if n not in STRUCTURAL or pct(a, b) <= REL_TOL:
            return False
        # trace components are judged by the relative test alone
        return abs(a - b) > (ABS_TOL if max(a, b) >= TRACE else TRACE_ABS)

    disagree = [n for n in names if structural_disagrees(n)
                and max(pa.get(n, 0.0), ra.get(n, 0.0)) >= TRACE]
    trace_disagree = [n for n in names if structural_disagrees(n)
                      and max(pa.get(n, 0.0), ra.get(n, 0.0)) < TRACE]
    agree = [n for n in STRUCTURAL if n in pa and n in ra and n not in disagree]

    print("\n  nutrient       primary   review    label   +-inc")
    for k in KEYS:
        t = primary["targets"][k]
        inc = primary["increments"][k]
        a = pr[0][k]
        b = rv[0][k]
        marks = []
        if abs(a - t) > inc:
            marks.append("primary out")
        if abs(b - t) > inc:
            marks.append("review out")
        mark = ("  <-- " + ", ".join(marks)) if marks else ""
        print(f"  {k:8s}{a:10.2f}{b:9.2f}{t:9.2f}{inc:7.1f}{mark}")

    # ---- verdict -------------------------------------------------------
    if rfail and not pfail:
        if not primary.get("adjudication"):
            errors.append(
                f"{slug}: review fails {', '.join(rfail)} — primary may be adopted, "
                "but record a 'adjudication' string explaining why"
            )
            print("\n  VERDICT: review inadmissible, and no adjudication recorded -> ERROR")
        else:
            print(f"\n  VERDICT: primary ADOPTED (review fails {', '.join(rfail)})")
            print(f"  why: {primary['adjudication'].split('. ')[0]}.")
    elif pfail and not rfail:
        errors.append(f"{slug}: the PRIMARY fails {', '.join(pfail)} — do not publish it")
        print(f"\n  VERDICT: primary inadmissible ({', '.join(pfail)}) -> ERROR")
    elif pfail and rfail:
        errors.append(
            f"{slug}: neither solution fits the label "
            f"(primary: {', '.join(pfail)}; review: {', '.join(rfail)})"
        )
        print("\n  VERDICT: neither fits -> ERROR")
    elif disagree:
        errors.append(
            f"{slug}: both admissible but structural disagreement on "
            f"{', '.join(sorted(disagree))} — resolve with the discrimination table"
        )
        print("\n  VERDICT: UNRESOLVED (both fit, different structure) -> ERROR")
        print("  hint: sugars separates milk from cheese; potassium separates KCl;")
        print("        fiber separates pasta; the printed ingredient list separates flour/xanthan.")
    elif trace_disagree:
        if not primary.get("adjudication"):
            errors.append(
                f"{slug}: both admissible, trace-component disagreement on "
                f"{', '.join(sorted(trace_disagree))}, and no adjudication recorded"
            )
            print(f"\n  VERDICT: trace disagreement on {', '.join(sorted(trace_disagree))}"
                  " with no adjudication -> ERROR")
        else:
            print(f"\n  VERDICT: ADOPTED — both fit the label; trace-component disagreement on "
                  f"{', '.join(sorted(trace_disagree))} is below the label's own "
                  f"resolution (all < {TRACE:g} g/100 g) and is adjudicated:")
            print(f"  why: {primary['adjudication'].split('. ')[0]}.")
    else:
        print(f"\n  VERDICT: ADOPTED — both fit the label and agree on {len(agree)} structural components")


def main(argv):
    if not SOLUTIONS.is_dir():
        print("no local solutions/ directory — nothing to compare (workings are gitignored)")
        return 0

    if len(argv) > 1:
        slugs = argv[1:]
    else:
        slugs = sorted(
            p.name[: -len(".primary.json")] for p in SOLUTIONS.glob("*.primary.json")
        )

    if not slugs:
        print("no local *.primary.json found in solutions/ — nothing to compare")
        return 0

    for slug in slugs:
        compare(slug)

    for n in notes:
        print(f"note  {n}")
    if errors:
        print()
        for e in errors:
            print(f"ERROR {e}")
        return 1
    print("\nsecond opinion: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
