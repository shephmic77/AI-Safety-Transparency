"""Build the data file for the project website (docs/data/site.json) from pipeline outputs.

Run after run_all.py:  python build_site_data.py

Input:  data/processed/integrated_passages.csv, mit_taxonomy.csv, passages.csv, emb_passages.npy,
        emb_mit_defs.npy, data/sources.csv, the report PDFs in data/raw/docs/ (page counts only),
        and outputs/task_a_*.csv, labeler_eval_mit.csv, integration_value.csv,
        task_b_retrieval_eval.csv, topic_summaries.json
Output: docs/data/site.json

Method: for every grid square (model x risk) the script keeps the passages most similar to the
risk's definition, and shows one sentence of each. All shown sentences go into one shared list
("excerpts") that the squares point into by index. The file also carries the findings tables
and the checked summaries. The site only shows short excerpts with a link to the original
document and page, never full report text.
"""
from datetime import date
import json
import numpy as np
import pandas as pd
import pymupdf
from sentence_transformers import SentenceTransformer
from common import (PROC, OUT, DOCS, SITE, SOURCES_CSV, EMBED_MODEL, UNMAPPED, FOOTER_NOISE,
                    page_link, sentences, shorten)

SITE.mkdir(parents=True, exist_ok=True)
PER_CELL = 3                # excerpts shown per grid square
BROWSE_PER_RISK = 14        # documents listed per risk in the category view
MIN_PASSAGES = 2            # same coverage rule as task_a_coverage.py (shown on the site)
MIN_SUMMARY_PASSAGES = 3    # a summary of only one or two passages is too thin to trust

# What a document is about, when that is not one model. METR's November 2026 assessment covers
# Anthropic's AI R&D as a whole; sources.csv files it under Claude Haiku 5.5 only so that it can be
# matched to an Epoch entry.
ABOUT = {"metr_anthropic_rd": "Anthropic's internal AI R&D"}

# Summary sentences removed after the hand check: each pins a result on one model more tightly
# than its source does (the source says "the models" or describes several models).
SUMMARY_DROP = (
    "Claude Opus 4 showed no catastrophically risky cyber capabilities",
    "general drop in Kimi K2's passing rates",
)

model = SentenceTransformer(EMBED_MODEL, device="cpu")


def best_sentence(text, qv):
    """The sentence of text closest to the vector qv, cut to the excerpt length."""
    sents = sentences(text)
    S = model.encode(sents, normalize_embeddings=True) @ qv
    return shorten(sents[int(np.argmax(S))])


def page_count(doc_id):
    """Number of pages in the local copy of a PDF report (None for web pages)."""
    f = DOCS / f"{doc_id}.pdf"
    if not f.exists():
        return None
    with pymupdf.open(f) as d:
        return d.page_count


def main():
    df = pd.read_csv(PROC / "integrated_passages.csv", dtype={"risk_subdomain": str})
    df["text"] = df.text.str.replace(FOOTER_NOISE, " ", regex=True)      # page-footer canary, not report text
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})
    src = pd.read_csv(SOURCES_CSV)
    about_title = {r.doc_title: ABOUT[r.doc_id] for r in src.itertuples() if r.doc_id in ABOUT}
    is_pdf = dict(zip(src.doc_id, src.format.eq("pdf")))
    Ed = np.load(PROC / "emb_mit_defs.npy")
    qvec = {c: Ed[i] for i, c in enumerate(tax.subdomain)}
    E = np.load(PROC / "emb_passages.npy")
    pid = pd.read_csv(PROC / "passages.csv").passage_id
    E = E[pd.Index(pid).get_indexer(df.passage_id)]
    df["row"] = range(len(df))

    rel = df[(df.risk_subdomain != UNMAPPED) & ~df.is_duplicate]
    lab = rel[rel.source_type == "lab"]
    summ = pd.read_csv(OUT / "task_a_model_summary.csv")
    summ = summ.rename(columns={summ.columns[0]: "model"})      # the first column holds the model names
    rd = df.groupby("model").report_date.first()
    summ["report_date"] = summ.model.map(rd)

    def excerpt(r, code):
        """One quote for the site: the passage's sentence closest to the risk definition, with its link."""
        return {"doc": r.doc_title, "source": r.developer, "kind": r.source_type, "model": ABOUT.get(r.doc_id, r.model),
                "page": int(r.page), "url": page_link(r.url, int(r.page), is_pdf[r.doc_id]),
                "evidence": r.evidence_type, "text": best_sentence(r.text, qvec[code])}

    # model x category cells
    cells = {}
    for (m, c), g in lab.groupby(["model", "risk_subdomain"]):
        g = g.assign(s=E[g.row.values] @ qvec[c]).sort_values("s", ascending=False)
        cells[f"{m}|{c}"] = {"n": len(g), "excerpts": [excerpt(r, c) for _, r in g.head(PER_CELL).iterrows()]}

    # category browser: best passage per document (labs and evaluators)
    browse = {}
    for c in tax.subdomain:
        g = rel[rel.risk_subdomain == c]
        g = g.assign(s=E[g.row.values] @ qvec[c]).sort_values("s", ascending=False).groupby("doc_id").head(1)
        browse[c] = [excerpt(r, c) for _, r in g.head(BROWSE_PER_RISK).iterrows()]

    # pool of the excerpts shown in the grid; cells and the evaluator list point into it by index.
    # (The search box uses its own index of every passage, built by build_search_index.py.)
    pool, seen = [], {}
    def register(e, code):
        """Add an excerpt to the pool once and return its index."""
        k = (e["doc"], e["page"], e["text"])
        if k not in seen:
            seen[k] = len(pool)
            pool.append({**e, "codes": []})
        i = seen[k]
        if code not in pool[i]["codes"]:
            pool[i]["codes"].append(code)
        return i
    for key, v in cells.items():
        v["ids"] = [register(e, key.split("|")[1]) for e in v.pop("excerpts")]
    for c, lst in browse.items():
        browse[c] = [register(e, c) for e in lst]
    gaps = pd.read_csv(OUT / "task_a_gaps.csv", dtype={"subdomain": str})
    lve = pd.read_csv(OUT / "task_a_lab_vs_evaluator.csv")
    ev = pd.read_csv(OUT / "labeler_eval_mit.csv")
    iv = pd.read_csv(OUT / "integration_value.csv", dtype={"subdomain": str})
    tb = pd.read_csv(OUT / "task_b_retrieval_eval.csv")

    # every source document, so the site can link each model name to its report
    documents = [{"id": r.doc_id, "title": r.doc_title, "source": r.developer, "kind": r.source_type,
                  "model": ABOUT.get(r.doc_id, r.model_name), "date": r.report_date, "url": r.url,
                  "pages": page_count(r.doc_id)}
                 for r in src.itertuples()]
    reports = {}
    for d in documents:
        if d["kind"] == "lab":
            reports.setdefault(d["model"], []).append({"title": d["title"], "url": d["url"], "pages": d["pages"]})

    # short cross-lab summaries per risk (written by summarize_topics.py); only checked sentences are shown
    summaries, summary_model = {}, None
    sf = OUT / "topic_summaries.json"
    if sf.exists():
        ts = json.loads(sf.read_text())
        summary_model = ts["meta"]["model"]
        for code, units in ts["summaries"].items():
            keep = []
            for u in units:
                sents = [{"text": x["text"], "cites": [{"model": about_title.get(c["doc_title"], c["model"]), "page": c["page"],
                                                        "url": c["url"]} for c in x["cites"]]}
                         for x in u.get("sentences", []) if x.get("verified") and x.get("cites")
                         and not any(d in x["text"] for d in SUMMARY_DROP)]
                if sents and not u.get("off_topic") and u["n_passages"] >= MIN_SUMMARY_PASSAGES:
                    keep.append({"group": u["group"], "kind": u["kind"], "n": u["n_passages"], "sentences": sents})
            if keep:
                summaries[code] = keep

    site = {
        "categories": tax.rename(columns={"subdomain": "code"}).to_dict("records"),
        "documents": documents,
        "summaries": summaries,
        "summary_model": summary_model,
        "models": [{"model": r.model, "developer": r.developer, "report_date": r.report_date,
                    "reports": reports[r.model],
                    "open_weights": bool(r.open_weights), "eci": None if pd.isna(r.eci) else round(float(r.eci), 1),
                    "risk_passages": int(r.risk_passages), "covered": int(r.subdomains_covered),
                    "checkable_share": float(r.checkable_share)} for r in summ.itertuples()],
        "min_passages": MIN_PASSAGES,
        "excerpts": pool,
        "cells": cells,
        "browse": browse,
        "gaps": gaps[["model", "subdomain", "verification", "keyword_hit_passages"]].to_dict("records"),
        "lab_vs_evaluator": lve.to_dict("records"),
        "labeler_eval": ev.round(3).to_dict("records"),
        "integration": iv.to_dict("records"),
        "retrieval_eval": tb.round(2).to_dict("records"),
        "updated": date.today().isoformat(),
        "corpus": {"documents": int(df.doc_id.nunique()), "models": int(len(summ)), "passages": int(len(df)),
                   "risk_passages": int(len(rel)), "lab_docs": int(df[df.source_type == "lab"].doc_id.nunique()),
                   "evaluator_docs": int(df[df.source_type == "evaluator"].doc_id.nunique())},
    }
    (SITE / "site.json").write_text(json.dumps(site, separators=(",", ":")))
    print(f"wrote {SITE / 'site.json'}: {len(cells)} cells, {len(pool)} unique excerpts")


if __name__ == "__main__":
    main()
