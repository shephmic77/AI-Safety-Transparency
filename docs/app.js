const data = await (await fetch("data/site.json")).json();
const cats = data.categories;
const catName = Object.fromEntries(cats.map(c => [c.code, c.name]));
const X = data.excerpts;
const gapMap = {};
for (const g of data.gaps) if (g.verification === "confirmed gap") gapMap[`${g.model}|${g.subdomain}`] = g;
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const month = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", { month: "short", year: "numeric" });
const SHORT = {
  "Discrimination & Toxicity": "Discrimination & toxicity", "Privacy & Security": "Privacy & security",
  "Misinformation": "Misinfor­mation", "Malicious Actors & Misuse": "Malicious use",
  "Human-Computer Interaction": "Human interaction", "Socioeconomic & Environmental": "Socioeconomic & environmental",
  "AI System Safety, Failures & Limitations": "AI system safety & failures",
};

document.querySelectorAll("[data-stat]").forEach(el => {
  el.textContent = data.corpus[el.dataset.stat].toLocaleString("en-US");
});

// ---------- shared quote renderer ----------
function quote(e) {
  const tags = (e.kind === "evaluator" ? '<span class="tag ev">independent evaluator</span>' : "") +
    (e.evidence === "checkable result" ? '<span class="tag">reports a measured result</span>' : "");
  const t = /^[a-z]/.test(e.text) ? "..." + e.text : e.text;
  return `<blockquote><p>“${esc(t)}”</p><footer>${esc(e.doc)}, <a href="${esc(e.url)}" target="_blank" rel="noopener">page ${e.page}</a>${tags}</footer></blockquote>`;
}

// ---------- coverage grid ----------
const level = n => (n === 0 ? 0 : n === 1 ? 1 : n < 6 ? 2 : n < 15 ? 3 : 4);
const domains = [];
for (const c of cats) {
  const last = domains[domains.length - 1];
  if (last && last.name === c.domain) last.n++;
  else domains.push({ name: c.domain, n: 1 });
}
const table = document.getElementById("cov");
let html = '<colgroup><col>' + cats.map(() => '<col class="c">').join("") + "</colgroup>";
html += "<thead><tr><th></th>" +
  domains.map(d => `<th class="dom" colspan="${d.n}" scope="colgroup" title="${esc(d.name)}">${SHORT[d.name] || esc(d.name)}</th>`).join("") +
  "</tr><tr><th></th>" + cats.map(c => `<th class="code" scope="col" title="${esc(c.name)}">${c.code}</th>`).join("") +
  "</tr></thead><tbody>";
let prevDev = null;
for (const m of data.models) {
  const start = m.developer !== prevDev;
  prevDev = m.developer;
  html += `<tr class="${start ? "dev-start" : ""}"><th class="row" scope="row">${esc(m.model)}<small>${esc(m.developer)}, ${month(m.report_date)}${m.open_weights ? ", open weights" : ""}</small></th>`;
  for (const c of cats) {
    const key = `${m.model}|${c.code}`;
    const n = data.cells[key]?.n || 0;
    const gap = gapMap[key] ? " gap" : "";
    const label = `${m.model}, ${c.code} ${c.name}: ${n === 0 ? "not found" : n + " passage" + (n > 1 ? "s" : "")}${gap ? ", most other reports cover it" : ""}`;
    html += `<td><button class="cell${gap}" data-l="${level(n)}" data-key="${esc(key)}" aria-pressed="false" aria-label="${esc(label)}" title="${esc(label)}"></button></td>`;
  }
  html += "</tr>";
}
table.innerHTML = html + "</tbody>";

const detail = document.getElementById("detail");
let pressed = null;
function showCell(b, scroll) {
  if (pressed) pressed.setAttribute("aria-pressed", "false");
  b.setAttribute("aria-pressed", "true");
  pressed = b;
  const key = b.dataset.key;
  const [model, code] = key.split("|");
  const cell = data.cells[key];
  const m = data.models.find(x => x.model === model);
  let h = `<h3>${esc(model)}</h3><p class="cat">${code} ${esc(catName[code])}</p>`;
  if (!cell) {
    h += gapMap[key]
      ? `<p class="gapnote">Nothing about this risk was found in this report, even after a second keyword and similarity search. Most other reports in the grid do cover it.</p>`
      : `<p class="meta">No passage in this report was labeled with this risk.</p>`;
  } else {
    h += `<p class="meta">${cell.n} passage${cell.n > 1 ? "s" : ""} about this risk. The most relevant:</p>` +
      cell.ids.map(i => quote(X[i])).join("");
  }
  h += `<p class="foot-meta">${esc(model)}'s report covers ${m.covered} of the 24 categories. ${Math.round(m.checkable_share * 100)}% of its risk passages report a measured result.${m.eci ? ` Epoch capability score: ${m.eci}.` : ""}</p>`;
  detail.innerHTML = h;
  if (scroll && window.matchMedia("(max-width: 1100px)").matches) detail.scrollIntoView({ behavior: "smooth", block: "nearest" });
}
table.addEventListener("click", ev => { const b = ev.target.closest(".cell"); if (b) showCell(b, true); });
showCell(table.querySelector('[data-key="GPT-5|4.2"]') || table.querySelector(".cell"), false);

// ---------- browse by category ----------
const sel = document.getElementById("risk-select");
sel.innerHTML = domains.map(d => `<optgroup label="${esc(d.name)}">` +
  cats.filter(c => c.domain === d.name).map(c => `<option value="${c.code}">${c.code} ${esc(c.name)}</option>`).join("") +
  "</optgroup>").join("");
sel.value = "7.1";
const browse = document.getElementById("browse");
const who = e => `<p class="who"><strong>${esc(e.source)}</strong> on ${esc(e.model)}</p>`;
function showBrowse() {
  const list = (data.browse[sel.value] || []).map(i => X[i]);
  browse.innerHTML = list.length
    ? list.map(e => `<li>${who(e)}${quote(e)}</li>`).join("")
    : "<li>No document in our collection has a passage labeled with this risk. Try another category in the same group.</li>";
}
sel.addEventListener("change", showBrowse);
showBrowse();

// ---------- live search (runs the embedding model in the browser) ----------
const dim = data.search.dim;
const unpack = b64 => { const s = atob(b64); const a = new Int8Array(s.length); for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i) << 24 >> 24; return a; };
const V = unpack(data.search.vectors);
const status = document.getElementById("status"), results = document.getElementById("ask-results");
const input = document.getElementById("q");
let embedder = null, loading = null;

async function getEmbedder() {
  if (embedder) return embedder;
  if (!loading) {
    status.textContent = "Loading the search model (about 23 MB, first search only)...";
    loading = import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.0.2")
      .then(t => t.pipeline("feature-extraction", "Xenova/all-MiniLM-L6-v2"))
      .then(p => (embedder = p));
  }
  return loading;
}

function rank(mat, q, n) {
  const rows = mat.length / dim, out = [];
  for (let r = 0; r < rows; r++) { let s = 0; for (let k = 0; k < dim; k++) s += mat[r * dim + k] * q[k]; out.push([s / 127, r]); }
  return out.sort((a, b) => b[0] - a[0]).slice(0, n);
}

function keywordFallback(text) {
  const words = text.toLowerCase().match(/[a-z]{4,}/g) || [];
  return X.map((e, i) => [words.filter(w => e.text.toLowerCase().includes(w)).length, i])
    .filter(x => x[0] > 0).sort((a, b) => b[0] - a[0]).slice(0, 8);
}

async function runSearch(text) {
  text = text.trim();
  if (!text) { status.textContent = "Type a question first, or pick one of the examples."; return; }
  input.value = text;
  let hits, topCats = [];
  try {
    const emb = await getEmbedder();
    status.textContent = "Searching...";
    const q = (await emb(text, { pooling: "mean", normalize: true })).data;
    // keep the best passage per document, and skip sentences repeated across reports
    const seenDoc = new Set(), seenText = new Set();
    hits = rank(V, q, 80).filter(([, i]) => {
      const e = X[i], t = e.text.toLowerCase();
      if (seenDoc.has(e.doc) || seenText.has(t)) return false;
      seenDoc.add(e.doc); seenText.add(t); return true;
    }).slice(0, 8);
    // categories: weighted vote of the categories attached to the closest passages
    const votes = {};
    rank(V, q, 25).forEach(([s, i]) => X[i].codes.forEach(c => { votes[c] = (votes[c] || 0) + s; }));
    topCats = Object.entries(votes).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([c]) => c);
    status.textContent = `Closest passages for "${text}", one per document.`;
  } catch (err) {
    hits = keywordFallback(text);
    status.textContent = "The search model couldn't load (no internet?), so these are keyword matches instead.";
  }
  const catChips = topCats.length
    ? `<div class="cats">Closest risk categories: ${topCats.map(c => `<button class="chip cat" data-cat="${c}">${c} ${esc(catName[c])}</button>`).join("")}</div>`
    : "";
  results.innerHTML = catChips + (hits.length
    ? `<ol class="quotes">${hits.map(([, i]) => `<li>${who(X[i])}${quote(X[i])}</li>`).join("")}</ol>`
    : "<p>No passages matched. Try describing the risk in other words.</p>");
}

document.getElementById("ask-form").addEventListener("submit", ev => { ev.preventDefault(); runSearch(input.value); });
results.addEventListener("click", ev => {
  const c = ev.target.closest("[data-cat]");
  if (c) { sel.value = c.dataset.cat; showBrowse(); sel.scrollIntoView({ behavior: "smooth", block: "center" }); }
});
const EXAMPLES = ["Can the model help someone make a biological weapon?", "Does the model hide its abilities during testing?",
  "Do people get emotionally attached to the chatbot?", "Can the model be tricked by prompt injection?", "Is the model's welfare considered?"];
document.getElementById("examples").innerHTML = EXAMPLES.map(t => `<button class="chip" type="button">${esc(t)}</button>`).join("");
document.getElementById("examples").addEventListener("click", ev => { const b = ev.target.closest(".chip"); if (b) runSearch(b.textContent); });
input.addEventListener("focus", () => getEmbedder().catch(() => {}), { once: true });

// ---------- findings ----------
const ms = data.models;
const closed = ms.filter(m => !m.open_weights), open = ms.filter(m => m.open_weights);
const avg = a => (a.reduce((s, m) => s + m.covered, 0) / a.length).toFixed(1);
const fused = data.labeler_eval.find(r => r.labeler.startsWith("Fused"));
const bestSingle = Math.max(...data.labeler_eval.filter(r => r.labeler.startsWith("L")).map(r => r.macro_f1));
const confirmed = data.gaps.filter(g => g.verification === "confirmed gap").length;
const maxCheck = Math.round(Math.max(...ms.map(m => m.checkable_share)) * 100);
document.getElementById("findings").innerHTML = `
  <p><strong>Reports for closed models cover about twice as many risks.</strong> Closed-weight models' reports cover ${avg(closed)} of the 24 categories on average. The two open-weight Kimi reports cover ${avg(open)}.</p>
  <p><strong>Reports haven't clearly broadened over time.</strong> Newer and more capable models don't have reports that cover more categories. With 12 models, this is weak evidence either way.</p>
  <p><strong>Few passages report measured results.</strong> Most risk passages describe what was done or state a conclusion. At most ${maxCheck}% in any report give numbers along with a method.</p>
  <p><strong>Apparent gaps need a second look.</strong> ${data.gaps.length} times, a report seemed to skip a risk most others cover. A second search confirmed ${confirmed}. The rest were labeling misses, so the grid marks only confirmed gaps.</p>
  <p><strong>Combining sources and methods pays off.</strong> On MIT's labeled examples, the combined labeler scores ${fused.macro_f1.toFixed(2)} macro-F1, above the best single method at ${bestSingle.toFixed(2)}. Keyword search over the reports alone can't answer anything about dates, capability or open models; that needs the link to Epoch.</p>`;

const lve = data.lab_vs_evaluator.filter(r => r.risk_domain.startsWith("AI System"));
const bar = (cls, share, label) => `<div class="bar ${cls}"><div class="track"><div class="fill" style="width:${share * 100}%"></div></div><span>${label}, ${Math.round(share * 100)}%</span></div>`;
document.getElementById("lve").innerHTML = lve.map(r =>
  `<div class="bar-row"><span class="m">${esc(r.model)}</span>${bar("lab", r.lab_share, "Company report")}${bar("eval", r.evaluator_share, "Independent evaluator")}</div>`).join("");
