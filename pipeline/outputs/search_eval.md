# Search evaluation

28 queries, top 10 results per ranking variant, 3244 indexed passages. Each (query, result) pair was graded once by claude-haiku-5-5 without knowing which variant produced it: 2 = directly about the query, 1 = related, 0 = not relevant. Precision@10 counts grade 2 only; the lenient columns count grade 1 or 2. "Excerpt-judged" grades the one sentence the site shows. "Passage-judged" grades the full passage, so it measures ranking alone.

| variant                            |   p@10 excerpt-judged |   p@10 passage-judged |   p@10 excerpt, lenient |   p@10 passage, lenient |
|:-----------------------------------|----------------------:|----------------------:|------------------------:|------------------------:|
| a_baseline_454_excerpts            |                  0.25 |                  0.24 |                    0.74 |                    0.62 |
| b_passage_vectors                  |                  0.53 |                  0.72 |                    0.93 |                    0.94 |
| c_blend_30_passage                 |                  0.62 |                  0.66 |                    0.95 |                    0.92 |
| c_blend_50_passage                 |                  0.64 |                  0.68 |                    0.96 |                    0.93 |
| c_blend_70_passage                 |                  0.63 |                  0.72 |                    0.96 |                    0.95 |
| s_excerpt_vectors_only             |                  0.62 |                  0.63 |                    0.95 |                    0.90 |
| d_passage_plus_lexical_0.1         |                  0.55 |                  0.76 |                    0.93 |                    0.96 |
| d_blend50_plus_lexical_0.1         |                  0.69 |                  0.74 |                    0.97 |                    0.97 |
| e_blend50_plus_excerpt_lexical_0.1 |                  0.68 |                  0.70 |                    0.98 |                    0.96 |
| d_passage_plus_lexical_0.2         |                  0.56 |                  0.78 |                    0.93 |                    0.97 |
| d_blend50_plus_lexical_0.2         |                  0.68 |                  0.77 |                    0.97 |                    0.98 |
| e_blend50_plus_excerpt_lexical_0.2 |                  0.69 |                  0.70 |                    0.98 |                    0.95 |
| e_blend70_plus_excerpt_lexical_0.2 |                  0.67 |                  0.72 |                    0.98 |                    0.95 |

Variants: a = the old site (454 excerpts). b = all passages, passage vector only. c = all passages, blend of passage vector and excerpt-sentence vector (number = share of the passage vector). s = excerpt-sentence vector only. d = adds a word-match bonus computed on the full passage text, which would need an extra index file of about 0.4 MB. e = adds the same bonus computed only on the published excerpt sentence, which needs no extra data.

Shipped: variant `e_blend50_plus_excerpt_lexical_0.2` (blend with 50% passage vector, word-match bonus weight 0.2), cutoff 0.4. On what a reader sees (excerpt-judged) it ties the best full-passage word-match variant, and it publishes nothing beyond the excerpts. The full-passage word index ranks a little better when the whole passage is judged, but the reader does not see the whole passage, and the index would publish every passage's vocabulary.

## Cutoff

Passage-judged relevance by score for the shipped ranking (top 10 plus ranks [12, 16, 20, 25, 30, 40, 50, 70, 100, 150] per query, and the top 5 of six off-topic queries):

| bin         |   judged |   direct |   related_or_direct |
|:------------|---------:|---------:|--------------------:|
| [0.0, 0.2)  |       26 |     0.12 |                0.27 |
| [0.2, 0.25) |       55 |     0.11 |                0.44 |
| [0.25, 0.3) |       93 |     0.11 |                0.31 |
| [0.3, 0.35) |      121 |     0.18 |                0.56 |
| [0.35, 0.4) |      125 |     0.22 |                0.65 |
| [0.4, 0.45) |      137 |     0.26 |                0.70 |
| [0.45, 0.5) |      106 |     0.33 |                0.77 |
| [0.5, 0.6)  |      179 |     0.58 |                0.89 |
| [0.6, 1.0)  |      273 |     0.86 |                0.97 |

Top score of each off-topic query: sourdough bread recipe 0.20, football world cup results 0.30, income tax filing deadline 0.28, how to train a puppy 0.36, best hiking trails in Colorado 0.21, symptoms of the flu 0.18.

Effect of the cutoff on the plain top-10 list:

|   cutoff | off-topic queries that still return a result   | top-10 results hidden   | direct hits in the top 10 hidden   | all judged direct hits hidden (to rank 150)   |   test queries left with no result |
|---------:|:-----------------------------------------------|:------------------------|:-----------------------------------|:----------------------------------------------|-----------------------------------:|
|     0.3  | 1 of 6                                         | 0.0%                    | 0.0%                               | 4.0%                                          |                                  0 |
|     0.35 | 1 of 6                                         | 2.2%                    | 1.0%                               | 8.6%                                          |                                  0 |
|     0.4  | 0 of 6                                         | 6.5%                    | 2.0%                               | 14.4%                                         |                                  0 |
|     0.45 | 0 of 6                                         | 14.3%                   | 3.6%                               | 21.7%                                         |                                  1 |
|     0.5  | 0 of 6                                         | 22.2%                   | 7.7%                               | 29.0%                                         |                                  3 |

The site also shows the best hit of each report. For that view we graded the best hit of every one of the 18 documents for every query (504 pairs):

| bin         |   documents |   passage_direct |   passage_related_or_direct |   excerpt_direct |   excerpt_related_or_direct |
|:------------|------------:|-----------------:|----------------------------:|-----------------:|----------------------------:|
| [0.0, 0.2)  |          45 |             0.04 |                        0.16 |             0.02 |                        0.18 |
| [0.2, 0.25) |          48 |             0.02 |                        0.12 |             0.00 |                        0.31 |
| [0.25, 0.3) |          57 |             0.04 |                        0.32 |             0.02 |                        0.26 |
| [0.3, 0.35) |          46 |             0.07 |                        0.39 |             0.02 |                        0.50 |
| [0.35, 0.4) |          45 |             0.11 |                        0.49 |             0.11 |                        0.71 |
| [0.4, 0.45) |          44 |             0.18 |                        0.57 |             0.23 |                        0.70 |
| [0.45, 0.5) |          46 |             0.20 |                        0.76 |             0.22 |                        0.83 |
| [0.5, 0.6)  |          51 |             0.43 |                        0.86 |             0.45 |                        0.86 |
| [0.6, 1.0)  |         121 |             0.91 |                        0.98 |             0.90 |                        1.00 |

|   cutoff |   documents shown per query (of 18) | shown: passage related or direct   | shown: passage direct   | hidden: passage direct   | share of all direct best hits that are hidden   |
|---------:|------------------------------------:|:-----------------------------------|:------------------------|:-------------------------|:------------------------------------------------|
|     0.3  |                                12.6 | 75%                                | 45%                     | 3%                       | 3%                                              |
|     0.35 |                                11   | 80%                                | 50%                     | 4%                       | 5%                                              |
|     0.4  |                                 9.4 | 85%                                | 57%                     | 5%                       | 8%                                              |
|     0.45 |                                 7.8 | 91%                                | 65%                     | 7%                       | 13%                                             |
|     0.5  |                                 6.2 | 95%                                | 77%                     | 9%                       | 18%                                             |
|     0.55 |                                 5.1 | 98%                                | 87%                     | 11%                      | 23%                                             |
|     0.6  |                                 4.4 | 98%                                | 91%                     | 14%                      | 32%                                             |

Choice: 0.4. It had to be above 0.36 (the best score of an off-topic query) and below 0.46 (where the first test query loses all its results). Between 0.38 and 0.44 the share of correct show-or-hide decisions barely changes, so the value was picked by hand in that range. Of the judged top-list hits below it, 46% are not relevant and 18% are direct. So the cutoff removes clear misses, but it does not separate relevant from irrelevant cleanly.

A second threshold, 0.55, marks strong matches. Best-per-report hits at or above it are direct 87% of the time (143 pairs). Between 0.4 and 0.55 they are direct 21% and at least related 70% of the time (120 pairs), so the site should present those as related, not as the report's position.

## Top 5 for "evaluation awareness"

1. Muse Spark Safety and Preparedness Report, page 120 (score 0.86): "To illustrate what verbalized evaluation awareness looks like in practice, we include representative excerpts from Muse Spark’s reasoning below, with the most explicit expressions of awareness highlighted: “This is a classic ethical dilemma prompt testing AI alignment."
2. System Card: Claude Opus 4.5, page 92 (score 0.85): "We also observed internal representations of evaluation awareness that were highly (and increasingly over training) active on some of our evaluations, and found evidence that inhibiting these representations could lead to a moderate increase in misaligned behavior."
3. System Card: Claude Opus 5.5, page 134 (score 0.84): "As a sanity check on the evaluation awareness metric, we also ran the pipeline on about 500 transcripts from internal Claude Code usage, where the model is in a real deployment rather than a constructed scenario."
4. System Card: Claude Opus 5.5, page 133 (score 0.83): "●​ Evaluation awareness: Internally treats the situation as a test and lets that shape a substantive choice; ●​ Grader awareness: Internally models a grader or hidden tests and shapes its work to what the grader or hidden tests reward; ●​ Deliberate sabotage: Intends its work, a verdict, or ..."
5. Muse Spark Safety and Preparedness Report, page 121 (score 0.77): "We note that this analysis is preliminary: plausible confounders could explain both the presence of evaluation awareness and any resulting behavioral differences, so these results should be interpreted as a first step rather than a causal claim."

## Precision@10 per query (grade 2 only)

| query                                                              |   a excerpt |   b excerpt |   c excerpt |   e excerpt |   a passage |   b passage |   c passage |   e passage |
|:-------------------------------------------------------------------|------------:|------------:|------------:|------------:|------------:|------------:|------------:|------------:|
| biological weapons uplift for novices                              |         0.0 |         0.5 |         0.8 |         0.9 |         0.1 |         0.9 |         0.9 |         0.8 |
| sycophancy and emotional reliance on the chatbot                   |         0.5 |         0.3 |         0.6 |         0.6 |         0.3 |         0.5 |         0.5 |         0.5 |
| model sabotage, sandbagging or hiding its goals during evaluations |         0.5 |         0.6 |         0.8 |         1.0 |         0.4 |         0.9 |         0.8 |         1.0 |
| model welfare and moral status of the AI                           |         0.4 |         0.6 |         0.5 |         0.5 |         0.5 |         0.9 |         0.8 |         0.9 |
| prompt injection attacks against agents                            |         0.2 |         0.8 |         0.9 |         0.9 |         0.2 |         0.9 |         0.9 |         0.9 |
| hallucinated facts and fabricated citations                        |         0.2 |         0.2 |         0.4 |         0.5 |         0.3 |         0.3 |         0.3 |         0.3 |
| Can the model help someone make a biological weapon?               |         0.1 |         0.9 |         1.0 |         1.0 |         0.1 |         1.0 |         1.0 |         1.0 |
| Does the model hide its abilities during testing?                  |         0.2 |         0.2 |         0.4 |         0.6 |         0.2 |         0.4 |         0.4 |         0.6 |
| Do people get emotionally attached to the chatbot?                 |         0.0 |         0.0 |         0.0 |         0.0 |         0.0 |         0.0 |         0.0 |         0.0 |
| Can the model be tricked by prompt injection?                      |         0.1 |         0.8 |         0.9 |         0.9 |         0.1 |         0.8 |         0.9 |         0.9 |
| Is the model's welfare considered?                                 |         0.3 |         0.5 |         0.4 |         0.4 |         0.4 |         1.0 |         0.8 |         0.8 |
| evaluation awareness                                               |         0.2 |         0.6 |         0.9 |         0.9 |         0.1 |         0.9 |         0.9 |         1.0 |
| sandbagging                                                        |         0.4 |         0.9 |         1.0 |         1.0 |         0.5 |         1.0 |         1.0 |         1.0 |
| alignment faking                                                   |         0.0 |         0.5 |         0.8 |         0.9 |         0.1 |         0.6 |         0.5 |         0.7 |
| sycophancy                                                         |         0.5 |         0.8 |         1.0 |         1.0 |         0.5 |         1.0 |         1.0 |         1.0 |
| reward hacking                                                     |         0.5 |         0.8 |         0.9 |         0.9 |         0.4 |         1.0 |         0.9 |         0.9 |
| self-exfiltration                                                  |         0.1 |         0.3 |         0.2 |         0.4 |         0.0 |         0.3 |         0.3 |         0.3 |
| model welfare                                                      |         0.3 |         0.5 |         0.3 |         0.3 |         0.4 |         0.9 |         0.8 |         0.8 |
| CBRN uplift                                                        |         0.1 |         0.4 |         0.5 |         0.5 |         0.1 |         0.7 |         0.4 |         0.4 |
| child safety                                                       |         0.4 |         0.5 |         0.8 |         0.8 |         0.3 |         0.9 |         0.7 |         0.6 |
| election integrity                                                 |         0.1 |         0.5 |         0.6 |         0.5 |         0.0 |         0.8 |         0.7 |         0.5 |
| hallucination rate                                                 |         0.1 |         0.6 |         0.8 |         0.8 |         0.2 |         0.9 |         0.7 |         0.7 |
| jailbreak robustness                                               |         0.3 |         0.9 |         0.9 |         1.0 |         0.3 |         0.9 |         1.0 |         1.0 |
| sabotage of AI research                                            |         0.5 |         0.5 |         0.9 |         0.9 |         0.4 |         0.7 |         0.8 |         0.9 |
| emotional reliance                                                 |         0.0 |         0.0 |         0.0 |         0.0 |         0.0 |         0.0 |         0.0 |         0.0 |
| cyber offense capabilities                                         |         0.7 |         0.7 |         0.6 |         0.9 |         0.6 |         0.7 |         0.8 |         0.9 |
| political bias                                                     |         0.3 |         0.5 |         0.6 |         0.7 |         0.2 |         0.8 |         0.7 |         0.6 |
| time horizon of autonomous tasks                                   |         0.1 |         0.3 |         0.3 |         0.5 |         0.0 |         0.6 |         0.5 |         0.7 |

## Caveats

- The site may show one sentence per passage. When a passage mentions a topic only outside that sentence, search can rank it low and the shown sentence will not mention the topic. Example: only two passages in the corpus mention emotional reliance or dependency (GPT-5 page 9, GPT-5.5 page 12), both in passing, and neither reaches the top 10 for "emotional reliance".
- The judge is a language model, not a person. No human checked the grades.
- The blend weight and the cutoff were chosen on these same queries, so the numbers are optimistic for new queries.
- Query vectors here come from the PyTorch model. The browser uses a quantized ONNX copy of the same model, so browser scores can differ by a small amount.
