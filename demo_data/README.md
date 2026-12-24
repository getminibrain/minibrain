# Demo data

Bundled files for the presets. A new install starts empty; **Add demo data** (on Home, an empty Data page or Models)
adds the small ones as datasets in a Demo folder, and the HR policies as a source only. The input and label columns
are detected automatically.

| File | Rows | Labels | Format | What it shows |
|---|---|---|---|---|
| `demo_card_payments.jsonl` | 1,000 | 10 | JSON Lines | The quick demo: similar questions about card payments, where training clearly helps |
| `demo_banking77.csv` | 13,083 | 77 | CSV | Where training pays: many similar labels |
| `demo_clinc150.parquet` | 23,850 | 151 | Parquet | The hard one: 150 intents plus `oos` (out of scope) |

## Invented files

Made up for minibrain, with no real company, person or amount in them, and rebuilt without a download by
`uv run python demo_data/invent.py` and `uv run python demo_data/invent_shop.py` (seed 7); the HR policies are
Markdown files edited by hand.

| File | Rows | Preset | Format | What it shows |
|---|---|---|---|---|
| `demo_shop_questions.jsonl` | 233 | Text-to-SQL | JSON Lines | Questions about an invented garden shop → the SQLite query that answers each, on `demo_shop.sqlite` (customers, products, orders and order lines; the Demo shop database) |
| `demo_reply_drafts.jsonl` | 240 | Rewrite | JSON Lines | Rough support drafts → replies in a fictional bookshop's house style: greeting by name, every fact kept, the shop's sign-off |
| `demo_invoice_fields.jsonl` | 300 | Extract | JSON Lines | Invoice emails, letterheads, reminders and notes → vendor, invoice number, total, currency, due date (ISO, from several written forms) and purchase order, as a nested `fields` object |
| `demo_hr_policies/` | 5 files | Answer | Markdown | Short HR policies of an invented bicycle maker (annual leave, sickness, hybrid working, expenses, parental leave), written by hand. Add demo data adds them as the source `demo_hr_policies.jsonl`, one row a file with `file`, `title` and `text`, for an Answer model's index (Index › Add source › Demo documents) |

## Large files

Too big for git, so they are built, not shipped: `uv run python demo_data/build.py --large` downloads them from
Hugging Face at pinned revisions into `demo_data/large/` (git-ignored). Build them on a connected machine and copy
the folder to an air-gapped one. Once built, Add demo data offers them as Large sets; until then they are hidden.

| File | Rows | Labels | Size | What it shows |
|---|---|---|---|---|
| `demo_dbpedia14.parquet` | 630,000 | 14 | 118 MB | A realistic large run: Wikipedia abstracts in 14 topics |
| `demo_amazon_polarity.parquet` | 4,000,000 | 2 | 1.1 GB | A stress test: product reviews, positive or negative |

A dataset version holds at most 200,000 rows by default (Settings › Data). Raise the limit, or sample in the
dataset's query, for example `USING SAMPLE reservoir(100000 ROWS) REPEATABLE (7)`.

## Measured on an Apple M1 Pro (Qwen3-0.6B)

Card payments trained on the GPU (MPS) with the Balanced preset, on 24 December 2026 with minibrain 0.2.2; the
Banking77 runs are older and trained on the CPU.

| File | Version | Held-out accuracy | Invalid labels | p50 latency | Prompt tokens | Training time |
|---|---|---|---|---|---|---|
| `demo_card_payments.jsonl` | Prompt-only | 55.3% | – | – | – | – |
| `demo_card_payments.jsonl` | Trained, 878 rows | 94.0% | 0% | – | – | 5.5 min |
| `demo_banking77.csv` | Prompt-only | 42.8% | 6.4% | 608 ms | 696 | – |
| `demo_banking77.csv` | Trained, 400 rows | 14.4% | 77.8% | 163 ms | 43 | 2.9 min |
| `demo_banking77.csv` | Trained, 5,000 rows (spike) | 83.6% | 2.2% | 188 ms | 45 | 39 min |

400 rows across 77 labels is about five examples per label: too few, and the model invents labels. Use 3,000 or more
for Banking77 and CLINC150.

## Sources and licenses

- **Banking77**: Casanueva et al., "Efficient Intent Detection with Dual Sentence Encoders", PolyAI, 2020.
  [PolyAI/banking77](https://huggingface.co/datasets/PolyAI/banking77), CC BY 4.0.
- **CLINC150**: Larson et al., "An Evaluation Dataset for Intent Classification and Out-of-Scope Prediction", EMNLP
  2019. [clinc/clinc_oos](https://huggingface.co/datasets/clinc/clinc_oos) (`plus` configuration), CC BY 3.0.
- **DBpedia-14**: Zhang et al., "Character-level Convolutional Networks for Text Classification", NeurIPS 2015,
  from DBpedia. [fancyzhx/dbpedia_14](https://huggingface.co/datasets/fancyzhx/dbpedia_14), CC BY-SA 3.0.
- **Amazon polarity**: Zhang et al., NeurIPS 2015, from McAuley and Leskovec, 2013.
  [fancyzhx/amazon_polarity](https://huggingface.co/datasets/fancyzhx/amazon_polarity), Apache 2.0.

Changes from the originals: train, validation and test splits merged and shuffled (seed 7), label ids replaced by
their names, and `demo_card_payments.jsonl` filtered from Banking77 to 10 card payment intents, 100 rows each, with shorter
label names (`CARD_INTENTS` in `build.py`); the large files keep only the content and label columns. Rebuild with `uv run python demo_data/build.py`; dataset commits are pinned there.
