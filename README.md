# ReversedRecipes

Clone recipes reverse-engineered from published nutrition facts, ingredient
lists and mass balance — then validated back against the label.

**Live site:** https://p4tches.github.io/ReversedRecipes/

## How it works

No build step. `index.html` loads `assets/app.js`, which fetches
`recipes/index.json`, then fetches each listed recipe and renders it in the
browser. Routing is hash-based (`#/stouffers-mac-and-cheese`), so deep links
work on GitHub Pages without a 404 handler.

Every recipe is a plain **`schema.org/Recipe` JSON-LD** document, so the same
file can be embedded in a page, validated with Google's Rich Results Test, or
imported by any recipe app.

```
index.html            app shell
assets/app.js         fetches + renders recipes, injects JSON-LD for crawlers
assets/style.css      light/dark theme, print styles
recipes/index.json    manifest: list of recipe filenames
recipes/*.json        one schema.org/Recipe per file
```

## Adding a recipe

**Read [`AGENTS.md`](AGENTS.md) first** — it is the full system prompt for the
job: how to harvest a label, how to solve the composition by mass balance, how
to validate, and the exact JSON contract. Validate before committing:

```bash
python3 scripts/check.py
```

Short version:

1. Drop a file into `recipes/`, e.g. `recipes/oreo-cheesecake.json`, containing
   a valid `schema.org/Recipe` object. Only `name`, `recipeIngredient` and
   `recipeInstructions` are strictly required; the page also renders
   `description`, `recipeCategory`, `keywords`, `prepTime`/`cookTime`/
   `totalTime` (ISO 8601), `recipeYield`, `tool`, `nutrition` and `comment`.
2. Add the filename to `recipes/index.json`:

   ```json
   { "recipes": ["stouffers-mac-and-cheese.json", "oreo-cheesecake.json"] }
   ```
3. Commit and push to `main`. Pages redeploys in about a minute.

The file name (minus `.json`) is the URL slug. Instructions can be a flat list
of `HowToStep`s or grouped into `HowToSection`s with `name` + `itemListElement`.

## Local preview

```bash
python3 -m http.server 8000
# http://localhost:8000
```

`file://` won't work — browsers block `fetch` on local files.

## Recipe field notes

- `nutrition` is per the labeled serving. schema.org's `NutritionInformation`
  has no calcium/potassium/trans-fat fields, so those go in `comment`.
- Ingredient strings are parsed for a leading amount and a trailing
  parenthetical note; anything else is shown as-is.
- `comment` shows up in a "How close is it?" panel — use it for the
  model-vs-label validation.
- `isBasedOn` lists the label sources you actually read (usually Wayback
  captures of the brand page); the page renders them as "Label sources".
- `scripts/check.py` enforces the property whitelist, manifest sync, ISO
  durations, instruction shape and an Atwater sanity check.

## Current recipes

| Recipe | Source label | Fit |
|---|---|---|
| STOUFFER'S Macaroni & Cheese | 143 kcal / 6.2 g fat / 15.3 g carb / 372 mg Na per 100 g | all macros within label rounding |
