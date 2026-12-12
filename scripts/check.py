#!/usr/bin/env python3
"""Structural validator for recipes/*.json — run before committing.

    python3 scripts/check.py

Checks: JSON validity, manifest/disk sync, slug == filename, required
schema.org/Recipe fields, ISO 8601 durations, instruction shape, the
NutritionInformation property whitelist, and an Atwater sanity check.
Exit code 1 on errors, 0 on warnings only.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECIPES = ROOT / "recipes"
MANIFEST = RECIPES / "index.json"
SOLUTIONS = ROOT / "solutions"

ISO_DUR = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")

RECIPE_PROPS = {
    "@context", "@type", "name", "alternateName", "description",
    "recipeCategory", "recipeCuisine", "keywords", "prepTime", "cookTime",
    "totalTime", "recipeYield", "tool", "recipeIngredient",
    "recipeInstructions", "nutrition", "comment", "isBasedOn", "url", "image",
    "author", "datePublished", "dateModified", "license", "suitableForDiet",
    "mainEntityOfPage", "citation", "identifier", "about", "inLanguage",
}

NUTRITION_PROPS = {
    "@type", "servingSize", "calories", "carbohydrateContent",
    "cholesterolContent", "fatContent", "fiberContent", "proteinContent",
    "saturatedFatContent", "sodiumContent", "sugarContent",
    "transFatContent", "unsaturatedFatContent",
}
# deliberately absent from schema.org: calciumContent, potassiumContent, etc.

STEP_PROPS = {"@type", "text", "name", "url", "image"}
SECTION_PROPS = {"@type", "name", "itemListElement"}
TOOL_PROPS = {"@type", "name", "requiredQuantity"}

REQUIRED = ["@context", "@type", "name", "recipeIngredient", "recipeInstructions"]

errors, warnings = [], []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def num_from(value):
    """'13.9 grams' / '840 milligrams' / '321 calories' -> float."""
    m = re.search(r"-?\d+(?:\.\d+)?", str(value))
    return float(m.group()) if m else None


def check_props(obj, allowed, where, strict=False):
    for key in obj:
        if key not in allowed:
            (err if strict else warn)(
                f"{where}: property '{key}' is not valid schema.org here"
            )


def check_duration(value, where):
    if value is None:
        return
    if not isinstance(value, str) or not ISO_DUR.match(value.strip()):
        err(f"{where}: '{value}' is not an ISO 8601 duration (e.g. PT45M)")


def check_recipe(path, data):
    where = path.name

    if not isinstance(data, dict):
        err(f"{where}: top level must be an object")
        return

    missing = [k for k in REQUIRED if not data.get(k)]
    if missing:
        err(f"{where}: missing required {', '.join(missing)}")

    if data.get("@context") not in ("https://schema.org", "http://schema.org"):
        err(f"{where}: @context should be https://schema.org")
    if data.get("@type") != "Recipe":
        err(f"{where}: @type must be 'Recipe'")

    check_props(data, RECIPE_PROPS, where, strict=False)

    for key in ("prepTime", "cookTime", "totalTime"):
        check_duration(data.get(key), f"{where}.{key}")

    if isinstance(data.get("keywords"), str):
        warn(f"{where}.keywords: prefer an array of strings")

    ings = data.get("recipeIngredient") or []
    if not isinstance(ings, list) or not all(isinstance(i, str) for i in ings):
        err(f"{where}.recipeIngredient: must be an array of strings")
    else:
        for i, ing in enumerate(ings):
            if not re.match(r"^[\d]", ing.strip()):
                warn(f"{where}.recipeIngredient[{i}]: does not start with an amount — '{ing[:40]}'")

    nodes = data.get("recipeInstructions") or []
    if not isinstance(nodes, list) or not nodes:
        err(f"{where}.recipeInstructions: must be a non-empty array")
        nodes = []
    total_steps = 0
    for i, node in enumerate(nodes):
        if not isinstance(node, dict):
            err(f"{where}.recipeInstructions[{i}]: must be an object")
            continue
        kind = node.get("@type")
        if kind == "HowToSection":
            check_props(node, SECTION_PROPS, f"{where}.recipeInstructions[{i}]")
            steps = node.get("itemListElement") or []
            if not node.get("name"):
                warn(f"{where}.recipeInstructions[{i}]: section without a name")
            if not steps:
                err(f"{where}.recipeInstructions[{i}]: empty section")
        elif kind == "HowToStep":
            check_props(node, STEP_PROPS, f"{where}.recipeInstructions[{i}]")
            steps = [node]
        else:
            err(f"{where}.recipeInstructions[{i}]: @type must be HowToSection or HowToStep")
            continue
        for j, step in enumerate(steps):
            if not isinstance(step, dict) or not step.get("text"):
                err(f"{where}.recipeInstructions[{i}][{j}]: step needs 'text'")
                continue
            check_props(step, STEP_PROPS, f"{where}.recipeInstructions[{i}][{j}]")
            total_steps += 1
    if nodes and total_steps == 0:
        err(f"{where}: no instruction steps found")

    for i, tool in enumerate(data.get("tool") or []):
        if not isinstance(tool, dict):
            err(f"{where}.tool[{i}]: must be an object")
            continue
        if tool.get("@type") != "HowToTool":
            err(f"{where}.tool[{i}]: @type must be HowToTool")
        check_props(tool, TOOL_PROPS, f"{where}.tool[{i}]")
        if not tool.get("name"):
            err(f"{where}.tool[{i}]: missing name")

    nut = data.get("nutrition")
    if nut:
        if not isinstance(nut, dict):
            err(f"{where}.nutrition: must be an object")
        else:
            if nut.get("@type") != "NutritionInformation":
                err(f"{where}.nutrition: @type must be NutritionInformation")
            for key in nut:
                if key not in NUTRITION_PROPS:
                    err(
                        f"{where}.nutrition: '{key}' is not a schema.org "
                        "NutritionInformation property (put it in comment instead)"
                    )
            if not nut.get("servingSize"):
                warn(f"{where}.nutrition: no servingSize — readers cannot scale it")
            kcal = num_from(nut.get("calories"))
            fat = num_from(nut.get("fatContent"))
            carb = num_from(nut.get("carbohydrateContent"))
            prot = num_from(nut.get("proteinContent"))
            if None not in (kcal, fat, carb, prot) and kcal:
                atwater = 9 * fat + 4 * carb + 4 * prot
                if abs(atwater - kcal) / kcal > 0.12:
                    warn(
                        f"{where}.nutrition: macros imply {atwater:.0f} kcal "
                        f"but calories say {kcal:.0f} (>{12}% off)"
                    )

    if not data.get("isBasedOn"):
        warn(f"{where}: no isBasedOn — record where the label came from")
    if not data.get("comment"):
        warn(f"{where}: no comment — where is the model-vs-label validation?")


SOLUTION_PROPS = {
    "slug", "role", "estimator", "spec_set", "per100g", "back_calc",
    "constraints_met", "constraints_failed", "implied_order", "label_order",
    "targets", "increments", "assumptions", "adjudication", "notes",
    "water_by_difference_g",
}


def check_solutions(slug):
    """A published recipe needs a primary and a review solution alongside it."""
    if not SOLUTIONS.is_dir():
        return  # local-only workings; absent in a fresh clone is expected
    primary = SOLUTIONS / f"{slug}.primary.json"
    review = SOLUTIONS / f"{slug}.review.json"
    if not primary.exists() and not review.exists():
        # only nag if the author is keeping workings at all
        others = list(SOLUTIONS.glob("*.primary.json"))
        if others:
            warn(f"{slug}: no solutions/{slug}.primary.json — see AGENTS.md §3.5")
        return
    for path in (primary, review):
        if not path.exists():
            err(f"solutions/{path.name}: missing — a pair is required")
            continue
        try:
            sol = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            err(f"solutions/{path.name}: invalid JSON — {exc}")
            continue
        unknown = set(sol) - SOLUTION_PROPS
        if unknown:
            warn(f"solutions/{path.name}: unknown keys {sorted(unknown)}")
        if sol.get("slug") != slug:
            err(f"solutions/{path.name}: slug should be '{slug}'")
        amounts = sol.get("per100g") or {}
        if abs(sum(amounts.values()) - 100) > 0.5:
            err(f"solutions/{path.name}: per100g sums to {sum(amounts.values()):.2f} g")
        if not sol.get("spec_set"):
            err(f"solutions/{path.name}: missing spec_set (needed to verify the fit)")
    if primary.exists() and review.exists():
        try:
            if not json.loads(primary.read_text(encoding="utf-8")).get("adjudication"):
                warn(f"{slug}: no adjudication recorded in the primary solution")
        except json.JSONDecodeError:
            pass
    return

def main():
    if not RECIPES.is_dir():
        print("no recipes/ directory", file=sys.stderr)
        return 1

    on_disk = {p.name for p in RECIPES.glob("*.json") if p.name != "index.json"}

    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"recipes/index.json: {exc}", file=sys.stderr)
        return 1
    listed = manifest if isinstance(manifest, list) else manifest.get("recipes", [])
    if not isinstance(listed, list):
        err("index.json: 'recipes' must be an array")

    for name in listed:
        if name not in on_disk:
            err(f"index.json lists '{name}' but recipes/{name} does not exist")
    for name in sorted(on_disk - set(listed)):
        err(f"recipes/{name} exists but is not listed in recipes/index.json")
    if len(listed) != len(set(listed)):
        err("index.json contains duplicate entries")

    for name in sorted(on_disk):
        path = RECIPES / name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            err(f"{name}: invalid JSON — {exc}")
            continue
        check_recipe(path, data)
        if isinstance(data, dict) and data.get("@type") == "Recipe":
            if not re.match(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", path.stem):
                warn(f"{name}: slug is not kebab-case")
            check_solutions(path.stem)

    for w in warnings:
        print(f"warn  {w}")
    for e in errors:
        print(f"ERROR {e}")

    status = f"{len(on_disk)} recipe(s) checked"
    if errors:
        print(f"\n{status}: {len(errors)} error(s), {len(warnings)} warning(s)")
        return 1
    print(f"\n{status}: OK ({len(warnings)} warning(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
