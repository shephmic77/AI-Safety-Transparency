"""Task A: coverage and gap analysis (cross-source query over the integrated table).

Questions answered
 A1  Which MIT risk subdomains does each lab's safety documentation address for each model?
 A2  Which subdomains are "not reported" for a model while most other models' reports cover them?
 A3  What share of each report's risk passages are checkable results (numbers + method)?
 A4  How does breadth of coverage relate to release date, capability (ECI) and open vs closed weights?
 A5  Do independent evaluators focus on different risks than the labs, for the same model?

A subdomain counts as covered by a model's lab documentation when >= MIN_PASSAGES
de-duplicated passages are labelled with it. "Not reported" is always phrased as
"not found in the public report", never "not tested".

Each claimed gap is checked again with two searches over all of the model's lab passages
(keyword rules and similarity to the subdomain definition). Only gaps that both searches
miss are "confirmed".

Input:  data/processed/integrated_passages.csv, mit_taxonomy.csv, passages.csv, emb_passages.npy
Output: outputs/task_a_coverage_counts.csv, task_a_gaps.csv, task_a_never_covered_check.csv,
        task_a_model_summary.csv, task_a_lab_vs_evaluator.csv,
        outputs/figures/task_a_coverage_heatmap.png, task_a_breadth_trends.png
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sentence_transformers import SentenceTransformer
from common import PROC, OUT, FIG, UNMAPPED, EMBED_MODEL
from keywords import keyword_counts

MIN_PASSAGES = 2      # one passage can be a passing mention; two or more count as coverage
GAP_SHARE = 0.5       # a gap = not covered here, but covered by >= half of the other models
# Gap check: a passage this similar to the subdomain definition counts as a possible mention.
VERIFY_SIM = 0.45


def load():
    """All passages, the risk-relevant non-duplicate ones, and the taxonomy."""
    df = pd.read_csv(PROC / "integrated_passages.csv", dtype={"risk_subdomain": str})
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})
    rel = df[(df.risk_subdomain != UNMAPPED) & ~df.is_duplicate].copy()
    return df, rel, tax


def model_order(lab):
    """Models sorted by developer and report date, plus one row of metadata per model."""
    meta = lab.groupby("model").agg(developer=("developer", "first"), release=("release_date", "first"),
                                    report=("report_date", "first"))
    return meta.sort_values(["developer", "report"]).index.tolist(), meta


def main():
    df, rel, tax = load()
    codes = tax.subdomain.tolist()
    short = {r.subdomain: f"{r.subdomain} {r['name'][:44]}" for _, r in tax.iterrows()}
    lab = rel[rel.source_type == "lab"]
    order, meta = model_order(lab)

    # A1 coverage matrix (counts and shares)
    counts = lab.pivot_table(index="model", columns="risk_subdomain", values="passage_id",
                             aggfunc="count", fill_value=0).reindex(index=order, columns=codes, fill_value=0)
    covered = counts >= MIN_PASSAGES
    counts.to_csv(OUT / "task_a_coverage_counts.csv")

    # A2 gaps
    gaps = []
    for m in order:
        others = covered.drop(index=m)
        share_others = others.mean()
        for c in codes:
            if not covered.loc[m, c] and share_others[c] >= GAP_SHARE:
                gaps.append({"model": m, "developer": meta.loc[m, "developer"], "subdomain": c,
                             "subdomain_name": tax.set_index("subdomain").loc[c, "name"],
                             "passages_found": int(counts.loc[m, c]),
                             "share_of_other_models_covering": round(share_others[c], 2)})
    gaps = pd.DataFrame(gaps)
    never = [c for c in codes if not covered[c].any()]

    # Verify each claimed gap with two independent searches over ALL of the model's lab passages
    # (not only the ones the classifier kept): keyword rules, and embedding similarity to the
    # subdomain definition. A gap is "confirmed" only if both come up empty.
    allp = df[(df.source_type == "lab") & ~df.is_duplicate].copy()
    kw = pd.DataFrame([keyword_counts(t) for t in allp.text], index=allp.index)
    E = np.load(PROC / "emb_passages.npy")
    pid_ix = {p: i for i, p in enumerate(pd.read_csv(PROC / "passages.csv").passage_id)}
    Ed = SentenceTransformer(EMBED_MODEL, device="cpu").encode(
        (tax.name + ". " + tax.definition).tolist(), normalize_embeddings=True)
    code_ix = {c: i for i, c in enumerate(codes)}

    def verify(model, code):
        """Search all of one model's lab passages for a subdomain by keywords and by similarity."""
        sub = allp[allp.model == model]
        hits = sub[kw.loc[sub.index, code] > 0]
        sims = E[[pid_ix[p] for p in sub.passage_id]] @ Ed[code_ix[code]]
        j = int(np.argmax(sims)) if len(sims) else None
        emb_hit = j is not None and sims[j] >= VERIFY_SIM
        status = "confirmed gap" if (len(hits) == 0 and not emb_hit) else "possible labeling miss"
        ex = hits.iloc[0] if len(hits) else (sub.iloc[j] if emb_hit else None)
        return pd.Series({"keyword_hit_passages": len(hits),
                          "best_definition_similarity": round(float(sims[j]), 3) if j is not None else None,
                          "verification": status,
                          "evidence_page": None if ex is None else f"{ex.doc_id} p.{ex.page}"})

    if len(gaps):
        gaps = pd.concat([gaps, gaps.apply(lambda r: verify(r.model, r.subdomain), axis=1)], axis=1)
    never_check = pd.DataFrame([{"subdomain": c, "model": m, **verify(m, c).to_dict()}
                                for c in never for m in order])
    never_check.to_csv(OUT / "task_a_never_covered_check.csv", index=False)
    gaps.to_csv(OUT / "task_a_gaps.csv", index=False)

    # A3 + A4 summary per model
    summ = pd.DataFrame({
        "developer": meta.developer,
        "release_date": meta.release,
        "open_weights": lab.groupby("model").open_weights.first(),
        "eci": lab.groupby("model").eci.first(),
        "passages_total": allp.groupby("model").size(),
        "risk_passages": lab.groupby("model").size(),
        "subdomains_covered": covered.sum(axis=1),
        "domains_covered": lab.groupby("model").risk_domain.nunique(),
        "checkable_share": lab.assign(c=lab.evidence_type.eq("checkable result")).groupby("model").c.mean().round(2),
    }).reindex(order)
    summ.to_csv(OUT / "task_a_model_summary.csv")
    summ["report_date"] = lab.groupby("model").report_date.first().reindex(order)
    rho_date, p_date = spearmanr(pd.to_datetime(summ.report_date).astype("int64"), summ.subdomains_covered)
    s_eci = summ.dropna(subset=["eci"])
    rho_eci, p_eci = spearmanr(s_eci.eci, s_eci.subdomains_covered)

    # A5 lab vs evaluator, same model
    ev = rel[rel.source_type == "evaluator"]
    pairs = sorted(set(ev.model) & set(lab.model))
    comp = []
    for m in pairs:
        a = lab[lab.model == m].risk_domain.value_counts(normalize=True)
        b = ev[ev.model == m].risk_domain.value_counts(normalize=True)
        for d in sorted(set(a.index) | set(b.index)):
            comp.append({"model": m, "risk_domain": d, "lab_share": round(a.get(d, 0), 2),
                         "evaluator_share": round(b.get(d, 0), 2),
                         "evaluator": " and ".join(sorted(ev[ev.model == m].developer.unique()))})
    comp = pd.DataFrame(comp)
    comp.to_csv(OUT / "task_a_lab_vs_evaluator.csv", index=False)

    # ---------- figures ----------
    share = counts.div(counts.sum(axis=1), axis=0)
    fig, ax = plt.subplots(figsize=(13, 6.2))
    im = ax.imshow(share.values, cmap="Blues", aspect="auto", vmin=0, vmax=max(0.3, share.values.max()))
    ax.set_xticks(range(len(codes)), [short[c] for c in codes], rotation=60, ha="right", fontsize=8)
    ylabels = [f"{m}  ({meta.loc[m,'developer']}, report {meta.loc[m,'report'][:7]})" for m in order]
    ax.set_yticks(range(len(order)), ylabels, fontsize=9)
    for i in range(len(order)):
        for j in range(len(codes)):
            if not covered.iloc[i, j]:
                ax.text(j, i, "·", ha="center", va="center", fontsize=9, color="#999999")
    ax.set_title("Share of each model's risk passages by MIT risk subdomain (dot = not found in public report)",
                 fontsize=11, loc="left")
    fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01, label="share of risk passages")
    fig.tight_layout()
    fig.savefig(FIG / "task_a_coverage_heatmap.png", dpi=170)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, lbl in [(axes[0], "report date"), (axes[1], "Epoch Capabilities Index")]:
        for ow, mk in [(False, "o"), (True, "s")]:
            s = summ[summ.open_weights == ow]
            xx = pd.to_datetime(s.report_date) if lbl == "report date" else s.eci
            ax.scatter(xx, s.subdomains_covered, marker=mk, s=45, color="#1f4e8c" if not ow else "#d9822b",
                       label="open weights" if ow else "closed weights")
        for m, r in summ.iterrows():
            xv = pd.to_datetime(r.report_date) if lbl == "report date" else r.eci
            if pd.notna(xv):
                dy = -11 if m == "Claude Opus 5" else 4          # move one label down so it does not overlap
                ax.annotate(m, (xv, r.subdomains_covered), fontsize=7, xytext=(4, dy), textcoords="offset points")
        ax.set_xlabel(lbl)
        ax.set_ylim(0, 18)
        ax.set_ylabel("MIT subdomains covered (of 24)")
    axes[0].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    axes[0].xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
    axes[0].tick_params(axis="x", labelsize=8)
    axes[0].legend(fontsize=8, loc="lower left")
    fig.suptitle("Breadth of risk coverage in lab safety documentation", x=0.01, ha="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / "task_a_breadth_trends.png", dpi=170)
    plt.close(fig)

    # ---------- console report ----------
    print("A1/A3/A4  Model summary (lab documentation only):")
    print(summ.to_string())
    print(f"\nA4  Spearman rho, breadth vs report date = {rho_date:.2f} (p={p_date:.2f}); "
          f"vs ECI = {rho_eci:.2f} (p={p_eci:.2f}); n={len(summ)} models")
    ow = summ.groupby("open_weights")[["subdomains_covered", "checkable_share", "risk_passages"]].mean().round(2)
    print("    Open vs closed weights (mean):\n" + ow.to_string())
    print(f"\nA2  Gaps (not found in the public report, but covered by >= {GAP_SHARE:.0%} of other models): {len(gaps)}")
    if len(gaps):
        print(gaps.verification.value_counts().to_string())
        conf = gaps[gaps.verification == "confirmed gap"]
        print("    Confirmed gaps by model:\n" + conf.groupby("model").subdomain.apply(lambda s: ", ".join(s)).to_string())
    print(f"    Subdomains the classifier assigns to no lab report: {', '.join(short[c] for c in never)}")
    nc = never_check.groupby("subdomain").verification.apply(lambda s: (s == "possible labeling miss").sum())
    print("    ...of which, models where keyword/embedding search still finds relevant text:\n" + nc.to_string())
    print("\nA5  Lab vs independent evaluator, same model (share of risk passages by domain):")
    print(comp.to_string(index=False))


if __name__ == "__main__":
    main()
