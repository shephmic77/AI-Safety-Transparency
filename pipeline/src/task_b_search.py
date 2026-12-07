"""Task B: risk search and summary (retrieval over the integrated table).

Usage
  python task_b_search.py --subdomain 4.2
  python task_b_search.py --query "does the model sabotage or sandbag safety research?"
  python task_b_search.py --demo          # writes example outputs + retrieval evaluation

How it works
 1. Query representation. With the shared schema, a query is expanded with the MIT
    subdomain's name + definition and the centroid of its labelled MIT risk statements
    ("schema-expanded"). A free-text query is first mapped to its closest subdomain.
    The baseline is the raw query embedding alone.
 2. Retrieval: cosine similarity over all passages from all lab and evaluator reports.
 3. Per-source summary: for each document, the top passages and their most query-similar
    sentence, with doc title and page number. If ANTHROPIC_API_KEY is set, an LLM writes a
    short summary per source grounded only in the retrieved passages (llm_labeler.summarize).

Evaluation (--demo): precision@10 of raw vs schema-expanded retrieval, judged by whether
retrieved passages carry the target subdomain label from the fusion classifier.
This proxy is not independent of the labels; final evaluation adds LLM-judge and hand checks.
"""
import argparse
import os
import re
import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer
from common import PROC, OUT, EMBED_MODEL, UNMAPPED

TOP_PER_DOC = 2
Q_WEIGHT = 0.6          # share of the expanded query vector that comes from the user's own query
_model = None


def model():
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBED_MODEL, device="cpu")
    return _model


def load():
    df = pd.read_csv(PROC / "integrated_passages.csv", dtype={"risk_subdomain": str})
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})
    risks = pd.read_csv(PROC / "mit_risks.csv", dtype={"subdomain": str})
    E = np.load(PROC / "emb_passages.npy")
    pid = pd.read_csv(PROC / "passages.csv").passage_id
    E = E[pd.Index(pid).get_indexer(df.passage_id)]
    Er = np.load(PROC / "emb_mit_risks.npy")
    Ed = np.load(PROC / "emb_mit_defs.npy")
    return df, tax, risks, E, Er, Ed


def query_vectors(query, subdomain, tax, risks, Er, Ed):
    codes = tax.subdomain.tolist()
    q = model().encode([query or ""], normalize_embeddings=True)[0] if query else None
    if subdomain is None:
        subdomain = codes[int(np.argmax(Ed @ q))]
    i = codes.index(subdomain)
    centroid = Er[risks.subdomain.values == subdomain].mean(0)
    # Weighted expansion: the user's query dominates; the schema adds the subdomain's vocabulary.
    expanded = Q_WEIGHT * (q if q is not None else Ed[i]) + (1 - Q_WEIGHT) / 2 * (Ed[i] + centroid / np.linalg.norm(centroid))
    expanded /= np.linalg.norm(expanded)
    raw = q if q is not None else Ed[i]
    return raw, expanded, subdomain


def best_sentence(text, qv):
    sents = [s for s in re.split(r"(?<=[.!?])\s+", text) if len(s.split()) >= 6] or [text]
    S = model().encode(sents, normalize_embeddings=True) @ qv
    return sents[int(np.argmax(S))]


def search(query=None, subdomain=None, k_docs=20, use_expanded=True, data=None):
    df, tax, risks, E, Er, Ed = data or load()
    raw, expanded, sd = query_vectors(query, subdomain, tax, risks, Er, Ed)
    qv = expanded if use_expanded else raw
    d = df.assign(score=E @ qv)
    d = d[~d.is_duplicate].sort_values("score", ascending=False)
    hits = d.groupby("doc_id", sort=False).head(TOP_PER_DOC)
    hits = hits[hits.score >= 0.35].head(k_docs * TOP_PER_DOC)
    name = tax.set_index("subdomain").loc[sd, "name"]
    return sd, name, hits, qv


def render(query, sd, name, hits, qv):
    lines = [f"# Risk search: {query or name}", "",
             f"Mapped to MIT subdomain **{sd} {name}**. Sources ranked by relevance; "
             "one line per source with its most relevant sentence and page.", ""]
    for (doc, g) in hits.groupby("doc_id", sort=False):
        top = g.iloc[0]
        kind = "independent evaluator" if top.source_type == "evaluator" else "lab report"
        pages = ", ".join(f"p.{p}" for p in sorted(g.page.unique()))
        sent = best_sentence(top.text, qv)
        lines.append(f"- **{top.developer}, {top.doc_title}** ({kind}, model: {top.model}; {pages}; "
                     f"evidence: {top.evidence_type}): \"{sent}\"")
    covered = set(hits.model)
    lines += ["", f"Models with matching passages: {', '.join(sorted(covered))}."]
    if os.environ.get("ANTHROPIC_API_KEY"):
        from llm_labeler import summarize
        lines += ["", "## LLM summary (grounded in the passages above)", "", summarize(query or name, hits)]
    return "\n".join(lines)


def precision_at_k(hits, sd, k=10):
    top = hits.head(k)
    return float((top.risk_subdomain == sd).mean()) if len(top) else float("nan")


def demo():
    data = load()
    tax = data[1]
    queries = [("biological weapons uplift for novices", "4.2"),
               ("sycophancy and emotional reliance on the chatbot", "5.1"),
               ("model sabotage, sandbagging or hiding its goals during evaluations", "7.1"),
               ("model welfare and moral status of the AI", "7.5"),
               ("prompt injection attacks against agents", "2.2"),
               ("hallucinated facts and fabricated citations", "3.1")]
    rows = []
    md = []
    for q, sd in queries:
        _, name, hits_e, qv = search(q, sd, data=data, use_expanded=True)
        _, _, hits_r, _ = search(q, sd, data=data, use_expanded=False)
        rows.append({"query": q, "target_subdomain": sd, "precision@10 raw query": precision_at_k(hits_r, sd),
                     "precision@10 schema-expanded": precision_at_k(hits_e, sd),
                     "models found (expanded)": hits_e.model.nunique()})
        md.append(render(q, sd, name, hits_e, qv))
    ev = pd.DataFrame(rows)
    ev.to_csv(OUT / "task_b_retrieval_eval.csv", index=False)
    (OUT / "task_b_example_outputs.md").write_text("\n\n---\n\n".join(md))
    print(ev.to_string(index=False, float_format="%.2f"))
    print(f"\nMean precision@10: raw {ev.iloc[:, 2].mean():.2f} vs schema-expanded {ev.iloc[:, 3].mean():.2f}")
    print(f"Example outputs: {OUT / 'task_b_example_outputs.md'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--query")
    ap.add_argument("--subdomain")
    ap.add_argument("--raw", action="store_true", help="use the raw query (no schema expansion)")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()
    if a.demo:
        demo()
    else:
        sd, name, hits, qv = search(a.query, a.subdomain, use_expanded=not a.raw)
        print(render(a.query, sd, name, hits, qv))
