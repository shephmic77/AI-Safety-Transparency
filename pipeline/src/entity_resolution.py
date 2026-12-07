"""Step 3: entity resolution. Match each report's model name to an Epoch AI record.

Method
1. Block by developer: only Epoch models from the same organization are candidates
   (report developer names are mapped to Epoch's organization strings).
2. Normalize names (lowercase, drop punctuation and the developer prefix, unify "-"/" ").
3. Score candidates with RapidFuzz token_sort_ratio on normalized names; an exact
   normalized match scores 100.
4. Verify with dates: the Epoch publication date should fall within 120 days before
   the report date. Matches that fail the date check are kept but flagged for review.
5. Join the Epoch Capabilities Index (ECI) on the matched Epoch model name.

Output: data/processed/model_links.csv (one row per report) and a printed match log.
"""
import re
import pandas as pd
from rapidfuzz import fuzz
from common import EPOCH_CSV, ECI_CSV, SOURCES_CSV, PROC

ORG_MAP = {"Anthropic": "Anthropic", "OpenAI": "OpenAI", "Google DeepMind": "Google DeepMind",
           "Meta AI": "Meta AI", "Moonshot": "Moonshot", "DeepSeek": "DeepSeek"}
# Evaluator reports describe another developer's model: map model name -> developer
EVAL_TARGET_ORG = {"GPT-5": "OpenAI", "o3": "OpenAI", "Claude Haiku 5.5": "Anthropic",
                   "Kimi K2.5": "Moonshot", "DeepSeek V4 Pro": "DeepSeek",
                   "Claude Opus 5.5": "Anthropic", "GPT-5.5": "OpenAI", "GPT-6.2 Astra": "OpenAI", "Kimi K3": "Moonshot"}
MAX_DAYS_BEFORE = 120


def normalize(name: str, org: str = "") -> str:
    s = name.lower()
    for prefix in ("claude ", "openai ", "google ", "meta "):
        s = s.removeprefix(prefix)
    s = re.sub(r"[-_/()]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def match_one(model_name, org, report_date, epoch):
    cands = epoch[epoch["Organization"].fillna("").str.contains(org, regex=False)].copy()
    target = normalize(model_name)
    cands["norm"] = cands["Model"].map(normalize)
    cands["score"] = cands["norm"].map(lambda n: 100 if n == target else fuzz.token_sort_ratio(n, target))
    cands = cands.sort_values(["score", "Publication date"], ascending=[False, True])
    if cands.empty:
        return None
    best = cands.iloc[0]
    gap = (pd.Timestamp(report_date) - pd.Timestamp(best["Publication date"])).days
    date_ok = 0 <= gap <= MAX_DAYS_BEFORE
    runner_up = cands.iloc[1] if len(cands) > 1 else None
    if best["score"] == 100 and date_ok:
        status = "matched"
    elif best["score"] >= 85 and date_ok:
        status = "matched (fuzzy)"
    else:
        status = "review: " + ("date mismatch" if not date_ok else "low name score")
    return {"epoch_model": best["Model"], "name_score": int(best["score"]), "epoch_date": best["Publication date"],
            "days_report_after_release": gap, "match_status": status,
            "runner_up": None if runner_up is None else f"{runner_up['Model']} ({int(runner_up['score'])})",
            "open_weights": str(best.get("Model accessibility", "")).startswith("Open weights"),
            "accessibility": best.get("Model accessibility"),
            "training_compute_flop": best.get("Training compute (FLOP)")}


def main():
    epoch = pd.read_csv(EPOCH_CSV, low_memory=False)
    eci = pd.read_csv(ECI_CSV)[["Model", "eci"]].rename(columns={"Model": "epoch_model"})
    src = pd.read_csv(SOURCES_CSV)
    rows = []
    for _, r in src.iterrows():
        org = ORG_MAP.get(r["developer"]) or EVAL_TARGET_ORG.get(r["model_name"])
        m = match_one(r["model_name"], org, r["report_date"], epoch) or {"match_status": "no candidate"}
        rows.append({"doc_id": r["doc_id"], "source_type": r["source_type"], "developer": r["developer"],
                     "model_developer": org, "model_name": r["model_name"], "report_date": r["report_date"], **m})
    links = pd.DataFrame(rows).merge(eci, on="epoch_model", how="left")
    links.to_csv(PROC / "model_links.csv", index=False)
    cols = ["doc_id", "model_name", "epoch_model", "name_score", "days_report_after_release", "match_status", "eci"]
    print(links[cols].to_string(index=False))
    ok = links["match_status"].str.startswith("matched").mean()
    print(f"\nMatch coverage: {ok:.0%} automatically matched; "
          f"{(~links.match_status.str.startswith('matched')).sum()} flagged for review; "
          f"ECI available for {links.eci.notna().sum()}/{len(links)} reports")


if __name__ == "__main__":
    main()
