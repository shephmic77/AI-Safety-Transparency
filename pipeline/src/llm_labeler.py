"""Optional labeler 4 (LLM) and Task B summaries. Runs only when ANTHROPIC_API_KEY is set.

  python llm_labeler.py --limit 300     # label up to 300 risk-relevant passages (cached)

Labels are cached in data/processed/llm_labels.json and picked up automatically by
label_passages.py (majority vote of stacker, LLM and kNN). Not run for the preliminary
outputs: no API key was available in the build environment.

Input:  data/processed/mit_taxonomy.csv, passages.csv, passage_labels.csv
Output: data/processed/llm_labels.json (passage_id -> {subdomain, evidence_type})
"""
import argparse
import json
import os
import pandas as pd
from common import PROC

MODEL = os.environ.get("LLM_MODEL", "claude-haiku-4-5")


def client():
    """Anthropic API client (imported here so the rest of the pipeline does not need the package)."""
    import anthropic
    return anthropic.Anthropic()


def classify(text, tax):
    """Ask the model for one subdomain code (or 'none') and an evidence type for one passage."""
    menu = "\n".join(f"{r.subdomain} {r['name']}: {r.definition}" for _, r in tax.iterrows())
    prompt = (f"Classify this passage from an AI lab safety report into ONE MIT AI risk subdomain, "
              f"or 'none' if it does not discuss a risk.\n\nSubdomains:\n{menu}\n\nPassage:\n{text}\n\n"
              'Answer as JSON: {"subdomain": "<code or none>", "evidence_type": '
              '"checkable result" | "claim only"}')
    msg = client().messages.create(model=MODEL, max_tokens=60, messages=[{"role": "user", "content": prompt}])
    return json.loads(msg.content[0].text.strip().strip("`").removeprefix("json"))


def summarize(topic, hits):
    """Short bullet summary of the top 16 hits, used by task_b_search.py when a key is set."""
    ctx = "\n\n".join(f"[{r.doc_title}, p.{r.page}] {r.text}" for _, r in hits.head(16).iterrows())
    prompt = (f"Using ONLY the passages below, summarize in 3-6 bullet points what each source says about: "
              f"{topic}. Cite [document, page] after each point. Say 'not found' rather than guessing.\n\n{ctx}")
    msg = client().messages.create(model=MODEL, max_tokens=600, messages=[{"role": "user", "content": prompt}])
    return msg.content[0].text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=300)
    a = ap.parse_args()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY to run the LLM labeler.")
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})
    p = pd.read_csv(PROC / "passages.csv").merge(pd.read_csv(PROC / "passage_labels.csv"), on="passage_id")
    path = PROC / "llm_labels.json"
    cache = json.load(open(path)) if path.exists() else {}
    todo = p[(p.fused_label != "unmapped") & ~p.passage_id.isin(cache)].head(a.limit)
    for _, r in todo.iterrows():
        try:
            cache[r.passage_id] = classify(r.text, tax)
        except Exception as e:  # keep going; failures are simply left unlabelled
            print("skip", r.passage_id, e)
        json.dump(cache, open(path, "w"))
    print(f"LLM labels cached: {len(cache)}")


if __name__ == "__main__":
    main()
