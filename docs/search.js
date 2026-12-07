// Search over every passage of all reports. No UI in this file.
//
// Data (built by pipeline/src/build_search_index.py):
//   data/search.json         one excerpt sentence, page and risk category per passage, plus the documents
//   data/search_vectors.bin  one int8 vector per passage (384 numbers each)
//
// Score of a passage = (stored vector . query vector) / 127 + LEX_BETA * word match.
// The stored vector is a 50/50 blend of the passage embedding and the excerpt-sentence embedding.
// Word match is the share of the query's words, weighted by rarity, found in the excerpt sentence.
// The query vector must come from Xenova/all-MiniLM-L6-v2 with { pooling: "mean", normalize: true }.
//
//   import { loadIndex, rank, passage, CUTOFF, STRONG } from "./search.js";
//   await loadIndex();
//   const hits = rank(queryVector, queryText, 10);          // [{ i, score }], best first
//   hits.filter(h => h.score >= CUTOFF).map(h => passage(h.i));

const LEX_BETA = 0.2;

// Hits below CUTOFF are not close enough to show. Hits at or above STRONG are usually directly about
// the query; hits in between are usually related to it. See pipeline/outputs/search_eval.md.
// loadIndex() replaces both with the values stored in search.json, so the build script stays the
// single source of truth.
export let CUTOFF = 0.40;
export let STRONG = 0.55;

const STOP = new Set(("a an and are as at be but by can do does for from has have how if in is it its of on or that the " +
  "their them they this to was were what when which who will with would not no than then there these " +
  "those into about during over under between also such may might could should been being our we you " +
  "your he she his her").split(" "));

// Same rules as stem() in build_search_index.py.
function stem(w) {
  if (w.length > 6 && w.endsWith("ness")) w = w.slice(0, -4);
  if (w.endsWith("ies") && w.length > 4) w = w.slice(0, -3) + "y";
  else if (w.endsWith("s") && !/(ss|us|is)$/.test(w) && w.length > 3) w = w.slice(0, -1);
  for (const suf of ["ing", "ed"]) {
    if (w.endsWith(suf) && w.length - suf.length >= 4) {
      w = w.slice(0, -suf.length);
      const last = w[w.length - 1];
      if (last === w[w.length - 2] && !"lsz".includes(last)) w = w.slice(0, -1);
      break;
    }
  }
  return w.slice(0, 6);
}

// Set of stemmed words (3+ letters, no stop words). Same rules as terms() in build_search_index.py.
function terms(text) {
  const out = new Set();
  for (const w of text.toLowerCase().match(/[a-z0-9]+/g) || []) {
    if (w.length >= 3 && !STOP.has(w)) out.add(stem(w));
  }
  return out;
}

let index = null, loading = null;

// Fetches the index once. Later calls return the same promise.
export function loadIndex() {
  if (!loading) {
    loading = (async () => {
      const get = async name => {
        const r = await fetch(new URL(`data/${name}`, import.meta.url));
        if (!r.ok) throw new Error(`could not load ${name} (${r.status})`);
        return r;
      };
      const [meta, buf] = await Promise.all([
        get("search.json").then(r => r.json()),
        get("search_vectors.bin").then(r => r.arrayBuffer()),
      ]);
      const V = new Int8Array(buf);
      if (V.length !== meta.count * meta.dim) throw new Error("search.json and search_vectors.bin do not match");
      const toks = meta.passages.map(p => terms(p.t));
      const df = new Map();
      for (const ts of toks) for (const t of ts) df.set(t, (df.get(t) || 0) + 1);
      if (typeof meta.cutoff === "number") CUTOFF = meta.cutoff;
      if (typeof meta.strong === "number") STRONG = meta.strong;
      index = { meta, V, toks, df, lower: meta.passages.map(p => p.t.toLowerCase()) };
      return { count: meta.count, docs: meta.docs };
    })();
    loading.catch(() => { loading = null; });      // allow a retry after a failed download
  }
  return loading;
}

// The loaded index, or an error if loadIndex() has not finished.
function ready() {
  if (!index) throw new Error("call await loadIndex() first");
  return index;
}

// Score of every passage for a query, in passage order.
function scores(queryVector, queryText) {
  const { meta, V, toks, df } = ready();
  const n = meta.count, dim = meta.dim;
  if (queryVector.length !== dim) throw new Error(`query vector must have ${dim} numbers`);
  const idf = t => Math.log(1 + n / (df.get(t) || 0.5));
  const qt = [...terms(queryText || "")].map(t => [t, idf(t)]);
  const total = qt.reduce((s, [, w]) => s + w, 0) || 1;
  const out = new Float32Array(n);
  for (let r = 0, o = 0; r < n; r++, o += dim) {
    let s = 0;
    for (let k = 0; k < dim; k++) s += V[o + k] * queryVector[k];
    let m = 0;
    for (const [t, w] of qt) if (toks[r].has(t)) m += w;
    out[r] = s / 127 + LEX_BETA * m / total;
  }
  return out;
}

// The k best passages for a query: [{ i, score }], best first. Passages that repeat an excerpt
// sentence already in the list are skipped. Pass k = Infinity for every passage.
export function rank(queryVector, queryText, k = 10) {
  const { lower } = ready();
  const sc = scores(queryVector, queryText);
  const order = Array.from(sc.keys()).sort((a, b) => sc[b] - sc[a] || a - b);
  const seen = new Set(), out = [];
  for (const i of order) {
    if (seen.has(lower[i])) continue;
    seen.add(lower[i]);
    out.push({ i, score: sc[i] });
    if (out.length >= k) break;
  }
  return out;
}

// One passage with its document fields. The field names match the excerpts in site.json
// (doc, source, kind, model, page, url, evidence, text), so the same renderer works.
// code is the passage's risk category (null if unlabeled). docIndex groups passages by report.
export function passage(i) {
  const { meta } = ready();
  const p = meta.passages[i], d = meta.docs[p.d];
  return {
    i, text: p.t, page: p.p, code: p.c,
    evidence: p.e ? "checkable result" : "claim only",
    doc: d.title, source: d.source, kind: d.kind, model: d.model,
    url: d.pdf ? `${d.url}#page=${p.p}` : d.url, docIndex: p.d,
  };
}
