"""Step 1: load the MIT AI Risk Repository into two clean tables.

Input:  data/raw/mit_airisk.xlsx
Output: data/processed/mit_taxonomy.csv  the 24 subdomains (code, domain, name, definition)
        data/processed/mit_risks.csv     labeled risk statements (one row per risk or sub-risk)

Method: the taxonomy sheet is scanned for rows whose code looks like "4.2". The risk database
sheet keeps rows at the "Risk Category" and "Risk Sub-Category" level that have a usable
subdomain. Each statement's text is its category, subcategory and description joined together.
These statements are the labeled examples that step 4 learns from.
"""
import pandas as pd
from common import MIT_XLSX, MIT_DB_SHEET, MIT_TAX_SHEET, PROC, norm_space, subdomain_code

DOMAIN_NAMES = {
    "1": "Discrimination & Toxicity", "2": "Privacy & Security", "3": "Misinformation",
    "4": "Malicious Actors & Misuse", "5": "Human-Computer Interaction",
    "6": "Socioeconomic & Environmental", "7": "AI System Safety, Failures & Limitations",
}


def load_taxonomy() -> pd.DataFrame:
    """The 24 subdomains, from the taxonomy sheet."""
    t = pd.read_excel(MIT_XLSX, sheet_name=MIT_TAX_SHEET, header=None)
    rows = []
    for _, r in t.iterrows():
        code = str(r[3]).strip()
        if len(code) == 3 and code[1] == "." and code[0].isdigit():
            rows.append({"subdomain": code, "domain": DOMAIN_NAMES[code[0]],
                         "name": norm_space(r[4]), "definition": norm_space(r[5])})
    tax = pd.DataFrame(rows).drop_duplicates("subdomain").sort_values("subdomain")
    assert len(tax) == 24, f"expected 24 subdomains, got {len(tax)}"
    return tax


def load_risks() -> pd.DataFrame:
    """Every risk statement that has a subdomain, with its text and source paper."""
    x = pd.read_excel(MIT_XLSX, sheet_name=MIT_DB_SHEET, header=2)
    x = x[x["Category level"].isin(["Risk Category", "Risk Sub-Category"])].copy()
    x["subdomain"] = x["Sub-domain"].map(subdomain_code)
    x = x.dropna(subset=["subdomain"])
    x = x[~x["subdomain"].str.endswith(".0")]   # "4.0" = domain only, no subdomain: not usable as a label
    parts = x[["Risk category", "Risk subcategory", "Description"]].fillna("")
    x["text"] = (parts["Risk category"].astype(str) + ". " + parts["Risk subcategory"].astype(str)
                 + ". " + parts["Description"].astype(str)).map(norm_space)
    x = x[x["text"].str.len() > 25]               # drop rows with almost no text
    out = x.rename(columns={"Ev_ID": "risk_id", "Paper_ID": "paper_id", "QuickRef": "source_ref"})
    return out[["risk_id", "paper_id", "source_ref", "subdomain", "text"]].reset_index(drop=True)


def main():
    tax, risks = load_taxonomy(), load_risks()
    tax.to_csv(PROC / "mit_taxonomy.csv", index=False)
    risks.to_csv(PROC / "mit_risks.csv", index=False)
    print(f"MIT taxonomy: {len(tax)} subdomains; labelled risk statements: {len(risks)} "
          f"from {risks.paper_id.nunique()} source frameworks")
    print(risks.subdomain.value_counts().sort_index().to_string())


if __name__ == "__main__":
    main()
