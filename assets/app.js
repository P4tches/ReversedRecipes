/* ReversedRecipes — reads schema.org/Recipe JSON-LD at runtime and renders it.
   No build step: drop a JSON file in recipes/, add its filename to
   recipes/index.json, commit. */

const MANIFEST = "recipes/index.json";

const state = { list: [], bySlug: new Map(), loaded: false };
const app = document.getElementById("app");

/* ------------------------------------------------ utils */

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));

// schema.org properties may be a string or an array of strings
const first = (v) => (Array.isArray(v) ? v[0] ?? "" : v ?? "");

// P2DT3H5M -> "2 days 3 hr 5 min"
function dur(iso) {
  if (!iso) return "";
  const m = /^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/.exec(iso.trim());
  if (!m) return iso;
  let [, d, h, mi, s] = m.map((x) => (x ? parseInt(x, 10) : 0));
  h += d * 24;
  const out = [];
  if (h) out.push(`${h} hr`);
  if (mi) out.push(`${mi} min`);
  if (s && !out.length) out.push(`${s} sec`);
  return out.join(" ") || "0 min";
}

// "270 g elbow macaroni (about 2 1/2 cups)" -> {amount, item, note}
function splitIngredient(text) {
  let amount = "", rest = String(text), note = "";
  const m = /^([\d][\d\s/.,\u2013-]*?\s*(?:g|kg|mg|ml|mL|L|liters?|cups?|tbsp|tsp|tablespoons?|teaspoons?|oz|lbs?|pounds?|pinch(?:es)?|cloves?|slices?|cans?))\b/.exec(rest);
  if (m) { amount = m[1].trim(); rest = rest.slice(m[0].length).trim(); }
  const m2 = /\s*\(([^)]*)\)\s*$/.exec(rest);
  if (m2) { note = m2[1]; rest = rest.slice(0, m2.index).replace(/[\s,]+$/, ""); }
  return { amount, item: rest, note };
}

const slugOf = (file) => file.replace(/\.json$/i, "");

// "13.9 grams" -> "14 g", "321 calories" -> "321 cal"
const short = (v) =>
  String(v ?? "")
    .replace(/\s*calories/i, " cal")
    .replace(/\s*grams/i, " g")
    .replace(/\s*milligrams/i, " mg");

/* ------------------------------------------------ data */

async function getJSON(url) {
  const res = await fetch(url, { cache: "no-cache" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText} — ${url}`);
  return res.json();
}

async function ensureLoaded() {
  if (state.loaded) return;
  const manifest = await getJSON(MANIFEST);
  const files = Array.isArray(manifest) ? manifest : manifest.recipes || [];
  const recipes = await Promise.all(
    files.map(async (file) => {
      try {
        return { slug: slugOf(file), data: await getJSON(`recipes/${file}`) };
      } catch (err) {
        console.warn("could not load", file, err);
        return null;
      }
    })
  );
  state.list = recipes.filter(Boolean).sort((a, b) =>
    first(a.data.name).localeCompare(first(b.data.name))
  );
  for (const r of state.list) state.bySlug.set(r.slug, r);
  state.loaded = true;
}

/* ------------------------------------------------ routes */

function currentSlug() {
  const m = /^#\/(.+)$/.exec(location.hash);
  return m ? decodeURIComponent(m[1]).replace(/\/$/, "") : "";
}

async function route() {
  try {
    await ensureLoaded();
  } catch (err) {
    app.innerHTML = `<section class="hero"><h1>Couldn't load recipes</h1>
      <p>${esc(err.message)}</p>
      <p>If you opened this file directly, serve it over HTTP instead
      (<code>python3 -m http.server</code>) — browsers block <code>fetch</code> on <code>file://</code>.</p></section>`;
    return;
  }
  document.querySelectorAll("script[data-injected-jsonld]").forEach((n) => n.remove());
  const slug = currentSlug();
  const recipe = slug ? state.bySlug.get(slug) : null;
  if (slug && !recipe) return renderNotFound(slug);
  if (recipe) renderRecipe(recipe);
  else renderIndex();
  window.scrollTo({ top: 0 });
}

/* ------------------------------------------------ views */

function renderIndex() {
  const n = state.list.length;
  document.title = "ReversedRecipes — clone recipes reverse-engineered from labels";
  app.innerHTML = `
    <section class="hero">
      <h1>${n} reverse-engineered recipe${n === 1 ? "" : "s"}</h1>
      <p>Clone recipes reconstructed from published nutrition facts, ingredient
      lists and mass balance — then validated back against the label.</p>
      <input id="filter" class="filter" type="search" placeholder="Filter by name or keyword…"
             aria-label="Filter recipes" autocomplete="off">
    </section>
    <section class="grid" id="grid">${state.list.map(card).join("")}</section>
    <p class="empty" id="empty" hidden>Nothing matches that filter.</p>
  `;

  const input = document.getElementById("filter");
  const grid = document.getElementById("grid");
  const empty = document.getElementById("empty");
  if (state.list.length < 2) input.hidden = true;

  input.addEventListener("input", () => {
    const q = input.value.trim().toLowerCase();
    let shown = 0;
    for (const card of grid.children) {
      const hit = !q || card.dataset.search.includes(q);
      card.hidden = !hit;
      if (hit) shown++;
    }
    empty.hidden = shown > 0;
  });
}

function card(r) {
  const d = r.data;
  const nut = d.nutrition || {};
  const meta = [
    short(nut.calories),
    nut.proteinContent ? `${short(nut.proteinContent)} protein` : "",
    first(d.totalTime) ? dur(first(d.totalTime)) : "",
  ].filter(Boolean).join(" · ");
  const haystack = [
    first(d.name), first(d.description), first(d.recipeCategory),
    ...(d.keywords || []), ...(d.recipeIngredient || []),
  ].join(" ").toLowerCase();

  const desc = first(d.description);

  return `<a class="card" href="#/${esc(r.slug)}" data-search="${esc(haystack)}">
    <span class="card-kicker">${esc(first(d.recipeCategory) || "Recipe")}</span>
    <h2>${esc(d.name)}</h2>
    <p>${esc(desc)}</p>
    <span class="card-meta">${esc(meta)}</span>
  </a>`;
}

// long archive URLs -> readable label
function shortSource(url) {
  try {
    const u = new URL(url);
    const inner = u.searchParams.get("url") || "";
    const bits = [u.hostname.replace(/^www\./, "")];
    if (/archive\.org$/.test(u.hostname) && inner) {
      bits.push(new URL(inner).pathname.replace(/\/$/, "").split("/").pop());
    } else {
      bits.push(u.pathname.replace(/\/$/, "").split("/").pop() || "");
    }
    return bits.filter(Boolean).join(" / ");
  } catch {
    return url;
  }
}

function renderNotFound(slug) {
  document.title = "Not found — ReversedRecipes";
  app.innerHTML = `<section class="hero">
    <h1>No recipe called “${esc(slug)}”</h1>
    <p><a href="#/">Back to all recipes</a></p></section>`;
}

function renderRecipe({ slug, data: d }) {
  const name = first(d.name);
  document.title = `${name} — ReversedRecipes`;
  const nut = d.nutrition || {};

  const stats = [
    ["Prep", dur(first(d.prepTime)) || "—"],
    ["Cook", dur(first(d.cookTime)) || "—"],
    ["Total", dur(first(d.totalTime)) || "—"],
    ["Yield", first(d.recipeYield) || "—"],
  ].map(([k, v]) => `<div class="stat"><span>${k}</span>${esc(v)}</div>`).join("");

  const ingredients = (d.recipeIngredient || []).map((raw) => {
    const { amount, item, note } = splitIngredient(raw);
    return `<li><label><input type="checkbox">
      <span class="amount">${esc(amount)}</span>
      <span class="item">${esc(item)}${note ? `<em>${esc(note)}</em>` : ""}</span>
    </label></li>`;
  }).join("");

  let stepNo = 0;
  const method = (d.recipeInstructions || []).map((node) => {
    if (node["@type"] === "HowToSection") {
      const head = node.name ? `<h3>${esc(node.name)}</h3>` : "";
      const steps = (node.itemListElement || []).map((s) => {
        stepNo++;
        return `<li><span class="num">${stepNo}</span><p>${esc(s.text)}</p></li>`;
      }).join("");
      return head + steps;
    }
    stepNo++;
    return `<li><span class="num">${stepNo}</span><p>${esc(node.text)}</p></li>`;
  }).join("");

  const NUT_ROWS = [
    ["servingSize", "Serving"], ["calories", "Calories"], ["fatContent", "Total fat"],
    ["saturatedFatContent", "Saturated fat"], ["cholesterolContent", "Cholesterol"],
    ["sodiumContent", "Sodium"], ["carbohydrateContent", "Carbohydrate"],
    ["fiberContent", "Fiber"], ["sugarContent", "Sugars"], ["proteinContent", "Protein"],
  ];
  const nutrition = NUT_ROWS.filter(([k]) => nut[k])
    .map(([k, label]) => `<tr><th>${label}</th><td>${esc(nut[k])}</td></tr>`).join("");

  const tools = (d.tool || []).map((t) => `<li>${esc(t.name ?? t)}</li>`).join("");
  const tags = (d.keywords || []).map((k) => `<li>${esc(k)}</li>`).join("");
  const note = d.comment
    ? `<aside class="note"><h2>How close is it?</h2><p>${esc(d.comment)}</p></aside>`
    : "";
  const sources = []
    .concat(d.isBasedOn || [])
    .concat(d.url || [])
    .filter(Boolean)
    .map(String);
  const desc = first(d.description);

  app.innerHTML = `<article class="recipe">
    <p class="back"><a href="#/">← All recipes</a></p>
    <h1>${esc(name)}</h1>
    ${desc ? `<p class="lede">${esc(desc)}</p>` : ""}
    <div class="stats">${stats}</div>
    <div class="cols">
      <section class="panel">
        <h2>Ingredients</h2>
        <ul class="ingredients">${ingredients}</ul>
        <p class="hint">Tick items off as you go. Gram amounts are the recipe; volumes are approximations.</p>
      </section>
      <section class="panel">
        <h2>Method</h2>
        <ol class="method">${method}</ol>
      </section>
    </div>
    <div class="cols">
      <section class="panel">
        <h2>Nutrition</h2>
        <table class="nutrition">${nutrition}</table>
      </section>
      <section class="panel">
        <h2>Equipment</h2>
        <ul class="tools">${tools || "<li>None specified</li>"}</ul>
        <ul class="tags">${tags}</ul>
      </section>
    </div>
    ${note}
    ${sources.length ? `<p class="hint">Label source${sources.length > 1 ? "s" : ""}: ${sources
      .map((u, i) => `<a href="${esc(u)}">${esc(shortSource(u))}</a>`)
      .join(" · ")}</p>` : ""}
  </article>`;

  // keep the machine-readable version available for crawlers that run JS
  const ld = document.createElement("script");
  ld.type = "application/ld+json";
  ld.dataset.injectedJsonld = "1";
  ld.textContent = JSON.stringify(d);
  document.head.appendChild(ld);
}

/* ------------------------------------------------ boot */

window.addEventListener("hashchange", route);
window.addEventListener("DOMContentLoaded", route);
