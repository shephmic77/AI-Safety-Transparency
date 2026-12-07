"""Step 0: download every source into data/raw/.

Input:  data/sources.csv (one row per report: doc_id, url, format, ...)
Output: data/raw/mit_airisk.xlsx, data/raw/epoch_all_models.csv, data/raw/epoch_eci_scores.csv,
        and data/raw/docs/<doc_id>.pdf or .html for every report

Sources
- MIT AI Risk Repository v4 (Google Sheets export, CC BY 4.0)
- Epoch AI "All AI models" CSV and Epoch Capabilities Index scores (CC BY)
- Lab safety reports and independent evaluator reports listed in data/sources.csv

Method: each file is fetched with curl. A file that already exists and is not empty is skipped,
so a second run downloads nothing new.
"""
import csv
import subprocess
from common import DOCS, SOURCES_CSV, MIT_XLSX, EPOCH_CSV, ECI_CSV

MIT_URL = ("https://docs.google.com/spreadsheets/d/"
           "15LeHcpeuZC9txkvcaMoh3sUhkMvdMMry69xxXL46DT0/export?format=xlsx")
EPOCH_URL = "https://epoch.ai/data/all_ai_models.csv"
ECI_URL = "https://epoch.ai/data/eci_scores.csv"


def fetch(url, out):
    """Download url to out, unless out already has content."""
    if out.exists() and out.stat().st_size > 0:
        print(f"  have {out.name}")
        return
    print(f"  downloading {out.name}")
    subprocess.run(["curl", "-sL", "-m", "180", "-A", "Mozilla/5.0", "-o", str(out), url], check=True)


def main():
    print("Datasets")
    fetch(MIT_URL, MIT_XLSX)
    fetch(EPOCH_URL, EPOCH_CSV)
    fetch(ECI_URL, ECI_CSV)
    print("Reports")
    for r in csv.DictReader(open(SOURCES_CSV)):
        ext = "pdf" if r["format"] == "pdf" else "html"
        fetch(r["url"], DOCS / f"{r['doc_id']}.{ext}")


if __name__ == "__main__":
    main()
