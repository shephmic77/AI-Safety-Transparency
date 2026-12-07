"""Value-of-integration comparison (single-source baseline vs integrated pipeline).

Baseline = what a reader can do with the reports alone: keyword search over the raw
text with no shared schema, no classifier, and no Epoch join. We compare its coverage
matrix (model x subdomain covered?) with the integrated pipeline's, and list which Task A
questions the baseline cannot answer at all.

Input:  data/processed/integrated_passages.csv, mit_taxonomy.csv, model_links.csv
Output: outputs/integration_value.csv and a printed summary
"""
import pandas as pd
from sklearn.metrics import cohen_kappa_score
from common import PROC, OUT, UNMAPPED
from keywords import keyword_counts

MIN_PASSAGES = 2        # same coverage rule as task_a_coverage.py, so the two matrices compare fairly


def main():
    df = pd.read_csv(PROC / "integrated_passages.csv", dtype={"risk_subdomain": str})
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})
    codes = tax.subdomain.tolist()
    lab = df[(df.source_type == "lab") & ~df.is_duplicate].copy()
    models = sorted(lab.model.unique())

    # Integrated: fused labels
    rel = lab[lab.risk_subdomain != UNMAPPED]
    fused = rel.pivot_table(index="model", columns="risk_subdomain", values="passage_id", aggfunc="count",
                            fill_value=0).reindex(index=models, columns=codes, fill_value=0) >= MIN_PASSAGES

    # Baseline: keyword hits on raw passages (a passage may count for several subdomains)
    kw = pd.DataFrame([keyword_counts(t) for t in lab.text], index=lab.index)[codes] > 0
    kw["model"] = lab.model.values
    base = kw.groupby("model").sum().reindex(index=models, columns=codes, fill_value=0) >= MIN_PASSAGES

    a, b = fused.values.ravel(), base.values.ravel()
    agree = float((a == b).mean())
    kappa = cohen_kappa_score(a, b)
    per_sd = pd.DataFrame({"subdomain": codes, "fused_models_covered": fused.sum().values,
                           "keyword_baseline_models_covered": base.sum().values})
    per_sd["difference"] = per_sd.keyword_baseline_models_covered - per_sd.fused_models_covered
    per_sd.to_csv(OUT / "integration_value.csv", index=False)

    links = pd.read_csv(PROC / "model_links.csv")
    print("Single-source baseline (keyword search over raw reports) vs integrated pipeline")
    print(f"  Cell agreement on 'covered?' (models x 24 subdomains): {agree:.0%}; Cohen's kappa = {kappa:.2f}")
    print(f"  Cells baseline calls covered: {b.sum()} vs integrated: {a.sum()} "
          f"(keywords over-count: e.g. 'energy', 'bias', 'weapon' appear in unrelated contexts)")
    print(per_sd.sort_values("difference").to_string(index=False))
    print("\nQuestions the baseline cannot answer without the Epoch join (entity resolution):")
    print(f"  - coverage vs capability: ECI available for {links.eci.notna().sum()}/{len(links)} reports only via Epoch")
    print(f"  - open vs closed weights: accessibility for {links.accessibility.notna().sum()}/{len(links)} reports only via Epoch")
    print("  - cross-lab comparison in common categories: requires the MIT schema (raw keywords have no shared labels)")


if __name__ == "__main__":
    main()
