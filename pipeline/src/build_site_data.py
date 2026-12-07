"""Build the data file for the project website (docs/data/site.json) from pipeline outputs.

Run after run_all.py:  python build_site_data.py

The site only shows short excerpts (one sentence per passage) with a link to the original
document and page, never full report text.
"""
import base64
import json
import re
import numpy as np
import pandas as pd
import pymupdf
from sentence_transformers import SentenceTransformer
from common import PROC, OUT, ROOT, DOCS, EMBED_MODEL, UNMAPPED

SITE = ROOT.parent / "docs" / "data"
SITE.mkdir(parents=True, exist_ok=True)
MAX_WORDS = 48
PER_CELL = 3
MIN_PASSAGES = 2

model = SentenceTransformer(EMBED_MODEL, device="cpu")


def clean(s):
    s = re.sub(r"(\w)- (\w)", r"\1\2", s)          # undo PDF line-break hyphens
    return re.sub(r"\s+", " ", s).strip()


def best_sentence(text, qv):
    sents = [clean(s) for s in re.split(r"(?<=[.!?])\s+", text) if 8 <= len(s.split()) <= 70] or [clean(text)]
    S = model.encode(sents, normalize_embeddings=True) @ qv
    s = sents[int(np.argmax(S))]
    w = s.split()
    return " ".join(w[:MAX_WORDS]) + (" ..." if len(w) > MAX_WORDS else "")


def link(url, page, fmt_pdf):
    return f"{url}#page={page}" if fmt_pdf else url


def page_count(doc_id):
    """Number of pages in the local copy of a PDF report (None for web pages)."""
    f = DOCS / f"{doc_id}.pdf"
    if not f.exists():
        return None
    with pymupdf.open(f) as d:
        return d.page_count


def main():
    df = pd.read_csv(PROC / "integrated_passages.csv", dtype={"risk_subdomain": str})
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})
    src = pd.read_csv(ROOT / "data" / "sources.csv")
    is_pdf = dict(zip(src.doc_id, src.format.eq("pdf")))
    Ed = np.load(PROC / "emb_mit_defs.npy")
    qvec = {c: Ed[i] for i, c in enumerate(tax.subdomain)}
    E = np.load(PROC / "emb_passages.npy")
    pid = pd.read_csv(PROC / "passages.csv").passage_id
    E = E[pd.Index(pid).get_indexer(df.passage_id)]
    df["row"] = range(len(df))

    rel = df[(df.risk_subdomain != UNMAPPED) & ~df.is_duplicate]
    lab = rel[rel.source_type == "lab"]
    summ = pd.read_csv(OUT / "task_a_model_summary.csv").rename(columns={"Unnamed: 0": "model"})
    if "model" not in summ.columns:
        summ = summ.rename(columns={summ.columns[0]: "model"})
    rd = df.groupby("model").report_date.first()
    summ["report_date"] = summ.model.map(rd)

    def excerpt(r, code):
        return {"doc": r.doc_title, "source": r.developer, "kind": r.source_type, "model": r.model,
                "page": int(r.page), "url": link(r.url, int(r.page), is_pdf[r.doc_id]),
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
        browse[c] = [excerpt(r, c) for _, r in g.head(14).iterrows()]

    # search index: every excerpt shown on the site, embedded with the same model the pipeline uses
    # (all-MiniLM-L6-v2), stored as int8 so the browser can run live semantic search with transformers.js
    pool, seen = [], {}
    def register(e, code):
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
    V = model.encode([p["text"] for p in pool], normalize_embeddings=True)
    Q = np.clip(np.round(V * 127), -127, 127).astype(np.int8)
    search = {"dim": int(V.shape[1]), "vectors": base64.b64encode(Q.tobytes()).decode(),
              "categories": base64.b64encode(np.clip(np.round(Ed * 127), -127, 127).astype(np.int8).tobytes()).decode()}

    gaps = pd.read_csv(OUT / "task_a_gaps.csv", dtype={"subdomain": str})
    lve = pd.read_csv(OUT / "task_a_lab_vs_evaluator.csv")
    ev = pd.read_csv(OUT / "labeler_eval_mit.csv")
    iv = pd.read_csv(OUT / "integration_value.csv", dtype={"subdomain": str})
    tb = pd.read_csv(OUT / "task_b_retrieval_eval.csv")

    # every source document, so the site can link each model name to its report
    documents = [{"id": r.doc_id, "title": r.doc_title, "source": r.developer, "kind": r.source_type,
                  "model": r.model_name, "date": r.report_date, "url": r.url, "pages": page_count(r.doc_id)}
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
                sents = [{"text": x["text"], "cites": [{"model": c["model"], "page": c["page"], "url": c["url"]} for c in x["cites"]]}
                         for x in u.get("sentences", []) if x.get("verified") and x.get("cites")]
                if sents and not u.get("off_topic"):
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
        "search": search,
        "cells": cells,
        "browse": browse,
        "gaps": gaps[["model", "subdomain", "verification", "keyword_hit_passages"]].to_dict("records"),
        "lab_vs_evaluator": lve.to_dict("records"),
        "labeler_eval": ev.round(3).to_dict("records"),
        "integration": iv.to_dict("records"),
        "retrieval_eval": tb.round(2).to_dict("records"),
        "corpus": {"documents": int(df.doc_id.nunique()), "passages": int(len(df)),
                   "risk_passages": int(len(rel)), "lab_docs": int(df[df.source_type == "lab"].doc_id.nunique()),
                   "evaluator_docs": int(df[df.source_type == "evaluator"].doc_id.nunique())},
    }
    (SITE / "site.json").write_text(json.dumps(site, separators=(",", ":")))
    print(f"wrote {SITE / 'site.json'}: {len(cells)} cells, {len(pool)} unique excerpts in the search index")


if __name__ == "__main__":
    main()
