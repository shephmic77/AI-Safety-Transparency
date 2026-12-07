"""Step 2: extract text from every report and split it into passages.

Input:  data/sources.csv and the reports in data/raw/docs/
Output: data/processed/passages.csv, one row per passage: passage_id, doc_id, page, text, n_words

PDFs are read page by page with PyMuPDF, so every passage keeps its page number for citations.
HTML reports are converted to text with BeautifulSoup. For HTML, "page" is the section number.
Consecutive text blocks on the same page are merged into passages of about 60 to 220 words,
so each passage is a paragraph-sized unit. Boilerplate (tables of contents, reference lists,
very short fragments, number-only table cells) is dropped.
"""
import csv
import re
import pandas as pd
import pymupdf
from bs4 import BeautifulSoup
from common import DOCS, PROC, SOURCES_CSV, FOOTER_NOISE, norm_space

MIN_WORDS, MAX_WORDS = 60, 220                          # target passage length, about one paragraph
TOC_RE = re.compile(r"(\.\s?){6,}|\.{6,}")             # dotted leaders in tables of contents
REF_RE = re.compile(r"^\s*(\[\d+\]|\d+\.)\s+[A-Z][a-z]+,? [A-Z]")  # bibliography entries


def is_junk(text: str) -> bool:
    """True for text that is not report prose: fragments, contents pages, tables, references."""
    words = text.split()
    if len(words) < 8:                                     # too short to be a sentence
        return True
    if TOC_RE.search(text):
        return True
    alpha = sum(w.isalpha() for w in words) / len(words)
    if alpha < 0.45:                                       # under 45% plain words: a table body
        return True
    if REF_RE.match(text) or "arXiv preprint" in text or "et al.," in text[:120]:
        return True
    return False


def pdf_blocks(path):
    """Yield (page number, text) for every text block of a PDF."""
    doc = pymupdf.open(path)
    for pno, page in enumerate(doc, start=1):
        for b in page.get_text("blocks"):
            t = norm_space(FOOTER_NOISE.sub(" ", norm_space(b[4])))   # drop page-footer canary text
            if t:
                yield pno, t


def html_blocks(path):
    """Yield (section number, text) for every heading, paragraph, list item and table cell of a web page."""
    soup = BeautifulSoup(open(path, encoding="utf-8", errors="ignore"), "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    main = soup.find("article") or soup.find("main") or soup.body
    section = 1
    for el in main.find_all(["h1", "h2", "h3", "p", "li", "td"]):
        if el.name in ("h1", "h2"):
            section += 1
        t = norm_space(el.get_text(" "))
        if t:
            yield section, t


def merge(blocks):
    """Merge consecutive blocks on the same page into passages of MIN..MAX words."""
    buf, buf_page = [], None
    for page, t in blocks:
        if buf and (page != buf_page or sum(len(x.split()) for x in buf) + len(t.split()) > MAX_WORDS):
            text = " ".join(buf)
            if len(text.split()) >= MIN_WORDS // 2:
                yield buf_page, text
            buf = []
        if not buf:
            buf_page = page
        buf.append(t)
        if sum(len(x.split()) for x in buf) >= MIN_WORDS and t.endswith((".", ":", ")")):
            yield buf_page, " ".join(buf)
            buf = []
    if buf:
        yield buf_page, " ".join(buf)


def main():
    rows = []
    for r in csv.DictReader(open(SOURCES_CSV)):
        ext = "pdf" if r["format"] == "pdf" else "html"
        path = DOCS / f"{r['doc_id']}.{ext}"
        blocks = pdf_blocks(path) if ext == "pdf" else html_blocks(path)
        # drop junk blocks before merging, but keep long ones (40+ words) in case the junk test misfires
        blocks = [(p, t) for p, t in blocks if not is_junk(t) or len(t.split()) >= 40]
        n0 = len(rows)
        for i, (page, text) in enumerate(merge(blocks)):
            if is_junk(text):
                continue
            rows.append({"passage_id": f"{r['doc_id']}#{i:04d}", "doc_id": r["doc_id"],
                         "page": page, "text": text, "n_words": len(text.split())})
        print(f"{r['doc_id']:<26} {len(rows) - n0:>5} passages")
    df = pd.DataFrame(rows)
    df.to_csv(PROC / "passages.csv", index=False)
    print(f"Total passages: {len(df)}  (median {int(df.n_words.median())} words)")


if __name__ == "__main__":
    main()
