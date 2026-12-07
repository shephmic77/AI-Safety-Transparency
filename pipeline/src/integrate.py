"""Step 5: build the integrated table in the shared (mediated) schema.

Input:  data/processed/passages.csv, passage_labels.csv, model_links.csv, mit_taxonomy.csv,
        emb_passages.npy, and data/sources.csv
Output: data/processed/integrated_passages.csv, one row per passage:

Passage(passage_id, source_type, developer, model, epoch_model, doc_id, doc_title, page, text,
        risk_domain, risk_subdomain, subdomain_name, label_confidence, labelers_agreeing,
        evidence_type, release_date, report_date, open_weights, eci, is_duplicate)

Joins: passages (reports) + labels (MIT schema) + model_links (Epoch / ECI) + sources.
Duplicates: near-identical passages within a model's documents (cosine >= 0.95, e.g.
text repeated between a model card and its safety-framework report) are flagged and
excluded from counts. Missing Epoch fields (e.g. no ECI score) stay null.
"""
import numpy as np
import pandas as pd
from common import PROC, SOURCES_CSV, UNMAPPED

# Two passages of the same model with cosine similarity at or above this are near-identical
# text (for example a paragraph copied from a model card into its safety-framework report).
DUP_SIM = 0.95


def main():
    p = pd.read_csv(PROC / "passages.csv")
    lab = pd.read_csv(PROC / "passage_labels.csv", dtype={"fused_label": str})
    links = pd.read_csv(PROC / "model_links.csv")
    src = pd.read_csv(SOURCES_CSV)[["doc_id", "doc_title", "url"]]
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})

    df = (p.merge(lab, on=["passage_id", "doc_id", "page"])
           .merge(links[["doc_id", "source_type", "developer", "model_name", "model_developer", "epoch_model",
                         "epoch_date", "report_date", "open_weights", "eci", "match_status"]], on="doc_id")
           .merge(src, on="doc_id")
           .merge(tax.rename(columns={"subdomain": "fused_label", "name": "subdomain_name", "domain": "risk_domain"})
                  [["fused_label", "subdomain_name", "risk_domain"]], on="fused_label", how="left"))
    df = df.rename(columns={"fused_label": "risk_subdomain", "model_name": "model",
                            "stacker_confidence": "label_confidence", "epoch_date": "release_date"})
    df.loc[df.risk_subdomain == UNMAPPED, ["subdomain_name", "risk_domain"]] = UNMAPPED

    # near-duplicate detection within each model
    E = np.load(PROC / "emb_passages.npy")
    pos = {pid: i for i, pid in enumerate(p.passage_id)}
    df["is_duplicate"] = False
    for _, g in df.groupby("model"):
        ix = np.array([pos[x] for x in g.passage_id])
        S = E[ix] @ E[ix].T
        np.fill_diagonal(S, 0)
        dup = np.triu(S >= DUP_SIM).any(axis=0)       # later copy of an earlier passage
        df.loc[g.index[dup], "is_duplicate"] = True

    cols = ["passage_id", "source_type", "developer", "model", "model_developer", "epoch_model", "doc_id", "doc_title",
            "url", "page", "text", "risk_domain", "risk_subdomain", "subdomain_name", "label_confidence",
            "labelers_agreeing", "label_knn", "label_definition", "label_keyword", "label_llm", "evidence_type",
            "best_mit_similarity", "nearest_mit_risk", "release_date", "report_date", "open_weights", "eci",
            "match_status", "is_duplicate"]
    df = df[cols]
    df.to_csv(PROC / "integrated_passages.csv", index=False)
    rel = df[(df.risk_subdomain != UNMAPPED) & ~df.is_duplicate]
    print(f"Integrated table: {len(df)} passages x {len(cols)} columns; duplicates flagged: {df.is_duplicate.sum()}")
    print(f"Risk-relevant, de-duplicated passages: {len(rel)} across {rel.model.nunique()} models, "
          f"{rel.doc_id.nunique()} documents")


if __name__ == "__main__":
    main()
