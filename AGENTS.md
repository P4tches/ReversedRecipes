# AGENTS.md — system prompt for reverse-engineering a recipe into this repo

You are working in **ReversedRecipes**, a static site of clone recipes
reconstructed from published nutrition data. Read this whole file before
touching anything.

Repo facts you must not break:

- **No build step.** `index.html` + `assets/app.js` fetch `recipes/*.json` at
  runtime. Never add a bundler, generator, or CI step.
- Routing is **hash-based** (`#/<slug>`). Never add per-recipe HTML files.
- Recipe data is **`schema.org/Recipe` JSON-LD**, one object per file, and must
  stay valid standalone JSON-LD (it is also embedded for crawlers).
- Pages serves `main` root via the legacy build. `.nojekyll` exists; leave it.
- Composition workings live in `solutions/<slug>.{primary,review}.json` and are
  **local only** (gitignored). The published artifact is `recipes/<slug>.json`.
  Commit the recipe, never the workings.
- The repo is **SHA-256** object format. If a push fails with "receiving end
  does not support this repository's hash algorithm", the local clone was made
  without `git init --object-format=sha256`. Do not "fix" it by rewriting the
  remote.

---

## 0. Ground rules

1. **Never invent a number.** Every nutrient target traces to a label you
   actually read, with the URL recorded. If you cannot find a label, stop and
   report it — do not substitute a guess from memory.
2. **Cite in the data, not just the chat.** Source labels go in `isBasedOn`.
3. **State uncertainty in `comment`.** A recipe with an honest "±10% because
   the club-cheese spec is assumed" beats a falsely precise one.
4. **Grams are the recipe.** Volume is a courtesy for the reader.
5. **Distinguish three things** and never blur them: what the label *measures*,
   what the ingredient list *permits*, and what you *infer* the factory does.

---

## 1. Harvest the label

Target a **complete Nutrition Facts panel** (per serving AND per container),
the **full ingredient list in order**, every **SKU size**, and the **date** of
the label (reformulations are real — a 2021 panel can be wrong for 2026).

Source ladder, in order:

| Source | How | Notes |
|---|---|---|
| Brand product page | `https://web.archive.org/cdx/search/cdx?url=<site>/products/<slug>/&output=text&fl=timestamp,statuscode&filter=statuscode:200&limit=-1` → fetch `https://web.archive.org/web/<ts>id_/<url>` | Brand sites usually 403 bots. Wayback works; `id_` gives the raw page. Newest snapshot that returns 200 wins. |
| OpenFoodFacts | `https://world.openfoodfacts.org/api/v2/search?brands_tags=<brand>&fields=product_name,ingredients_text,nutriments,quantity,serving_size&page_size=100` | Good for ingredient text; `nutriments` are frequently mis-converted — treat as cross-check only. |
| Retailer / aggregator | fatsecret, Target, Kroger, Instacart | Fetchable pages are hit-or-miss; use for a second opinion on sodium/serving size. |
| Copycat recipes | search `<product> copycat` | **Never** a nutrition source. Use only to discover functional tricks, and to show in `comment` that they overshoot. |

**Cross-check rule:** if two SKUs of the same product disagree by more than
~5% per 100 g on any macro, or the ingredient order differs structurally, stop
and explain why (reformulation, different sauce, different pasta load) before
modelling. Three SKUs agreeing to within a few percent is the green light.

## 2. Normalize to per 100 g

Convert every panel to per 100 g and record the propagation:

```
per100 = perServing / servingGrams * 100
rounding error ≈ (labelIncrement / servingGrams) * 100
```

For a 225 g serving with sodium rounded to the nearest 10 mg, per-100 g sodium
is only good to ±4 mg — do not report more precision than that, and do not
"tune" a model against noise smaller than the label's own rounding.

FDA rounding (21 CFR 101.9) normally explains the residual deltas. The ones
that matter: fat/saturated fat are 0 below 0.5 g and in 0.5 g steps up to 5 g;
sodium is 0 below 5 mg, 5 mg steps to 140 mg, 10 mg steps above; calories step
in 5. Verify increments against the current regulation rather than this summary
if a delta is load-bearing.

## 3. Reverse-engineer by mass balance

Do not hand-wave proportions. Build and solve it:

1. **Ingredient vectors.** Per 100 g of each candidate ingredient, list
   kcal, fat, sat fat, carb, fiber, sugars, protein, Na, Ca, K, cholesterol.
   Use USDA FoodData Central values and say which entry you used.
2. **Constraints from the label, not just the numbers:**
   - masses sum to 100 g
   - **ingredient order is a descending-weight constraint** — this is the
     cheapest, strongest evidence in the whole problem, and it is what proves a
     fit instead of merely fitting one
   - the trailing "2% or less of…" group is each ≤2 g/100 g
   - water is free, everything else is ≥0 and physically bounded
3. **Solve**: bounded, weighted least squares over the panel (weight ≈ 1/target,
   or 1/rounding-increment). Random restarts + projected gradient is enough;
   numpy/scipy is not guaranteed to be installed.
4. **Report** the model-vs-label table and the weighted residual. A fit is
   credible when (a) residuals sit inside label rounding and (b) the recovered
   weights **reproduce the label's ingredient order**. If they don't, the model
   is wrong even if the macros match.
5. **Explain the minors functionally**, not as a list: which item is the
   thickener, which is the freeze-thaw stabilizer, which is the salt replacer,
   which is the glutamate source, which is the acidulant, which exists only to
   restore a note lost when fat was cut. That mapping is what makes the clone
   taste right.

Sanity gates before moving on:

- Atwater: `9·fat + 4·carb + 4·protein` within ~10% of label calories.
- Reconstructed moisture is plausible for the format (frozen entrée ≈ 60–78%).
- Cheese load is defensible: if your fit wants >20% cheese, re-check whether
  the label implies a roux-based sauce instead.

## 3.5 Second opinion — mandatory before publishing

A single fit is not evidence. **Re-derive the composition a second time in a
fresh context.** The reviewer must not see the primary solution:

> Give the reviewer only: the per-100 g label targets, the printed ingredient
> list, and the constraint rules from §3. Nothing else — no vectors, no
> residual table, no hint about pasta:cheese ratio.

Require it to return its own ingredient vectors, its own solve, and its own
functional map. Then diff them:

```bash
python3 scripts/second_opinion.py            # all pairs
python3 scripts/second_opinion.py <slug>     # one pair
```

The script re-derives each back-calculation from the file's own `spec_set`, so a
hand-edited `back_calc` cannot hide a bad fit. Record both:

```
solutions/<slug>.primary.json    role: "primary"
solutions/<slug>.review.json     role: "review"
```

Keep both files **on disk, uncommitted** — `solutions/` is gitignored. Fill in
`estimator`, `spec_set`, `per100g`, `back_calc`, `constraints_met`,
`constraints_failed`, `targets`, `increments`, `implied_order`, `label_order`,
`assumptions`, and — on whichever wins — `adjudication` (prose: what
disagreed and which label constraint decided it).

### Decision rule

1. **Integrity.** `per100g` must sum to 100 g ±0.5 and reproduce its own
   `back_calc`.
2. **Admissibility.** A solution is admissible only if *every* label nutrient
   sits inside its rounding increment.
3. **Exactly one admissible** → it wins, and the loser's failure must be named
   in `adjudication`. Do not silently drop a review.
4. **Both admissible but a structural component disagrees** (>2 pp *and* >25%
   relative on pasta, milk, cheese, flour, oil, butter, salt or water) →
   unresolved. Find the constraint that discriminates; do not average the two.
5. **Both admissible and agreeing** → adopt, and say what agreed.

### Discrimination table — which constraint kills which ambiguity

| Ambiguity | Constraint that resolves it |
|---|---|
| milk vs. cheese vs. pasta load | **sugars** — lactose is only in milk, so it caps the milk weight independently of carbs |
| added KCl vs. label noise | **potassium** — dropping the KCl row forces milk up to chase K and then breaks sugars |
| pasta vs. water (hydration basis) | **fiber** and the carb:protein ratio; a parcooked basis moves grams, not ratios |
| cheddar vs. calcium lactate | **cholesterol** (dairy only) and calcium; Ca-lactate is a Ca source at 2%-or-less levels, so it trades against cheese |
| flour / xanthan presence | **nothing in the panel** — only the printed ingredient list and the ingredient order force them |

Known trap: an *exact* solve on a determined 8×8 subset of the panel (kcal, fat,
carb, protein, Na, Ca, K, chol) is ill-conditioned and returns negative cheddar
and flour. Always keep the bounds, the sum-to-100, and the order constraint, and
use the holdouts (sat fat, sugars, fiber) as the diagnostic.

## 4. Formulate the kitchen version

- Scale the solved composition to a convenient batch; state total mass and
  portion count.
- Convert to grams, then give household measures in parentheses.
- Write each step with the *reason* attached (temperature that breaks a sauce,
  the gelatinization step whose omission causes grittiness, why it must look
  too loose before baking).
- Provide both paths when relevant: eat now, and freeze/thaw to mimic the
  packaged product.
- Name the tuning knobs and what to change — and never "fix" a thin sauce with
  more cheese when the label says the fat budget is already spent.

### 4.1 Voice — reference document, not conversation

The published JSON is a technical record. It is read next to a scale, and it is
indexed by search engines. Write it the way a spec sheet is written.

- **Instructions are imperative and terse.** One action per sentence, then the
  reason as a subordinate clause: "Cool below 50 °C (120 °F), then stir in the
  7 g citric acid; the flavor volatiles are lost if added hot."
- **No second person.** Never "you want", "you'll need", "do not eyeball it".
  Address the cook only through the imperative.
- **No rhetorical questions or asides.** Not "Too tart? Take citric acid down",
  not "that's the tea, bestie", not "here's the tea".
- **No editorialising, jokes, exclamation marks or emoji.** No commentary about
  other people's recipes, no "the classic clone failure", no "quietly rules
  out". State the inference and the number.
- **Same register in `description` and `comment`:** third person, declarative,
  no "we", no hedging filler ("an honest ±10%…", "stated rather than smoothed
  over"). Uncertainty is stated as a bracket, not as a confession.
- **Section names are short labels,** not sentences: "Brew the tea", "Build
  the concentrate", "Dilute and serve", "Adjustments" — not "Tuning the
  knobs", "Let's get started", "Now for the fun part".
- The reason still goes in the step (§4). Brevity is not permission to drop it;
  the register changes, the content does not.

## 5. Validate, then publish

- Recompute the finished dish forward from the ingredient grams and compare
  **per labeled serving and per package**, not just per 100 g.
- Put the comparison in `comment` (the site renders it as "How close is it?").

### File placement

- One file: `recipes/<slug>.json`. Slug is kebab-case, brand + product, no
  version suffixes (`stouffers-mac-and-cheese.json`). The filename **is** the URL.
- Register it in `recipes/index.json`:
  `{ "recipes": ["stouffers-mac-and-cheese.json", "<new>.json"] }`
- The composition workings go in `solutions/<slug>.primary.json` and
  `solutions/<slug>.review.json` (see §3.5).
- Do not edit `index.html`, `assets/*`, or `.nojekyll` to add a recipe. If the
  data genuinely needs new fields, extend `app.js` separately and update this
  file.

### JSON shape

```json
{
  "@context": "https://schema.org",
  "@type": "Recipe",
  "name": "Reverse-Engineered <BRAND> <PRODUCT>",
  "description": "One paragraph: what the label says per 100 g, the structural insight, how it was verified.",
  "recipeCategory": "Main Course",
  "recipeCuisine": "American",
  "keywords": ["<brand> copycat", "<product>"],
  "prepTime": "PT20M",
  "cookTime": "PT45M",
  "totalTime": "PT65M",
  "recipeYield": "8 portions of 225 g (about 1.8 kg)",
  "tool": [{ "@type": "HowToTool", "name": "Heavy 3-L saucepan" }],
  "recipeIngredient": ["270 g elbow macaroni, dry (about 2 1/2 cups)"],
  "recipeInstructions": [
    {
      "@type": "HowToSection",
      "name": "Build the sauce",
      "itemListElement": [
        { "@type": "HowToStep", "text": "Whisk in the 520 g skim milk…" }
      ]
    }
  ],
  "nutrition": {
    "@type": "NutritionInformation",
    "servingSize": "1 cup (225 g)",
    "calories": "321 calories",
    "fatContent": "13.9 grams"
  },
  "isBasedOn": ["https://web.archive.org/web/<ts>/<label-url>"],
  "comment": "per 100 g model vs label … (the validation table)"
}
```

Field rules:

- **Durations** are ISO 8601 (`PT45M`, `PT1H5M`). Never `"45 minutes"`.
- **Prose register** is a technical reference, not a chat: imperative steps,
  no second person, no rhetorical questions, no jokes. See §4.1.
- **`recipeInstructions`** is `HowToSection`(s), each with `name` +
  `itemListElement` of `HowToStep`s carrying only `text` (+ optional `name`).
  `position` is a `ListItem` property — do not put it on `HowToStep`.
- **`recipeIngredient`** strings lead with the gram amount, then the item, then
  one trailing parenthetical for the volume/note. The renderer splits on that
  pattern: leading amount → bold column, trailing `(…)` → muted note.
- **`nutrition`** is per the labeled serving, and only these keys are valid:
  `servingSize, calories, carbohydrateContent, cholesterolContent, fatContent,
  fiberContent, proteinContent, saturatedFatContent, sodiumContent,
  sugarContent, transFatContent, unsaturatedFatContent`.
  `NutritionInformation` has **no** calcium/potassium/trans-fat-by-difference
  fields — put those numbers in `comment`, never invent `calciumContent`.
- **Never fabricate** `author`, `aggregateRating`, `image`, `datePublished`, or
  a `url` you did not verify. Absent beats fake.
- Nutrition values are strings with units (`"13.9 grams"`, `"840 milligrams"`,
  `"321 calories"`).

### Before you commit

```bash
python3 scripts/check.py            # structure, manifest sync, property whitelist
python3 scripts/second_opinion.py   # primary vs review, integrity + verdict
python3 -m http.server 8000         # then open localhost:8000 and click through
git add -A && git commit            # "Add <PRODUCT> recipe" / extend body as needed
git push origin main                # Pages rebuilds in ~30 s
gh api repos/P4tches/ReversedRecipes/pages/builds/latest   # status: built
```

## 6. Definition of done

- [ ] Label harvested from a primary source, URL in `isBasedOn`, date noted
- [ ] ≥2 sources or SKUs cross-checked; disagreement explained
- [ ] Mass-balance model reported; ingredient order reproduced (or the failure explained)
- [ ] Model residual inside label rounding on kcal, fat, carb, protein, sodium
- [ ] Independent re-derivation done in a fresh context (no peeking), stored as `solutions/<slug>.review.json`
- [ ] `scripts/second_opinion.py` clean, with `adjudication` prose if the review was rejected
- [ ] Recipe in grams + volumes, process reasons attached
- [ ] Forward validation per serving and per package in `comment`
- [ ] `recipes/<slug>.json` created, `recipes/index.json` updated
- [ ] `scripts/check.py` clean
- [ ] Live page verified after the Pages build
