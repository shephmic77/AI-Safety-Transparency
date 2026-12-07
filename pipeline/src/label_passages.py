"""Step 4: schema alignment + classifier fusion.

Every passage gets an MIT risk subdomain (or "unmapped") from several labelers:

  L1  kNN on embeddings     : similarity-weighted vote of the 10 nearest MIT risk statements
  L2  definition similarity : cosine similarity to each subdomain's name + definition
  L3  keyword rules         : hits per subdomain (keywords.py)
  L4  LLM classifier        : optional, runs only when ANTHROPIC_API_KEY is set (llm_labeler.py)

Fusion: a multinomial logistic-regression stacker learns how to weight L1-L3 from the
MIT Repository's own labelled risk statements (features computed out-of-fold so the
stacker never sees a statement's own label). When L4 is available the final label is a
majority vote of {stacker, LLM, kNN}, ties going to the LLM.

Relevance gate: a passage is risk-relevant if its best similarity to any MIT statement is
>= RELEVANCE_STRONG, or >= RELEVANCE_WEAK with at least one risk keyword; otherwise it is
labelled "unmapped" (e.g. benchmark tables, training details).

Also tags evidence_type (checkable result vs claim only) with rules; the LLM can refine it.

Input:  data/processed/mit_taxonomy.csv, mit_risks.csv, passages.csv, and llm_labels.json if present
Output: data/processed/passage_labels.csv, outputs/labeler_eval_mit.csv, and cached embeddings
        data/processed/emb_mit_risks.npy, emb_mit_defs.npy, emb_passages.npy
"""
import json
import re
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import GroupKFold
from sentence_transformers import SentenceTransformer
from common import PROC, OUT, EMBED_MODEL, RELEVANCE_STRONG, RELEVANCE_WEAK, UNMAPPED
from keywords import keyword_counts

K = 10          # number of nearest MIT statements that vote in the kNN labeler


def embed(model, texts, name):
    """Normalized embeddings of texts, cached in data/processed/emb_<name>.npy."""
    cache = PROC / f"emb_{name}.npy"
    if cache.exists():
        arr = np.load(cache)
        if len(arr) == len(texts):
            return arr
    arr = model.encode(list(texts), batch_size=64, normalize_embeddings=True, show_progress_bar=True)
    np.save(cache, arr)
    return arr


def knn_probs(sims, train_labels, codes, k=K):
    """Similarity-weighted vote of the k nearest labelled MIT statements -> (n, 24) probs."""
    idx = np.argsort(-sims, axis=1)[:, :k]
    code_ix = {c: i for i, c in enumerate(codes)}
    lab = np.array([code_ix[c] for c in train_labels])
    P = np.zeros((sims.shape[0], len(codes)))
    for i in range(sims.shape[0]):
        w = np.clip(sims[i, idx[i]], 0, None)
        np.add.at(P[i], lab[idx[i]], w)
    P /= P.sum(1, keepdims=True) + 1e-9
    return P


def keyword_matrix(texts, codes):
    """(n texts, 24) matrix of keyword hit counts."""
    return np.array([[keyword_counts(t)[c] for c in codes] for t in texts], dtype=float)


def features(knnP, defsim, kw):
    """Stacker input: kNN votes, definition similarities and log keyword counts side by side."""
    return np.hstack([knnP, defsim, np.log1p(kw)])


def evidence_type(text: str) -> str:
    """'checkable result' if the text has a number and a test method word, else 'claim only'."""
    has_number = re.search(r"\d+(\.\d+)?\s?(%|x\b|/\d+|percent| of \d+)", text) or \
        re.search(r"\b(score|rate|accuracy|pass@|success)\w*\b[^.]{0,40}\d", text, re.I)
    has_method = re.search(r"\b(evaluat|test(ed|ing)?|benchmark|trial|measur|run|sample|n ?=|tasks?)\b", text, re.I)
    return "checkable result" if (has_number and has_method) else "claim only"


def main():
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})
    risks = pd.read_csv(PROC / "mit_risks.csv", dtype={"subdomain": str})
    passages = pd.read_csv(PROC / "passages.csv")
    codes = list(tax.subdomain)

    model = SentenceTransformer(EMBED_MODEL, device="cpu")
    E_r = embed(model, risks.text, "mit_risks")
    E_d = embed(model, (tax.name + ". " + tax.definition), "mit_defs")
    E_p = embed(model, passages.text, "passages")

    # ---------- Evaluate labelers on MIT's own labels (grouped by source framework) ----------
    y = risks.subdomain.values
    groups = risks.paper_id.values
    n = len(risks)
    knn_oof = np.zeros((n, len(codes)))
    gkf = GroupKFold(n_splits=5)
    for tr, te in gkf.split(E_r, y, groups):
        knn_oof[te] = knn_probs(E_r[te] @ E_r[tr].T, y[tr], codes)
    def_r = E_r @ E_d.T
    kw_r = keyword_matrix(risks.text, codes)
    X_r = features(knn_oof, def_r, kw_r)

    stack_oof = np.empty(n, dtype=object)
    for tr, te in gkf.split(X_r, y, groups):
        clf = LogisticRegression(max_iter=3000, C=2.0, class_weight="balanced").fit(X_r[tr], y[tr])
        stack_oof[te] = clf.predict(X_r[te])

    c = np.array(codes)
    kw_pred = np.where(kw_r.max(1) > 0, c[kw_r.argmax(1)], UNMAPPED)
    preds = {"L1 kNN embeddings": c[knn_oof.argmax(1)],
             "L2 definition similarity": c[def_r.argmax(1)],
             "L3 keyword rules": kw_pred}
    votes = np.stack(list(preds.values()), 1)
    majority = [pd.Series(v[v != UNMAPPED]).mode().iloc[0] if (v != UNMAPPED).any() else UNMAPPED for v in votes]
    preds["Majority vote (L1-L3)"] = np.array(majority)
    preds["Fused: LR stacker (L1-L3)"] = stack_oof.astype(str)
    ev = pd.DataFrame([{"labeler": k, "accuracy": accuracy_score(y, v),
                        "macro_f1": f1_score(y, v, labels=codes, average="macro", zero_division=0),
                        "coverage": float(np.mean(v != UNMAPPED))} for k, v in preds.items()])
    ev.to_csv(OUT / "labeler_eval_mit.csv", index=False)
    print("\nLabeler evaluation on MIT risk statements (5-fold, grouped by source framework):")
    print(ev.to_string(index=False, float_format="%.3f"))

    # ---------- Label report passages ----------
    stacker = LogisticRegression(max_iter=3000, C=2.0, class_weight="balanced").fit(X_r, y)
    S_pr = E_p @ E_r.T
    knn_p = knn_probs(S_pr, y, codes)
    def_p = E_p @ E_d.T
    kw_p = keyword_matrix(passages.text, codes)
    proba = stacker.predict_proba(features(knn_p, def_p, kw_p))
    stack_label = stacker.classes_[proba.argmax(1)]
    best_sim = S_pr.max(1)
    relevant = (best_sim >= RELEVANCE_STRONG) | ((best_sim >= RELEVANCE_WEAK) & (kw_p.max(1) > 0))

    out = passages[["passage_id", "doc_id", "page"]].copy()
    out["best_mit_similarity"] = best_sim.round(3)
    out["label_knn"] = c[knn_p.argmax(1)]
    out["label_definition"] = c[def_p.argmax(1)]
    out["label_keyword"] = np.where(kw_p.max(1) > 0, c[kw_p.argmax(1)], UNMAPPED)
    out["label_stacker"] = stack_label
    out["stacker_confidence"] = proba.max(1).round(3)
    out["nearest_mit_risk"] = risks.text.values[S_pr.argmax(1)]

    # Optional LLM labeler (cached; only if a key is configured)
    llm_path = PROC / "llm_labels.json"
    llm = json.load(open(llm_path)) if llm_path.exists() else {}
    out["label_llm"] = out.passage_id.map(lambda p: llm.get(p, {}).get("subdomain"))
    if out.label_llm.notna().any():
        def vote(r):
            vs = [r.label_stacker, r.label_llm, r.label_knn]
            m = pd.Series(vs).value_counts()
            return m.index[0] if m.iloc[0] >= 2 else r.label_llm
        out["fused_label"] = out.apply(lambda r: vote(r) if pd.notna(r.label_llm) else r.label_stacker, axis=1)
    else:
        out["fused_label"] = out["label_stacker"]
    out.loc[~relevant, "fused_label"] = UNMAPPED
    agree = out[["label_knn", "label_definition", "label_keyword", "label_stacker"]].eq(out.fused_label, axis=0).sum(axis=1)
    out["labelers_agreeing"] = np.where(relevant, agree, 0)
    out["evidence_type"] = passages.text.map(evidence_type)
    out.to_csv(PROC / "passage_labels.csv", index=False)

    print(f"\nPassages labelled: {len(out)}; risk-relevant: "
          f"{relevant.sum()} ({relevant.mean():.0%})")
    print(out[out.fused_label != UNMAPPED].fused_label.value_counts().to_string())


if __name__ == "__main__":
    main()
