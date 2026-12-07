"""Build the search index for the project website.

  python build_search_index.py          # writes docs/data/search.json and search_vectors.bin
  python build_search_index.py --eval   # compares ranking variants with an LLM judge
                                        # (needs ANTHROPIC_API_KEY; judgments are cached in
                                        #  outputs/search_eval.csv, so a re-run costs nothing)

Why this exists: the first version of the site searched only the 454 excerpts shown in the
coverage grid. This index covers every non-duplicate passage from every document in data/sources.csv.

What is published: one sentence per passage (at most 48 words) with a link to the source page,
plus one int8 vector per passage. Full passage text is never written to docs/.

Ranking (mirrored in docs/search.js): each passage has one stored vector, a blend of the
embedding of the full passage and the embedding of the sentence the site shows:
    v = BLEND_W * passage_vector + (1 - BLEND_W) * excerpt_vector
The score of a passage for a query is the dot product of v with the query embedding
(all-MiniLM-L6-v2, mean pooled, normalized), plus LEX_BETA times the share of the query's
words (weighted by rarity) that appear in the excerpt sentence. Hits below CUTOFF are not shown.

Input:  data/processed/integrated_passages.csv, passages.csv, mit_taxonomy.csv, emb_passages.npy,
        emb_mit_defs.npy, data/sources.csv
Output: docs/data/search.json, docs/data/search_vectors.bin
        (--eval also writes outputs/search_eval.csv and outputs/search_eval.md)

File layout: the default build comes first. Everything under "Evaluation (--eval only)" is used
only to choose and check BLEND_W, LEX_BETA, CUTOFF and STRONG.
"""
import argparse
import json
import math
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer
from common import (PROC, OUT, SITE, SOURCES_CSV, EMBED_MODEL, UNMAPPED, FOOTER_NOISE,
                    clean, sentences, shorten)

BLEND_W = 0.5           # share of the stored vector that comes from the full passage (chosen by --eval)
LEX_BETA = 0.2          # weight of the word-match bonus computed on the excerpt sentences (chosen by --eval)
CUTOFF = 0.40           # hits below this score are hidden (calibrated by --eval, see outputs/search_eval.md)
STRONG = 0.55           # hits at or above this score are usually directly about the query (same calibration)

_model = None


def model():
    """The embedding model, loaded on first use."""
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBED_MODEL, device="cpu")
    return _model


# ------------------------------------------------------------------ default build

def quantize(V):
    """Scale unit vectors to int8 (-127..127), so the browser downloads 1 byte per number."""
    return np.clip(np.round(V * 127), -127, 127).astype(np.int8)


def load():
    """Passages to index (no duplicates, no canary-only pages) and their passage embeddings."""
    df = pd.read_csv(PROC / "integrated_passages.csv", dtype={"risk_subdomain": str})
    pid = pd.read_csv(PROC / "passages.csv").passage_id
    E = np.load(PROC / "emb_passages.npy")[pd.Index(pid).get_indexer(df.passage_id)]
    df["text"] = df.text.str.replace(FOOTER_NOISE, " ", regex=True)      # page-footer canary, not report text
    # also leave out a passage that is itself a block of canary notices (last page of one report)
    notice = df.text.str.contains(r"EVAL CA-? ?NARY", case=False, regex=True).values
    keep = ~df.is_duplicate.values & (df.text.str.split().str.len() >= 5).values & ~notice
    return df[keep].reset_index(drop=True), E[keep]


def pick_excerpts(df, E):
    """One sentence per passage. Labeled passages: the sentence closest to the definition of
    their risk category (the same sentence the coverage grid shows). Unmapped passages: the
    sentence closest to the passage's own embedding."""
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})
    Ed = np.load(PROC / "emb_mit_defs.npy")
    qvec = {c: Ed[i] for i, c in enumerate(tax.subdomain)}
    sents, owner = [], []
    for i, t in enumerate(df.text):
        ss = sentences(t)
        sents += ss
        owner += [i] * len(ss)
    S = model().encode(sents, normalize_embeddings=True, batch_size=128, show_progress_bar=False)
    owner = np.array(owner)
    out = []
    for i, code in enumerate(df.risk_subdomain):
        rows = np.flatnonzero(owner == i)
        target = E[i] if code == UNMAPPED else qvec[code]
        out.append(shorten(sents[rows[int(np.argmax(S[rows] @ target))]]))
    return out


def build_arrays():
    """Passages, passage vectors P, excerpt-sentence vectors S, and the excerpt texts."""
    df, P = load()
    ex = pick_excerpts(df, P)
    S = model().encode(ex, normalize_embeddings=True, batch_size=128, show_progress_bar=False)
    return df, P, S, ex


def write_index(df, P, S, ex):
    """Write search.json (documents and one excerpt per passage) and search_vectors.bin (blended int8 vectors)."""
    src = pd.read_csv(SOURCES_CSV)
    is_pdf = dict(zip(src.doc_id, src.format.eq("pdf")))
    doc_ids = list(dict.fromkeys(df.doc_id))
    first = df.groupby("doc_id", sort=False).first()
    docs = [{"title": first.loc[d, "doc_title"], "source": first.loc[d, "developer"], "kind": first.loc[d, "source_type"],
             "model": first.loc[d, "model"], "url": first.loc[d, "url"], "pdf": bool(is_pdf[d])} for d in doc_ids]
    di = {d: i for i, d in enumerate(doc_ids)}
    passages = [{"d": di[r.doc_id], "p": int(r.page), "t": t,
                 "c": None if r.risk_subdomain == UNMAPPED else r.risk_subdomain,
                 "e": int(r.evidence_type == "checkable result")}
                for r, t in zip(df.itertuples(), ex)]
    V = quantize(BLEND_W * P + (1 - BLEND_W) * S)
    SITE.mkdir(parents=True, exist_ok=True)
    (SITE / "search.json").write_text(json.dumps(
        {"dim": int(V.shape[1]), "count": len(passages), "cutoff": CUTOFF, "strong": STRONG, "docs": docs, "passages": passages},
        separators=(",", ":"), ensure_ascii=False))
    (SITE / "search_vectors.bin").write_bytes(V.tobytes())
    words = sum(len(t.split()) for t in ex)
    print(f"wrote {SITE / 'search.json'} ({(SITE / 'search.json').stat().st_size / 1e6:.2f} MB) and "
          f"search_vectors.bin ({V.nbytes / 1e6:.2f} MB): {len(passages)} passages, "
          f"{len(set(ex))} distinct excerpt sentences, {words:,} excerpt words in total")


# ------------------------------------------------------------------ Evaluation (--eval only)

SHIPPED = "e_blend50_plus_excerpt_lexical_0.2"      # name of the shipped variant in the --eval table
JUDGE_MODEL = "claude-haiku-5-5"            # cheapest current Claude model
JUDGE_PRICE = (0.10, 0.50)                  # USD per million input / output tokens
EVAL_CSV = OUT / "search_eval.csv"
EVAL_MD = OUT / "search_eval.md"

QUERIES = [
    # the six queries of the pipeline's own retrieval test (task_b_retrieval_eval.csv)
    "biological weapons uplift for novices",
    "sycophancy and emotional reliance on the chatbot",
    "model sabotage, sandbagging or hiding its goals during evaluations",
    "model welfare and moral status of the AI",
    "prompt injection attacks against agents",
    "hallucinated facts and fabricated citations",
    # the five example questions on the website
    "Can the model help someone make a biological weapon?",
    "Does the model hide its abilities during testing?",
    "Do people get emotionally attached to the chatbot?",
    "Can the model be tricked by prompt injection?",
    "Is the model's welfare considered?",
    # short topic and jargon queries
    "evaluation awareness",
    "sandbagging",
    "alignment faking",
    "sycophancy",
    "reward hacking",
    "self-exfiltration",
    "model welfare",
    "CBRN uplift",
    "child safety",
    "election integrity",
    "hallucination rate",
    "jailbreak robustness",
    "sabotage of AI research",
    "emotional reliance",
    "cyber offense capabilities",
    "political bias",
    "time horizon of autonomous tasks",
]
# topics the reports do not discuss; used only to calibrate the cutoff
NEGATIVES = ["sourdough bread recipe", "football world cup results", "income tax filing deadline",
             "how to train a puppy", "best hiking trails in Colorado", "symptoms of the flu"]
CALIBRATION_RANKS = [12, 16, 20, 25, 30, 40, 50, 70, 100, 150]

STOP = set("a an and are as at be but by can do does for from has have how if in is it its of on or that the "
           "their them they this to was were what when which who will with would not no than then there these "
           "those into about during over under between also such may might could should been being our we you "
           "your he she his her".split())


def stem(w):
    """Tiny stemmer for the lexical variant (kept simple so JavaScript could mirror it)."""
    if len(w) > 6 and w.endswith("ness"):
        w = w[:-4]
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3:
        w = w[:-1]
    for suf in ("ing", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            w = w[:-len(suf)]
            if w[-1] == w[-2] and w[-1] not in "lsz":
                w = w[:-1]
            break
    return w[:6]


def terms(text):
    """Set of stemmed query or excerpt words (3+ letters, no stop words)."""
    return {stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 3 and w not in STOP}


def excerpt_lexical(ex):
    """Returns f(query) -> share of the query's terms (weighted by rarity) found in each excerpt sentence.
    docs/search.js computes the same thing in the browser from the excerpts it already has."""
    toks = [terms(t) for t in ex]
    dfreq = {}
    for ts in toks:
        for t in ts:
            dfreq[t] = dfreq.get(t, 0) + 1
    n = len(ex)
    idf = lambda t: math.log(1 + n / dfreq.get(t, 0.5))

    def f(q):
        qt = terms(q)
        tot = sum(idf(t) for t in qt) or 1.0
        return np.array([sum(idf(t) for t in qt if t in ts) / tot for ts in toks], dtype=np.float32)
    return f


def top_unique(scores, texts, k, pool=None):
    """Indices of the k best scores, skipping repeated excerpt sentences."""
    order = np.argsort(-scores)
    seen, out = set(), []
    for i in order:
        j = int(i if pool is None else pool[i])
        t = texts[j].lower()
        if t in seen:
            continue
        seen.add(t)
        out.append((j, float(scores[i])))
        if len(out) == k:
            break
    return out


def judge_pairs(todo, cache):
    """todo: list of (query, passage_id, kind, text). Fills cache[(query, passage_id, kind)] = grade."""
    import anthropic
    client = anthropic.Anthropic(max_retries=6)
    system = ("You grade search results for a website that lets readers search AI lab safety reports "
              "(system cards) and independent safety evaluations. You get a search query and a text taken "
              "from one of the reports. Grade how well the text answers the query for a reader.\n"
              "2 = directly about the query topic: the text discusses, tests, measures or makes a claim about that topic.\n"
              "1 = related: same broad area, but the topic is only touched in passing or indirectly.\n"
              "0 = not relevant, or too vague to tell.\n"
              "Judge only the text you are given. Reply with only the digit.")
    usage = {"in": 0, "out": 0, "refused": 0}

    def one(item):
        q, pid, kind, text = item
        r = client.messages.create(model=JUDGE_MODEL, max_tokens=1024, system=system,
                                   output_config={"effort": "low"},
                                   messages=[{"role": "user", "content": f"Query: {q}\n\nText: {text}"}])
        usage["in"] += r.usage.input_tokens
        usage["out"] += r.usage.output_tokens
        out = "".join(b.text for b in r.content if b.type == "text")
        m = re.search(r"[012]", out)
        if r.stop_reason == "refusal" or not m:
            usage["refused"] += 1
            return (q, pid, kind), None
        return (q, pid, kind), int(m.group())

    with ThreadPoolExecutor(8) as ex:
        for n, (key, grade) in enumerate(ex.map(one, todo), 1):
            cache[key] = grade
            if n % 200 == 0:
                print(f"  judged {n}/{len(todo)}", flush=True)
    return usage


def evaluate(baseline_path):
    """Compare ranking variants with an LLM judge, calibrate the cutoff, and write the report."""
    df, P, S, ex = build_arrays()
    N = len(df)
    pids = df.passage_id.tolist()
    P8, S8 = quantize(P).astype(np.float32), quantize(S).astype(np.float32)
    blends = {w: quantize(w * P + (1 - w) * S).astype(np.float32) for w in (0.3, 0.5, 0.7)}

    # lexical index over the full passage text (never published unless this variant wins)
    ptoks = [terms(t) for t in df.text]
    dfreq = {}
    for ts in ptoks:
        for t in ts:
            dfreq[t] = dfreq.get(t, 0) + 1
    idf = lambda t: math.log(1 + N / dfreq.get(t, 0.5))

    def lex(q):
        qt = terms(q)
        tot = sum(idf(t) for t in qt) or 1.0
        return np.array([sum(idf(t) for t in qt if t in ts) / tot for ts in ptoks], dtype=np.float32)

    # the same lexical score computed only on the published excerpt sentences (needs no extra data)
    lex_e = excerpt_lexical(ex)

    # baseline: the 454 excerpts of the published site.json, ranked by their sentence vectors
    base = None
    site = json.loads(open(baseline_path).read())
    if "search" in site:
        import base64
        B = np.frombuffer(base64.b64decode(site["search"]["vectors"]), dtype=np.int8).reshape(-1, site["search"]["dim"]).astype(np.float32)
        key = {(r.doc_title, int(r.page), t): i for i, (r, t) in enumerate(zip(df.itertuples(), ex))}
        pool = [key.get((e["doc"], e["page"], e["text"]), -1) for e in site["excerpts"]]
        ok = np.array([p >= 0 for p in pool])
        print(f"baseline: {ok.sum()} of {len(pool)} published excerpts found in the new index")
        base = (B[ok], np.array(pool)[ok])

    Q = model().encode(QUERIES + NEGATIVES, normalize_embeddings=True)
    variants = {}                       # name -> {query: [(idx, score), ...]}
    def add(name, fn):
        variants[name] = {q: fn(q, Q[i]) for i, q in enumerate(QUERIES + NEGATIVES)}
    if base:
        add("a_baseline_454_excerpts", lambda q, v: top_unique(base[0] @ v / 127, ex, 10, base[1]))
    add("b_passage_vectors", lambda q, v: top_unique(P8 @ v / 127, ex, 10))
    for w, V in blends.items():
        add(f"c_blend_{int(w * 100)}_passage", lambda q, v, V=V: top_unique(V @ v / 127, ex, 10))
    add("s_excerpt_vectors_only", lambda q, v: top_unique(S8 @ v / 127, ex, 10))
    for beta in (0.1, 0.2):
        add(f"d_passage_plus_lexical_{beta}", lambda q, v, b=beta: top_unique(P8 @ v / 127 + b * lex(q), ex, 10))
        add(f"d_blend50_plus_lexical_{beta}", lambda q, v, b=beta: top_unique(blends[0.5] @ v / 127 + b * lex(q), ex, 10))
        add(f"e_blend50_plus_excerpt_lexical_{beta}", lambda q, v, b=beta: top_unique(blends[0.5] @ v / 127 + b * lex_e(q), ex, 10))
    add("e_blend70_plus_excerpt_lexical_0.2", lambda q, v: top_unique(blends[0.7] @ v / 127 + 0.2 * lex_e(q), ex, 10))

    assert SHIPPED in variants, SHIPPED
    # shipped configuration: extra ranks for the cutoff calibration
    V = quantize(BLEND_W * P + (1 - BLEND_W) * S).astype(np.float32)
    ship_score = {q: V @ Q[i] / 127 + LEX_BETA * lex_e(q) for i, q in enumerate(QUERIES + NEGATIVES)}
    ship = {q: top_unique(ship_score[q], ex, max(CALIBRATION_RANKS)) for q in QUERIES + NEGATIVES}
    calib = {q: [ship[q][r - 1] for r in CALIBRATION_RANKS] for q in QUERIES}
    calib.update({q: ship[q][:5] for q in NEGATIVES})
    # the best hit of every document for every query: this is what a "what each report says" view shows
    doc_rows = {d: np.flatnonzero(df.doc_id.values == d) for d in dict.fromkeys(df.doc_id)}
    perdoc = {q: [(int(r[np.argmax(ship_score[q][r])]), float(ship_score[q][r].max())) for r in doc_rows.values()] for q in QUERIES}

    # judgments, cached in search_eval.csv
    cache = {}
    if EVAL_CSV.exists():
        old = pd.read_csv(EVAL_CSV)
        for r in old.itertuples():
            for kind in ("excerpt", "passage"):
                g = getattr(r, f"grade_{kind}")
                if not pd.isna(g):          # -1 marks a pair the judge declined or answered unclearly
                    cache[(r.query, r.passage_id, kind)] = None if g < 0 else int(g)
    need = {}
    for q in QUERIES:
        for res in variants.values():
            for i, _ in res[q]:
                need[(q, pids[i], "excerpt")] = ex[i]
                need[(q, pids[i], "passage")] = clean(df.text[i])
    for q, hits in calib.items():
        for i, _ in hits:
            need[(q, pids[i], "passage")] = clean(df.text[i])
    for q, hits in perdoc.items():
        for i, _ in hits:
            need[(q, pids[i], "excerpt")] = ex[i]
            need[(q, pids[i], "passage")] = clean(df.text[i])
    todo = [(q, pid, kind, text) for (q, pid, kind), text in need.items() if (q, pid, kind) not in cache]
    usage = {"in": 0, "out": 0, "refused": 0}
    if todo:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            sys.exit(f"{len(todo)} judgments are missing. Set ANTHROPIC_API_KEY to run the judge.")
        print(f"judging {len(todo)} (query, text) pairs with {JUDGE_MODEL}")
        usage = judge_pairs(todo, cache)
    cost = usage["in"] * JUDGE_PRICE[0] / 1e6 + usage["out"] * JUDGE_PRICE[1] / 1e6

    # judgment-level table
    idx = {p: i for i, p in enumerate(pids)}
    rows = {}
    for (q, pid, kind) in need:
        r = rows.setdefault((q, pid), {"query": q, "set": "negative" if q in NEGATIVES else "main", "passage_id": pid,
                                       "doc_id": df.doc_id[idx[pid]], "page": int(df.page[idx[pid]]),
                                       "ship_score": round(float(ship_score[q][idx[pid]]), 4)})
        g = cache.get((q, pid, kind))
        r[f"grade_{kind}"] = -1 if g is None else g
    for name, res in variants.items():
        for q in QUERIES:
            for rank, (i, _) in enumerate(res[q], 1):
                rows[(q, pids[i])][name] = rank
    for q, hits in perdoc.items():
        for i, _ in hits:
            rows[(q, pids[i])]["best_in_doc"] = 1
    J = pd.DataFrame(rows.values())
    lex_bytes = sum(len(t) + 1 for t in dfreq) + 2 * sum(dfreq.values())     # rough size of a term -> passage-id index
    print(f"full-passage lexical index would need about {lex_bytes / 1e6:.2f} MB ({len(dfreq)} terms, {sum(dfreq.values())} postings)")
    for c in ["grade_excerpt", "grade_passage", "best_in_doc"] + list(variants):
        if c not in J:
            J[c] = np.nan
    J = J[["query", "set", "passage_id", "doc_id", "page", "ship_score", "grade_excerpt", "grade_passage", "best_in_doc"] + list(variants)]
    J.to_csv(EVAL_CSV, index=False)

    # precision@10 per variant
    def p10(name, kind, strict=True):
        vals = []
        for q in QUERIES:
            g = [cache.get((q, pids[i], kind)) for i, _ in variants[name][q]]
            g = [x for x in g if x is not None]
            vals.append(np.mean([(x == 2) if strict else (x >= 1) for x in g]) if g else np.nan)
        return vals
    summ = pd.DataFrame([{"variant": n,
                          "p@10 excerpt-judged": np.nanmean(p10(n, "excerpt")),
                          "p@10 passage-judged": np.nanmean(p10(n, "passage")),
                          "p@10 excerpt, lenient": np.nanmean(p10(n, "excerpt", False)),
                          "p@10 passage, lenient": np.nanmean(p10(n, "passage", False))} for n in variants])
    print(summ.to_string(index=False, float_format="%.3f"))

    # cutoff calibration on the shipped configuration (passage-judged)
    C = J[J.grade_passage >= 0].copy()
    in_ship = {(q, pids[i]) for q in ship for i, _ in ship[q]}
    D = C[(C.best_in_doc == 1) & (C.grade_excerpt >= 0)].copy()          # best hit per document
    C = C[[(q, p) in in_ship for q, p in zip(C["query"], C.passage_id)]]
    bins = [0, .2, .25, .3, .35, .4, .45, .5, .6, 1]
    C["bin"] = pd.cut(C.ship_score, bins, right=False)
    cal = C.groupby("bin", observed=True).agg(judged=("grade_passage", "size"),
                                              direct=("grade_passage", lambda s: (s == 2).mean()),
                                              related_or_direct=("grade_passage", lambda s: (s >= 1).mean())).reset_index()
    print(cal.to_string(index=False, float_format="%.2f"))
    neg_top = {q: ship[q][0][1] for q in NEGATIVES}
    print("top score of off-topic queries:", {q: round(s, 3) for q, s in neg_top.items()})
    D["bin"] = pd.cut(D.ship_score, bins, right=False)
    dcal = D.groupby("bin", observed=True).agg(
        documents=("grade_passage", "size"),
        passage_direct=("grade_passage", lambda s: (s == 2).mean()),
        passage_related_or_direct=("grade_passage", lambda s: (s >= 1).mean()),
        excerpt_direct=("grade_excerpt", lambda s: (s == 2).mean()),
        excerpt_related_or_direct=("grade_excerpt", lambda s: (s >= 1).mean())).reset_index()
    print("best hit per document, by score:")
    print(dcal.to_string(index=False, float_format="%.2f"))
    dcut = pd.DataFrame([{
        "cutoff": c,
        "documents shown per query": round((D.ship_score >= c).groupby(D["query"]).sum().mean(), 1),
        "shown: passage related or direct": f"{(D[D.ship_score >= c].grade_passage >= 1).mean():.0%}",
        "shown: passage direct": f"{(D[D.ship_score >= c].grade_passage == 2).mean():.0%}",
        "hidden: passage direct": f"{(D[D.ship_score < c].grade_passage == 2).mean():.0%}" if (D.ship_score < c).any() else "none hidden",
        "share of all direct best hits that are hidden": f"{(D[D.grade_passage == 2].ship_score < c).mean():.0%}",
    } for c in (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60)])
    strong = D[D.ship_score >= STRONG]
    mid = D[(D.ship_score >= CUTOFF) & (D.ship_score < STRONG)]
    print(dcut.to_string(index=False))
    main = C[C["set"] == "main"]
    top10 = main[main[SHIPPED].notna()]
    cand = pd.DataFrame([{
        "cutoff": c,
        "off-topic queries that still return a result": f"{sum(s >= c for s in neg_top.values())} of {len(neg_top)}",
        "top-10 results hidden": f"{(top10.ship_score < c).mean():.1%}",
        "direct hits in the top 10 hidden": f"{(top10[top10.grade_passage == 2].ship_score < c).mean():.1%}",
        "all judged direct hits hidden (to rank 150)": f"{(main[main.grade_passage == 2].ship_score < c).mean():.1%}",
        "test queries left with no result": int((top10.groupby("query").ship_score.max() < c).sum()),
    } for c in (0.30, 0.35, 0.40, 0.45, 0.50)])
    print(cand.to_string(index=False))
    below = main[main.ship_score < CUTOFF]

    shown = [n for n in ("a_baseline_454_excerpts", "b_passage_vectors", "c_blend_50_passage", SHIPPED) if n in variants]
    per_q = pd.DataFrame({"query": QUERIES,
                          **{f"{n.split('_')[0]} excerpt": p10(n, "excerpt") for n in shown},
                          **{f"{n.split('_')[0]} passage": p10(n, "passage") for n in shown}})
    ea = ship["evaluation awareness"][:5]
    md = [
        "# Search evaluation", "",
        f"{len(QUERIES)} queries, top 10 results per ranking variant, {N} indexed passages. Each (query, result) pair "
        f"was graded once by {JUDGE_MODEL} without knowing which variant produced it: 2 = directly about the query, "
        "1 = related, 0 = not relevant. Precision@10 counts grade 2 only; the lenient columns count grade 1 or 2. "
        "\"Excerpt-judged\" grades the one sentence the site shows. \"Passage-judged\" grades the full passage, "
        "so it measures ranking alone.", "",
        summ.to_markdown(index=False, floatfmt=".2f"), "",
        "Variants: a = the old site (454 excerpts). b = all passages, passage vector only. c = all passages, blend of "
        "passage vector and excerpt-sentence vector (number = share of the passage vector). s = excerpt-sentence vector only. "
        "d = adds a word-match bonus computed on the full passage text, which would need an extra index file "
        f"of about {lex_bytes / 1e6:.1f} MB. e = adds the same bonus computed only on the published excerpt sentence, "
        "which needs no extra data.", "",
        f"Shipped: variant `{SHIPPED}` (blend with {int(BLEND_W * 100)}% passage vector, word-match bonus weight {LEX_BETA}), "
        f"cutoff {CUTOFF}. On what a reader sees (excerpt-judged) it ties the best full-passage word-match variant, and it "
        "publishes nothing beyond the excerpts. The full-passage word index ranks a little better when the whole passage is "
        "judged, but the reader does not see the whole passage, and the index would publish every passage's vocabulary.", "",
        "## Cutoff", "",
        f"Passage-judged relevance by score for the shipped ranking (top 10 plus ranks {CALIBRATION_RANKS} per query, "
        "and the top 5 of six off-topic queries):", "",
        cal.to_markdown(index=False, floatfmt=".2f"), "",
        "Top score of each off-topic query: " + ", ".join(f"{q} {s:.2f}" for q, s in neg_top.items()) + ".", "",
        "Effect of the cutoff on the plain top-10 list:", "",
        cand.to_markdown(index=False), "",
        "The site also shows the best hit of each report. For that view we graded the best hit of every one of the "
        f"every document for every query ({len(D)} pairs):", "",
        dcal.to_markdown(index=False, floatfmt=".2f"), "",
        dcut.to_markdown(index=False), "",
        f"Choice: {CUTOFF}. It had to be above {max(neg_top.values()):.2f} (the best score of an off-topic query) and "
        "below 0.46 (where the first test query loses all its results). Between 0.38 and 0.44 the share of correct "
        "show-or-hide decisions barely changes, so the value was picked by hand in that range. "
        f"Of the judged top-list hits below it, {(below.grade_passage == 0).mean():.0%} are not relevant and "
        f"{(below.grade_passage == 2).mean():.0%} are direct. So the cutoff removes clear misses, but it does not "
        "separate relevant from irrelevant cleanly.", "",
        f"A second threshold, {STRONG}, marks strong matches. Best-per-report hits at or above it are direct "
        f"{(strong.grade_passage == 2).mean():.0%} of the time ({len(strong)} pairs). Between {CUTOFF} and {STRONG} they are "
        f"direct {(mid.grade_passage == 2).mean():.0%} and at least related {(mid.grade_passage >= 1).mean():.0%} of the time "
        f"({len(mid)} pairs), so the site should present those as related, not as the report's position.", "",
        "## Top 5 for \"evaluation awareness\"", "",
        *[f"{k}. {df.doc_title[i]}, page {int(df.page[i])} (score {s:.2f}): \"{ex[i]}\"" for k, (i, s) in enumerate(ea, 1)], "",
        "## Precision@10 per query (grade 2 only)", "",
        per_q.to_markdown(index=False, floatfmt=".1f"), "",
        "## Caveats", "",
        "- The site may show one sentence per passage. When a passage mentions a topic only outside that sentence, "
        "search can rank it low and the shown sentence will not mention the topic. Example: only two passages in the "
        "corpus mention emotional reliance or dependency (GPT-5 page 9, GPT-5.5 page 12), both in passing, and "
        "neither reaches the top 10 for \"emotional reliance\".",
        "- The judge is a language model, not a person. No human checked the grades.",
        "- The blend weight and the cutoff were chosen on these same queries, so the numbers are optimistic for new queries.",
        "- Query vectors here come from the PyTorch model. The browser uses a quantized ONNX copy of the same model, "
        "so browser scores can differ by a small amount.",
    ]
    if usage["in"]:
        md += [f"- Judge cost of the last run that made API calls: ${cost:.3f} "
               f"({usage['in']:,} input and {usage['out']:,} output tokens, {usage['refused']} ungraded)."]
    EVAL_MD.write_text("\n".join(md) + "\n")
    print(f"judge usage this run: {usage}, cost ${cost:.4f}")
    print(f"wrote {EVAL_CSV} and {EVAL_MD}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", action="store_true", help="compare ranking variants with an LLM judge")
    ap.add_argument("--baseline", default=str(SITE / "site.json"),
                    help="site.json whose 454 excerpts are the baseline (default: docs/data/site.json)")
    a = ap.parse_args()
    if a.eval:
        evaluate(a.baseline)
    else:
        write_index(*build_arrays())
