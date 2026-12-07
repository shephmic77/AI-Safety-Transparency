# What Do Frontier AI Labs Report About AI Risk?

DS 320 term project, implementation submission (December 6, 2026)

Team: Shlok Channawar, Adam Kungl, Adam Ul Haque Sayed, Michael McCarey, Michael Shepherd, Nihal Ravindra, Victor Deni

## What this project does

When a company like OpenAI or Anthropic releases a major AI model, it usually publishes a long safety report (often
called a system card) describing the risks it tested for. These reports can run past 200 pages, and every company
organizes them differently. That makes it hard to answer simple questions like "which risks does each company
actually write about?" or "has this changed over time?"

We answer those questions by combining four kinds of data:

1. **The companies' safety reports**, which we split into short passages.
2. **The MIT AI Risk Repository**, a public list of AI risks sorted into 24 categories. We use its categories as a
   common set of labels, so every company's report is described the same way.
3. **Epoch AI's model database**, which tells us when each model was released, whether its weights are public,
   and how capable it is.
4. **Reports from independent evaluators** (such as METR) who tested some of the same models from outside the company.

With everything combined, we built two things:

- **Task A: Coverage and gaps.** For each model, which risk categories its report covers and which it leaves out,
  compared across companies, over time, and between open and closed models.
- **Task B: Risk search.** You type a risk (for example "biological weapons") and get the relevant passages from
  every report, each with its document and page number.

## How to run it

You need Python 3.11 or newer. No GPU or API key is required.

```bash
cd pipeline
pip install -r requirements.txt
cd src
python run_all.py
```

`run_all.py` downloads all the data and runs every step. It takes about 6 minutes on a normal laptop. Results are
written to `outputs/`.

To try the search tool after that:

```bash
python task_b_search.py --query "does the model hide its abilities during testing?"
```

All data is public. The list of documents and their links is in `data/sources.csv`. We do not store the report PDFs
or their full text in this repository; the pipeline downloads them from the original sources each time.

## The website

A working demo is at https://shlok1808.github.io/AI-Safety-Transparency/. It shows:

- The coverage grid, with one row per risk and one column per report. Click a square to read a short summary of
  what each company says about that risk, the passages behind it, and links to the pages.
- A plain-English search over every passage of all 34 reports. Results are grouped by company, with independent
  evaluators in their own block. The search runs the same language model as the pipeline (all-MiniLM-L6-v2)
  inside the browser, so no server is needed.
- Our main findings and the list of reports.
- A list of public incidents (misuse, security failures, unexpected model behaviour), each linked to its sources.
  The list is kept by hand in `docs/data/incidents.json`.
- A reading list grouped by kind of risk and by publisher, kept by hand in `docs/data/links.json`.

To rebuild the website's data after running the pipeline:

| Command | What it writes |
|---|---|
| `python build_site_data.py` | `docs/data/site.json`: the grid, excerpts, summaries and findings |
| `python build_search_index.py` | `docs/data/search.json` and the vector files: one short excerpt and one vector per passage |
| `python summarize_topics.py` | `outputs/topic_summaries.json`: short per-company summaries for each risk. Needs `ANTHROPIC_API_KEY` |

The summaries are written by a language model from the passages labeled with each risk. A second pass checks every
sentence against the passages it cites, and drops sentences that are not supported. The site only shows
one-sentence excerpts, each linked to the page in the original report.

## The data

| Source | What it gives us |
|---|---|
| 25 company safety reports: Anthropic (7), OpenAI (7), Google DeepMind (8), Meta (1), Moonshot (2) | The text we label and search |
| 9 independent evaluator reports: METR (4), UK AISI (2), US CAISI (1), a joint UK AISI and US CAISI test of Kimi K3 (1), an outside evaluation of Kimi K2.5 (1) | An outside view of the same models |
| MIT AI Risk Repository, version 4 | 24 risk categories and 1,507 example risks with known labels |
| Epoch AI model data and Capabilities Index | Release date, open or closed weights, and a capability score for each model |

In total: 34 documents, about 2,900 PDF pages plus 7 web pages, split into 6,934 passages. The newest reports are
for Claude Fable 5.2, GPT-6.2 and Gemini 4 Neon (November 2026). The website grid shows each company's 3 newest
models. Search and the findings use every report. The list was last updated on December 7, 2026.

## How it works

1. **Split the reports into passages.** Each PDF or web page is broken into paragraph-sized pieces, and we keep
   the page number for each one. Tables of contents and reference lists are removed.
2. **Match each report to its model in Epoch.** Names and dates don't always line up. For example, Epoch dates o3 to
   when it was announced (December 2024), but its safety report came out in April 2025. So we use fuzzy name
   matching, only compare models from the same company, and check that the dates are close. All 34 reports matched.
3. **Label each passage with a risk category.** We use three simple methods:
   - compare the passage to MIT's 1,507 example risks and take the category of the closest ones,
   - compare the passage to the written definition of each category,
   - look for keywords (for example "pathogen" or "jailbreak").

   A small model then combines the three into one final label. It learns how much to trust each method from MIT's
   own labeled examples. Passages that aren't about risk at all (like benchmark tables) are labeled "unmapped"
   instead of being forced into a category.
4. **Combine everything into one table.** Each row is one passage, with its company, model, page, risk category,
   release date, capability score, and whether it reports an actual measured result or just makes a claim.
   Repeated passages are removed.

## What we found so far

These are preliminary results.

- **Labeling works better combined.** We tested the labelers on MIT's example risks, where we know the right answer.
  The combined labeler scored 0.534 (macro-F1, where 1.0 is perfect and random guessing is about 0.04). The best
  single method scored 0.496.
- **Longer reports cover more risks.** Google's short Gemini 3 cards cover 1 to 6 categories. Its 217-page Gemini 4
  Argon safety report covers 15, the same as the long Anthropic and Meta reports. So a sparse column often
  reflects a short document.
- **Closed models' reports cover more risks.** Reports for closed-weight models cover 12.4 of the 24 risk
  categories on average. The open-weight Kimi reports cover 6.0.
- **Coverage hasn't clearly grown over time.** Newer or more capable models don't have broader reports. With only
  23 models, though, this is weak evidence.
- **"Missing" risks need double-checking.** We found 47 cases where a model's report seemed to skip a risk that most
  other reports cover. When we searched again with keywords and text similarity, only 23 held up. The rest were
  labeling mistakes. So a gap is only reported after this second search.
- **Independent evaluators look at different risks.** METR's reports on GPT-5 and o3 spend 71-76% of their risk
  discussion on autonomy and AI research risks. OpenAI's own reports spend 34-36% on those.
- **Combining sources adds something.** Plain keyword search over the reports agrees with our labels 81% of the
  time, but it can't tell you anything about release dates, capability, or open vs closed models. That needs the
  Epoch data.
- **The search tool works.** Six example searches each returned cited passages from 15-17 models
  (see `outputs/task_b_example_outputs.md`).

## What's in `outputs/`

| File | What it shows |
|---|---|
| `figures/task_a_coverage_heatmap.png` | Which risk categories each model's report covers |
| `figures/task_a_breadth_trends.png` | Number of categories covered vs report date and capability |
| `task_a_model_summary.csv` | Per-model counts: passages, categories covered, share of measured results |
| `task_a_gaps.csv` | Risks a report seems to skip, and whether the second search confirmed it |
| `task_a_lab_vs_evaluator.csv` | Company report vs independent evaluator, same model |
| `task_b_example_outputs.md` | Six example searches with page citations |
| `labeler_eval_mit.csv` | Accuracy of each labeling method |
| `integration_value.csv` | Keyword search alone vs our combined approach |

## What isn't finished yet

- **The LLM labeler hasn't run.** We wrote a fourth labeling method that uses a language model
  (`src/llm_labeler.py`), but haven't run it yet because it needs an API key.
- **No hand-checked passages yet.** Our accuracy numbers come from MIT's examples, not from the reports
  themselves. For the final report we'll check a sample of report passages by hand.
- **Some categories are often mislabeled.** Sections about model welfare are mostly missed, and some cybersecurity
  tests get the wrong cyber category.
- **Conflicting numbers aren't extracted yet.** Sometimes a company and an evaluator give different numbers for
  the same thing. We plan to pull these out and keep both.
- **"Not found" only means not in the public report.** It does not mean the company didn't test for that risk.

## Code layout

| File | What it does |
|---|---|
| `src/run_all.py` | Runs every step in order |
| `src/download_data.py` | Downloads all data |
| `src/load_mit.py` | Loads the MIT risk categories and examples |
| `src/extract_passages.py` | Splits reports into passages |
| `src/entity_resolution.py` | Matches each report to its model in Epoch |
| `src/label_passages.py` | Labels passages and tests the labelers |
| `src/keywords.py` | Keyword lists for each risk category |
| `src/integrate.py` | Builds the combined table |
| `src/task_a_coverage.py` | Task A |
| `src/task_b_search.py` | Task B |
| `src/evaluate_integration.py` | Compares keyword search alone with our approach |
| `src/llm_labeler.py` | Optional LLM labeler (not run yet) |
| `src/build_site_data.py` | Builds the website's data file from the results |
| `src/build_search_index.py` | Builds the website's search index and tests ranking methods |
| `src/summarize_topics.py` | Writes and checks the short per-company summaries shown on the website |
