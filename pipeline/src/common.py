"""Shared paths and helpers for the DS320 system-card integration pipeline."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"
DOCS = RAW / "docs"
PROC = DATA / "processed"
OUT = ROOT / "outputs"
FIG = OUT / "figures"
for p in (RAW, DOCS, PROC, OUT, FIG):
    p.mkdir(parents=True, exist_ok=True)

MIT_XLSX = RAW / "mit_airisk.xlsx"
EPOCH_CSV = RAW / "epoch_all_models.csv"
ECI_CSV = RAW / "epoch_eci_scores.csv"
SOURCES_CSV = DATA / "sources.csv"

# MIT AI Risk Repository v4 (Dec 2025) sheet names
MIT_DB_SHEET = "AI Risk Database v4"
MIT_TAX_SHEET = "Domain Taxonomy of AI Risks v1"

# Small, fast sentence-embedding model (CPU friendly). Swap for all-mpnet-base-v2 for higher quality.
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# A passage is "risk-relevant" if its best cosine similarity to any MIT risk statement is
# >= RELEVANCE_STRONG, or >= RELEVANCE_WEAK and it contains at least one risk keyword.
# Otherwise it is labelled "unmapped" (not forced into a category).
RELEVANCE_STRONG = 0.50
RELEVANCE_WEAK = 0.42

UNMAPPED = "unmapped"

# Page-footer text that is not report content. The independent Kimi K2.5 evaluation prints a
# training-data canary on every page, and the PDF extraction keeps it at the end of 84 passages.
# The site builders remove it before choosing excerpts. (To do: strip it in extract_passages.py
# on the next full re-run, so labels and embeddings no longer see it either.)
FOOTER_NOISE = re.compile(
    r"canary GUID .{0,160}?EVAL CANARY DO NOT TRAIN "
    r"This document may not be used (?:to train|for training) machine learning models\.?", re.I)


def norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip()


def subdomain_code(s) -> str | None:
    """'4.2 > Cyberattacks, ...' -> '4.2'."""
    m = re.match(r"\s*(\d\.\d)", str(s))
    return m.group(1) if m else None
