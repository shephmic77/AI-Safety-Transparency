"""Shared paths, settings and small text helpers for every pipeline step.

Inputs: none. Importing this module creates the data/ and outputs/ folders if they are missing.

All steps read and write files through the paths below, so a teaching assistant can find every
file in one place. The excerpt helpers at the end are shared by build_site_data.py and
build_search_index.py, so the grid and the search show the same sentence for a passage.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"
DOCS = RAW / "docs"
PROC = DATA / "processed"
OUT = ROOT / "outputs"
FIG = OUT / "figures"
SITE = ROOT.parent / "docs" / "data"
for p in (RAW, DOCS, PROC, OUT, FIG):
    p.mkdir(parents=True, exist_ok=True)

MIT_XLSX = RAW / "mit_airisk.xlsx"
EPOCH_CSV = RAW / "epoch_all_models.csv"
ECI_CSV = RAW / "epoch_eci_scores.csv"
SOURCES_CSV = DATA / "sources.csv"

# MIT AI Risk Repository v4 (Dec 2025) sheet names
MIT_DB_SHEET = "AI Risk Database v4"
MIT_TAX_SHEET = "Domain Taxonomy of AI Risks v1"

# Small, fast sentence-embedding model that runs on a CPU. The website runs the same model in the browser.
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# Relevance gate. A passage is about a risk if its best cosine similarity to any MIT risk statement
# is at least RELEVANCE_STRONG, or at least RELEVANCE_WEAK and it also contains a risk keyword
# (the keyword is the extra evidence the lower bar needs). Other passages are labeled "unmapped",
# so they are not forced into a category.
RELEVANCE_STRONG = 0.50
RELEVANCE_WEAK = 0.42

UNMAPPED = "unmapped"

# Page-footer text that is not report content. The independent Kimi K2.5 evaluation prints a
# training-data canary on every page. extract_passages.py removes it from each text block, but
# 84 passages in the current processed data still end with it, so the site builders remove it
# again before they choose excerpts.
FOOTER_NOISE = re.compile(
    r"canary GUID .{0,160}?EVAL CANARY DO NOT TRAIN "
    r"This document may not be used (?:to train|for training) machine learning models\.?", re.I)

# Longest excerpt the website shows for one passage, in words.
EXCERPT_WORDS = 48


def norm_space(s: str) -> str:
    """Collapse all runs of whitespace to one space."""
    return re.sub(r"\s+", " ", str(s)).strip()


def subdomain_code(s) -> str | None:
    """'4.2 > Cyberattacks, ...' -> '4.2'."""
    m = re.match(r"\s*(\d\.\d)", str(s))
    return m.group(1) if m else None


def page_link(url, page, is_pdf):
    """Link to one page of a PDF (browsers understand #page=N). Web pages get the plain URL."""
    return f"{url}#page={page}" if is_pdf else url


# ---------- excerpt helpers (website only) ----------

def clean(s):
    """Undo PDF line-break hyphens ("evalu- ation") and collapse whitespace."""
    s = re.sub(r"(\w)- (\w)", r"\1\2", s)
    return re.sub(r"\s+", " ", s).strip()


def sentences(text):
    """Split a passage into candidate excerpt sentences of 8 to 70 words (the whole passage if none fit)."""
    return [clean(s) for s in re.split(r"(?<=[.!?])\s+", text) if 8 <= len(s.split()) <= 70] or [clean(text)]


def shorten(s):
    """Cut a sentence to EXCERPT_WORDS words and mark the cut with ' ...'."""
    w = s.split()
    return " ".join(w[:EXCERPT_WORDS]) + (" ..." if len(w) > EXCERPT_WORDS else "")
