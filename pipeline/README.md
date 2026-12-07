# What Do Frontier AI Labs Report About AI Risk?

DS 320 term project, implementation submission (Dec 6, 2026)
Team: Shlok Channawar, Adam Kungl, Adam Ul Haque Sayed, Michael McCarey, Michael Shepherd, Nihal Ravindra, Victor Deni

We combine AI labs' safety reports with the MIT AI Risk Repository and Epoch AI's model data, so every passage in
every report is labelled with a standard risk category and linked to its model's release date, capability and
open/closed status. This supports two tasks:

- **Task A, coverage and gaps:** which risks each lab's reports cover or leave out, compared across labs and over time.
- **Task B, risk search:** pick a risk and see what every report says about it, with page numbers.

## How to run

```bash
pip install -r requirements.txt     # Python 3.11+, CPU is enough
cd src
python run_all.py                   # downloads all data and runs every step (about 6 minutes)
python task_b_search.py --query "does the model sandbag on evaluations?"
```

All data is public and downloaded by `src/download_data.py` (document URLs are in `data/sources.csv`).
Report PDFs and full report text are not stored in this repository; the pipeline downloads and rebuilds them.

## Data

| Source | Used for |
|---|---|
| 13 lab safety reports (Anthropic, OpenAI, Google DeepMind, Meta, Moonshot) | the text we label and search |
| 5 independent evaluator reports (METR, US CAISI, an outside Kimi K2.5 evaluation) | an outside view of the same models |
| MIT AI Risk Repository v4 (24 risk subdomains, 1,507 labelled risks) | the shared set of risk categories |
| Epoch AI model data and Capabilities Index | release date, open/closed weights, capability score |

## Method

1. **Extract:** split the 18 documents (about 1,260 pages) into 3,271 passages, keeping page numbers.
2. **Match models (entity resolution):** fuzzy name matching to Epoch, checked against developer and date. 18/18 matched.
3. **Label risks (schema alignment):** three labelers (embedding similarity to MIT risks, similarity to category
   definitions, keyword rules), combined by a model trained on MIT's own labelled data (classifier fusion).
   Passages that are not about risk are marked "unmapped".
4. **Integrate:** join everything into one table, one row per passage, and remove duplicates.

## Preliminary results

- **Labeling accuracy** (tested on MIT's labelled risks; 24 categories, chance about 4%): the combined labeler
  scores 0.534 macro-F1, better than any single labeler (best single: 0.496).
- **Task A:** closed-weight labs' reports cover 11.6 of 24 risk categories on average, open-weight Kimi reports 6.0.
  Coverage does not clearly grow over time or with capability (12 models, so weak evidence).
  Of 35 apparent gaps, 17 were confirmed by a second search; the rest were labeling misses.
- **Lab vs independent evaluator:** METR's reports on GPT-5 and o3 focus far more on autonomy and AI R&D
  risks (71-76% of passages) than OpenAI's own reports (34-36%).
- **Task B:** example searches return cited passages from 11-14 models (`outputs/task_b_example_outputs.md`).
- **Value of integration:** keyword search alone agrees with our results on 78% of cases but cannot answer the
  date, capability or open/closed questions, which need the Epoch link.

Figures and tables are in `outputs/`.

## Not finished yet / limitations

- The LLM labeler is written (`src/llm_labeler.py`) but not run yet; it needs an API key.
- No hand-checked report passages yet; accuracy above is measured on MIT's data.
- Some known mislabels: model-welfare sections are mostly missed, and some cyber evaluations land in the wrong category.
- Conflicting numbers between labs and evaluators are not extracted yet.
- "Not found" means not in the public report, not that the lab did not test it.
