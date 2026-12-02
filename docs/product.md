# Product

Users: product, engineer, ml, admin
Principles: easy, any size, own hardware or cloud, private, gated on scores

## Data
- **Upload sources** · shipped · product, ml
  Add CSV, TSV, JSON, JSON Lines or Parquet files as tables.
  UI: Data › Add › Upload file, Data › Uploads › drop a file, Models › Add model › Dataset › Upload new · API: POST /api/sources, POST /api/datasets · Docs: guides/data.md#add-a-source
- **Non-UTF-8 text files** · shipped · product, ml
  Read UTF-16 (with its mark) and Windows-1252 CSV, TSV and JSON.
  UI: Data › Sources · API: POST /api/sources, POST /api/sources/folders, POST /api/sources/s3, GET /api/sources/{source_id} · Docs: guides/data.md#add-a-source
- **Duplicate uploads** · shipped · product, ml
  Store each file once; a taken name offers Replace or Keep both.
  UI: Data › Add › Upload file, Data › Add › Demo data · API: POST /api/sources, POST /api/demo-data/{file} · Docs: guides/data.md#add-a-source
- **Demo data** · shipped · product
  Try the whole flow on bundled demo data in minutes.
  UI: Home › From data to an app, Models › Try with demo data, Models › Add model › Dataset › Demo data, Data › Add › Demo data · API: GET /api/demo-data, POST /api/demo-data/{file}, POST /api/models/demo · Docs: get-started/quickstart.md#2-add-the-demo-model
- **Large demo data** · shipped · ml
  Build 630,000- and 4,000,000-row demo sets for realistic runs.
  UI: Data › Add › Demo data · API: GET /api/demo-data, POST /api/demo-data/{file} · Docs: guides/data.md#add-a-source
- **Folder sources** · shipped · ml, admin
  Read a server folder of files in place as one table.
  UI: Data › Add › Folder on the server · API: GET /api/data/folders, POST /api/sources/folders · Policy: data_folders · Docs: guides/data.md#add-a-source
- **S3 sources** · shipped · ml
  Read Parquet, CSV or JSON objects in a bucket in place.
  UI: Data › Add › Object storage · API: POST /api/sources/s3 · Docs: guides/data.md#add-a-source
- **Database sources** · shipped · ml
  Read a PostgreSQL or MySQL table or query, read-only.
  UI: Data › Add › Database · API: POST /api/sources/database · Docs: guides/data.md#add-a-source
- **Lakehouse tables** · shipped · ml
  Read Iceberg tables on S3 and Delta Lake tables in folders.
  UI: Data › Add › Lakehouse table · API: POST /api/sources/iceberg, POST /api/sources/delta · Docs: guides/data.md#add-a-source
- **HTTPS JSON sources** · shipped · engineer, ml
  Read the rows of an HTTPS JSON API, with an encrypted header.
  UI: Data › Add › HTTPS JSON, Data › HTTPS JSON, Settings › This install › Network · API: POST /api/sources/https, PUT /api/sources/{source_id}/https · Policy: network, allowed_hosts · Docs: guides/data.md#https-json
- **Rows from a script** · shipped · engineer
  Replace a data file from a scheduled script with an API key.
  UI: API keys › Create key · API: POST /api/sources · Docs: guides/data.md#send-rows-from-a-script
- **Connections** · shipped · admin
  Name buckets and databases once, with write-only encrypted secrets.
  UI: Settings › Connections · API: GET /api/connections, POST /api/connections, PUT /api/connections/{connection_id}, DELETE /api/connections/{connection_id}, POST /api/connections/test, POST /api/connections/{connection_id}/test, GET /api/connections/{connection_id}/tables · Config: connections · Docs: guides/data.md#connections
- **Offline DuckDB extensions** · shipped · admin
  Install the S3, database and lakehouse readers online or from a folder.
  UI: Settings › Connections › DuckDB extensions · API: GET /api/extensions · CLI: minibrain extensions status, minibrain extensions install, minibrain extensions download · Config: MINIBRAIN_DUCKDB_EXTENSIONS, MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY · Docs: install/air-gapped.md#carry-the-duckdb-extensions
- **Source catalogue** · shipped · product, ml
  Find sources by name, column or tag; read stats and schema.
  UI: Data › Sources, Data › source › Schema, Data › source › … › Rename · API: GET /api/sources, GET /api/sources/{source_id}, PATCH /api/sources/{source_id}, DELETE /api/sources/{source_id}, GET /api/sources/{source_id}/rows, GET /api/sources/{source_id}/stats · Docs: guides/data.md#find-your-data
- **Record preview** · shipped · product, ml
  Read rows as foldable JSON records, a table or one example.
  UI: Data › source › Preview, Data › dataset › Preview, Data › dataset › version › Preview · API: GET /api/sources/{source_id}/rows, GET /api/datasets/{slug}/preview, GET /api/dataset-versions/{dataset_version_id}/rows · Docs: guides/data.md#preview
- **Datasets** · shipped · product, ml
  Turn sources into chat examples that models share.
  UI: Data › Add › New dataset, Data › Add › From sources, Data › source › Create dataset, Data › Datasets, Data › dataset › … › Edit dataset · API: GET /api/datasets, POST /api/datasets, GET /api/datasets/{slug}, PATCH /api/datasets/{slug}, DELETE /api/datasets/{slug}, PUT /api/datasets/{slug}/mapping, GET /api/datasets/{slug}/preview · Docs: guides/data.md#create-a-dataset
- **Dataset SQL** · shipped · ml
  Join, filter and clean several sources in locked-down DuckDB SQL.
  UI: Data › dataset › … › Edit dataset › Query › Write SQL · API: POST /api/query, POST /api/sources/{source_id}/query, POST /api/datasets/{slug}/query · Docs: guides/data.md#write-sql
- **Dataset editor** · shipped · product, ml
  Query, Steps and Details tabs beside a live preview; resizable divider.
  UI: Data › Add › New dataset, Data › dataset › … › Edit dataset, Data › dataset › Query › Edit · API: POST /api/datasets, PATCH /api/datasets/{slug}, PUT /api/datasets/{slug}/mapping · Docs: guides/data.md#create-a-dataset
- **Column picker** · shipped · product, ml
  Pick input, context and answer columns by type and sample values.
  UI: Data › Add › New dataset › Query › Pick columns, Data › dataset › … › Edit dataset › Query › Pick columns, Data › dataset › … › Edit dataset › Preview › Table · API: GET /api/sources/{source_id}/stats, POST /api/datasets, PUT /api/datasets/{slug}/mapping · Docs: guides/data.md#create-a-dataset
- **Passages as context** · shipped · ml, engineer
  Lay context columns out as numbered sources below the input.
  UI: Data › Add › New dataset › Query › Pick columns, Data › dataset › … › Edit dataset › Query › Pick columns · API: POST /api/datasets, PUT /api/datasets/{slug}/mapping, POST /api/data/mappings/proposal, POST /api/data/mappings/sql · Docs: guides/your-own-rag.md#how-the-passages-go-into-the-prompt
- **SQL editor** · shipped · product, ml
  Completions, DuckDB errors on their line, recipes, format, run a selection.
  UI: Data › Add › New dataset › Query › Write SQL, Data › dataset › … › Edit dataset › Query › Write SQL · API: GET /api/sources/{source_id}/stats · Docs: guides/data.md#write-sql
- **Proposed columns** · shipped · product, ml
  Get the input, answer or chat turns proposed per preset, each explained.
  UI: Data › Add › New dataset › Query › Pick columns › Proposed for, Data › dataset › … › Edit dataset › Query › Pick columns › Propose columns, Models › Add model › Dataset › Upload new · API: POST /api/data/mappings/proposal, POST /api/datasets · Docs: guides/data.md#proposed-columns
- **Live query preview** · shipped · product, ml
  See rows and quick checks as you type; large sources on Run.
  UI: Data › Add › New dataset, Data › dataset › … › Edit dataset · API: POST /api/query, POST /api/query/shape, DELETE /api/query/runs/{run}, POST /api/datasets/{slug}/query, POST /api/datasets/{slug}/query/shape · Docs: guides/data.md#preview
- **Quality in the editor** · shipped · product, ml
  See each finding's rows and examples, show them and fix them.
  UI: Data › Add › New dataset › Preview › Quality, Data › dataset › … › Edit dataset › Preview › Quality · API: POST /api/query/shape, POST /api/datasets/{slug}/query/shape, PUT /api/datasets/{slug}/checks/{check}/dismissal · Docs: guides/data.md#data-quality
- **Clean-up steps** · shipped · product, ml
  Drop conflicts, rare labels and long inputs, cap labels, mask personal data.
  UI: Data › Add › New dataset › Query › Pick columns › Clean up, Data › dataset › … › Edit dataset › Query › Pick columns › Clean up, Data › dataset › Query · API: POST /api/datasets, PUT /api/datasets/{slug}/mapping · Docs: guides/data.md#create-a-dataset
- **Dataset folders** · shipped · product, ml
  Organise datasets in nested folders by drag and drop.
  UI: Data › Add › New folder, Data › folder › New dataset, Data › folder › … › Rename, Data › dataset › … › Move to · API: GET /api/dataset-folders, POST /api/dataset-folders, PATCH /api/dataset-folders/{folder_id}, PUT /api/dataset-folders/{folder_id}/parent, DELETE /api/dataset-folders/{folder_id}, PUT /api/datasets/{slug}/folder · Docs: guides/data.md#create-a-dataset
- **Data links** · shipped · product, ml
  Datasets, folders, sources and groups have paths; open them in new tabs.
  UI: Data › Datasets, Data › Sources, Data › dataset, Data › source · Docs: guides/data.md#find-your-data
- **Unique names** · shipped · product, ml
  No two datasets share a name in a folder, nor two sources.
  UI: Data › Datasets, Data › Sources · API: POST /api/datasets, PATCH /api/datasets/{slug}, PATCH /api/sources/{source_id}, PUT /api/datasets/{slug}/folder · Docs: guides/data.md#find-your-data
- **Dataset versions** · shipped · product, ml
  Train on exactly the rows you checked, and see their stats.
  UI: Data › dataset, Data › dataset › Version · API: GET /api/datasets/{slug}/versions, POST /api/datasets/{slug}/versions, GET /api/dataset-versions/{dataset_version_id}/stats, POST /api/models/{name}/dataset-versions · Config: data.row_limit, data.keep_versions · Docs: guides/data.md#dataset-versions
- **Dataset version page** · shipped · product, ml
  Open a saved version read-only: rows, query, checks, users; train from it.
  UI: Data › dataset › Version › version, Data › dataset › version › Train from · API: GET /api/datasets/{slug}/versions, GET /api/dataset-versions/{dataset_version_id}/rows, GET /api/dataset-versions/{dataset_version_id}/stats · Docs: guides/data.md#dataset-versions
- **Sampled versions** · shipped · product, ml
  Sample over the row limit; save in full once the limit allows.
  UI: Data › dataset, Data › dataset › … › Edit dataset, Data › dataset › … › Save full version, Models › Add model › Dataset, Models › Add model › Dataset › Upload new · API: POST /api/datasets/{slug}/versions, POST /api/datasets, PUT /api/datasets/{slug}/mapping, POST /api/models · Config: data.row_limit · Docs: guides/data.md#dataset-versions
- **Version diff** · shipped · product, ml
  Compare two versions: label shifts, query and steps, changed rows.
  UI: Data › dataset › Version › Compare versions, Data › dataset › version › … › Compare with latest, Data › dataset › Compare · API: GET /api/dataset-versions/{dataset_version_id}/diff/{other_id}, GET /api/dataset-versions/{dataset_version_id}/diff/{other_id}/rows · Docs: guides/data.md#dataset-versions
- **Change detection** · shipped · product, ml
  Know when sources or the query changed since the last version.
  UI: Data › dataset, Models › model › Train › Data · Docs: guides/data.md#dataset-versions
- **Source schema changes** · shipped · product, ml
  Columns gone, new or retyped; one click swaps a renamed column.
  UI: Data › dataset, Data › dataset › … › Edit dataset, Data › dataset › Compare · API: POST /api/datasets/{slug}/schema, POST /api/datasets/{slug}/schema/swap, GET /api/datasets/{slug}, GET /api/dataset-versions/{dataset_version_id}/diff/{other_id} · Docs: guides/data.md#when-a-sources-schema-changes
- **Version checks** · shipped · product, ml
  Catch too few rows, duplicates, conflicts, imbalance, leakage and personal data.
  UI: Data › dataset › Data quality, Models › Add model › Dataset · API: PUT /api/datasets/{slug}/checks/{check}/dismissal, DELETE /api/datasets/{slug}/checks/{check}/dismissal · Config: data.checks_off, data.majority_share, data.min_label_rows · Docs: guides/data.md#data-quality
- **Data settings** · shipped · admin
  Set the row limit, version retention and check thresholds.
  UI: Settings › Data · API: GET /api/settings/data, PUT /api/settings/data · Config: data · Docs: guides/data.md#dataset-versions
- **Chat uploads** · shipped · product, ml
  Upload chat JSONL as conversations; question and answer tables map too.
  UI: Data › Add › Upload file · API: POST /api/sources, PUT /api/models/{name}/dataset · Docs: guides/data.md#conversations
- **Mapping templates** · shipped · product, ml
  Turn columns or chat JSONL into chat examples, compiled to SQL.
  UI: Data › dataset › … › Edit dataset › Query › Pick columns · API: PUT /api/datasets/{slug}/mapping · Docs: guides/data.md#from-columns-to-sql-and-back
- **Mapping editor** · shipped · product, ml
  Map columns, filters, held-out rows and chat turns; see the SQL.
  UI: Data › Add › New dataset › Query › Pick columns, Data › dataset › … › Edit dataset › Query › Pick columns › Edit SQL, Data › dataset › … › Edit dataset › Query › Write SQL › Pick columns · API: POST /api/data/mappings/sql, POST /api/data/mappings/parse, PUT /api/datasets/{slug}/mapping · Docs: guides/data.md#from-columns-to-sql-and-back
- **Built-in steps** · shipped · product, ml
  Strip HTML, chunk, scrub personal data and drop near duplicates on save.
  UI: Data › Add › New dataset › Steps, Data › dataset › … › Edit dataset › Steps, Data › dataset › Steps, Data › dataset › version › Steps · API: POST /api/datasets, PUT /api/datasets/{slug}/mapping, GET /api/datasets/{slug}, GET /api/datasets/{slug}/versions · Docs: guides/data.md#built-in-steps
- **Training transcripts** · shipped · product, ml
  Preview ten examples as the chats a model trains on.
  UI: Data › Add › New dataset › Preview › Transcripts, Data › dataset › … › Edit dataset › Preview › Transcripts, Data › dataset › Transcripts, Data › dataset › version › Transcripts · API: POST /api/query/transcripts, POST /api/datasets/{slug}/query/transcripts, GET /api/dataset-versions/{dataset_version_id}/transcripts · Docs: guides/data.md#preview
- **PII report** · shipped · product, admin
  Count personal data per kind, highlighted; keep, mask, fake or drop it.
  UI: Data › dataset › Data quality, Data › dataset › … › Edit dataset › Preview › Quality, Data › dataset › … › Edit dataset › Steps › Personal data · API: POST /api/query/shape, POST /api/datasets/{slug}/query/shape, GET /api/settings/data · Config: MINIBRAIN_PII_MODEL · Docs: guides/data.md#personal-data
- **Custom PII patterns** · shipped · product, ml
  Find internal IDs such as customer numbers with your own regular expressions.
  UI: Data › dataset › … › Edit dataset › Steps › Your patterns · API: PUT /api/datasets/{slug}/mapping, POST /api/query/shape · Docs: guides/data.md#personal-data
- **Near duplicates** · shipped · ml
  Flag inputs 90% alike with MinHash; drop them with a step.
  UI: Data › dataset › Data quality, Settings › Data › Version checks · API: PUT /api/datasets/{slug}/mapping, PUT /api/settings/data · Config: data.checks_off · Docs: guides/data.md#data-quality
- **Teacher labelling** · shipped · product, ml
  Label rows without answers with a reference model; uncertain rows reviewed first.
  UI: Feedback › Label rows · API: GET /api/models/{name}/labelling, POST /api/models/{name}/labelling/estimate, POST /api/models/{name}/labelling, GET /api/labelling-runs · Policy: reference_models · Config: MINIBRAIN_OFFLINE · Docs: guides/labelling.md
- **Generated Q&A** · planned · product, ml
  Turn documents into checked question and answer pairs.
  Roadmap: v2
- **Synthetic data** · planned · ml
  Generate checked examples aimed at failure modes, tool use included.
  Roadmap: v2
- **Distillation data** · shipped · ml
  Turn an upstream route's logged calls into a source for any preset.
  UI: Data › Add › Upstream route calls · API: GET /api/upstream-routes/{route_id}/calls, POST /api/sources/upstream-route · Docs: guides/distillation.md#add-the-calls-as-a-source
- **Zero-copy lakehouse versions** · planned · ml
  Pin Iceberg and Delta snapshot ids instead of copying rows.
  Roadmap: Dataset versions
- **API connectors** · planned · product, ml
  Load Zendesk, Jira, Confluence, Salesforce and HubSpot through dlt.
  Roadmap: v2
- **Python transforms** · planned · ml, admin
  Run admin-only Python steps in a sandbox without network.
  Roadmap: v2

## Models
- **Model catalogue** · shipped · product, ml
  Browse approved open models with size, fit and licence filters.
  UI: Discover · API: GET /api/catalog · Docs: guides/models.md#browse-the-catalogue
- **Catalogue model panel** · shipped · product, ml
  A model's facts, formats, licence and access in a shareable side panel.
  UI: Discover › model panel · API: GET /api/catalog · Docs: guides/models.md#browse-the-catalogue
- **Model comparison** · shipped · product, ml
  Compare candidate base models side by side, by link.
  UI: Discover › Compare · Docs: guides/models.md#browse-the-catalogue
- **Fit per pool** · shipped · ml, admin
  See which named pools run a model before downloading it.
  UI: Discover, Models › Add model · Docs: guides/models.md#browse-the-catalogue
- **Memory to train** · shipped · ml, admin
  See the QLoRA training memory and whether a pool's workers train it.
  UI: Discover, Discover › model panel, Discover › Compare, Models › Add model · API: GET /api/catalog · Docs: guides/models.md#browse-the-catalogue
- **Catalogue updates** · shipped · admin
  Refresh the catalogue from a configured URL, on demand or daily.
  UI: Settings › General › Model catalogue · API: POST /api/catalog/sync, GET /api/catalog/settings, PUT /api/catalog/settings · Config: catalogue, MINIBRAIN_CATALOG_URL · Docs: guides/models.md#browse-the-catalogue
- **Add from Hugging Face** · shipped · ml
  Add any Hugging Face model, with support badges.
  UI: Discover › Add from Hugging Face · API: POST /api/catalog/hub, DELETE /api/catalog/{catalog_id} · Config: MINIBRAIN_HF_ENDPOINT · Docs: guides/models.md#import-a-model
- **Download base models** · shipped · admin
  Download weights pinned to a revision, hash-checked and resumable.
  UI: Discover › model panel › Add model · API: POST /api/catalog/{catalog_id}/download · Docs: guides/models.md#download-a-catalogue-model
- **Import base models** · shipped · admin
  Import from Hugging Face, S3 or a server folder, previewed first.
  UI: Models › Add model › Your imports · API: POST /api/models/inspect, POST /api/models/import · Config: MINIBRAIN_MODELS_S3_URL · Docs: guides/models.md#import-a-model
- **Models list** · shipped · product, ml
  Custom and base models with data, score, traffic, cost and status.
  UI: Models · API: GET /api/models · Docs: guides/custom-models.md#the-models-list
- **List view options** · shipped · product, ml
  Filter, sort from menu or headers, pick columns; Cost off by default.
  UI: Models › View options, Models › column headers · Docs: guides/custom-models.md#view-options
- **Versions and variants in the list** · shipped · product, ml
  Show versions under models and installed formats under base models.
  UI: Models › View options › Show versions · API: GET /api/models · Docs: guides/custom-models.md#versions-and-formats
- **Act on versions and variants** · shipped · product, ml, admin
  Tick versions to compare or delete, variants to deploy or delete.
  UI: Models › Show versions · API: POST /api/models/{name}/versions/{number}/promote, POST /api/models/{name}/deploy, DELETE /api/models/{name}/versions/{number}, DELETE /api/models/{name} · Docs: guides/custom-models.md#versions-and-formats
- **Model quick look** · shipped · product, ml
  Score history, a week of traffic and the next step.
  UI: Models › Quick look · API: GET /api/models/{name}/overview, GET /api/requests · Docs: guides/custom-models.md#quick-look
- **Model page** · shipped · product, ml, admin
  Tabs per kind; the header shows deployment and any training or scoring.
  UI: Models › model · API: GET /api/models/{name}/overview, GET /api/models/{name}, PATCH /api/models/{name} · Docs: guides/custom-models.md#the-model-page
- **Model overview** · shipped · product, ml
  Usage and facts; problems and the last five versions.
  UI: Models › model › Overview · API: GET /api/models/{name}/overview, GET /api/models/{name}/traffic, GET /api/models/{name}/versions, GET /api/problems · Docs: guides/custom-models.md#overview
- **Model activity** · shipped · product, ml, admin
  Who changed or trained this model, by day, with bursts folded.
  UI: Models › model › Activity, Models › model › Overview › Activity · API: GET /api/models/{name}/activity · Docs: guides/custom-models.md#activity
- **Model monitoring** · shipped · engineer, admin
  Four traffic charts, recent requests, latency, errors, versions and callers.
  UI: Models › model › Monitoring · API: GET /api/models/{name}/traffic, GET /api/requests · Docs: guides/monitoring.md#the-models-monitoring-tab
- **Version page** · shipped · product, ml
  One fixed layout in every state: summary, training, evaluation.
  UI: Models › model › Versions › version · API: GET /api/models/{name}/versions, GET /api/models/{name}/versions/{number}/answers, GET /api/jobs/{job_id}/metrics, GET /api/jobs/{job_id}/events, POST /api/jobs/{job_id}/cancel · Docs: guides/custom-models.md#versions
- **Prompt layout** · shipped · engineer, ml
  See how a version read its passages, with a request to copy.
  UI: Models › model › Versions › version › Prompt layout · API: GET /api/models/{name}/versions/{number}/prompt-layout · Docs: guides/your-own-rag.md#what-the-version-page-shows
- **Version picker** · shipped · product, ml
  A menu beside the title jumps to any version, newest first.
  UI: Models › model › Versions › version · API: GET /api/models/{name}/versions · Docs: guides/custom-models.md#versions
- **Version note** · shipped · product, ml, admin
  One line on why a version exists, audited and on its card.
  UI: Models › model › Versions › version, Models › model › Versions, Models › model › Overview › Versions, Models › model › Overview › About · API: PUT /api/models/{name}/versions/{number}/note, GET /api/models/{name}/versions/{number}/card · Docs: guides/custom-models.md#versions
- **Started-from lineage** · shipped · product, ml, admin
  Each run records the version its settings came from.
  UI: Models › model › Train, Models › model › Versions › version · API: POST /api/models/{name}/versions, GET /api/models/{name}/versions/{number}/card, GET /api/models/{name}/versions/{number}/aibom.json · Docs: guides/training.md#what-a-version-keeps
- **GPU-hours per version** · shipped · product, ml, admin
  Each training run records wall time times the accelerators it used.
  UI: Models › model › Versions › version · API: GET /api/models/{name}/versions · Docs: guides/training.md#what-a-version-keeps
- **Model files** · shipped · ml, admin
  List weights or the live adapter's files with their SHA-256.
  UI: Models › model › View files · API: GET /api/models/{name}, GET /api/models/{name}/versions/{number}/files · Docs: guides/models.md#after-it-is-on-the-install
- **Unique model names** · shipped · product, ml
  Names are unique; a taken API name gets the next free suffix.
  UI: Models › Add model, Models › model › Edit · API: POST /api/models, GET /api/models/name, PATCH /api/models/{name}, POST /api/models/import · Docs: guides/custom-models.md#names-and-avatars
- **Try a base model** · shipped · product, ml
  Send a prompt to a base model before building on it.
  UI: Models › Try it, Models › Quick look › Playground, Models › model › Use › Playground · API: POST /api/models/{name}/test · Docs: guides/playground.md#try-a-base-model
- **Base model health** · shipped · admin
  Verify, repair, re-import or relocate damaged weights in one action.
  UI: Models › model › View files, Models › model › Overview · API: POST /api/models/{name}/verify, POST /api/models/{name}/repair, POST /api/models/{name}/reimport, POST /api/models/{name}/relocate, POST /api/models/{name}/retry, POST /api/models/{name}/recheck · Docs: guides/models.md#after-it-is-on-the-install
- **Delete base models** · shipped · admin
  Delete a base and its files, and its models once confirmed.
  UI: Models › Delete · API: DELETE /api/models/{name} · Docs: guides/models.md#after-it-is-on-the-install
- **Custom models** · shipped · product, ml
  Base, dataset and name; v0 is scored on held-out rows at once.
  UI: Models › Add model, Data › Add · API: GET /api/models, POST /api/models, GET /api/datasets, GET /api/models/name, GET /api/models/{name}, PATCH /api/models/{name}, DELETE /api/models/{name} · Docs: get-started/first-model.md#3-add-the-model
- **Suggested output** · shipped · product, ml
  Labels, JSON or free text picked from the dataset's answers.
  UI: Models › Add model › Output · API: GET /api/datasets/{slug}/output, POST /api/models · Docs: get-started/first-model.md#3-add-the-model
- **Duplicate models** · shipped · product, ml
  Copy a custom model's settings, data and live version, sharing its files.
  UI: Models › Duplicate, Models › model › Settings › Duplicate · API: POST /api/models/{name}/duplicate · Docs: guides/custom-models.md#duplicate-a-model
- **Model avatars** · shipped · product
  Give each custom model a generated name and an avatar.
  UI: Models › Add model, Models › model › Settings › General · API: POST /api/models, PUT /api/models/{name}/avatar · Docs: guides/custom-models.md#names-and-avatars
- **Serve-only bases** · shipped · product, ml
  Build on GGUF, AWQ or FP8 bases; Train explains why not.
  UI: Models › Add model, Models › model, Models · API: GET /api/models, GET /api/models/{name}/overview · Docs: guides/models.md#formats
- **Switch base** · shipped · product, ml
  Move a model to another base without touching live traffic.
  UI: Models › model › Settings › Switch base, Models › Switch base · API: GET /api/models/{name}/base-options, POST /api/models/{name}/base · Docs: guides/training.md#train-on-a-new-base
- **Model teardown** · shipped · product, admin
  Delete or undeploy any model safely across restarts, with retry.
  UI: Models, Models › model · Docs: guides/custom-models.md#delete-a-model
- **Cancel jobs on delete** · shipped · product, ml, admin
  Delete dialogs list running jobs and cancel them before deleting.
  UI: Models › Delete, Models › model › Settings › Delete · API: DELETE /api/models/{name}, DELETE /api/models/{name}/versions/{number} · Docs: guides/custom-models.md#delete-a-model
- **Delete what is live** · shipped · product, ml, admin
  Delete dialogs name what stops answering, then undeploy and delete.
  UI: Models › Delete, Models › model › Versions, Models › model › Versions › version · API: DELETE /api/models/{name}, DELETE /api/models/{name}/versions/{number} · Docs: guides/custom-models.md#delete-a-model
- **History outlives models** · shipped · product, admin
  Jobs and request logs of deleted models stay, marked deleted.
  UI: Training, Jobs, Monitoring › Requests, Monitoring › Overview, Jobs › job · Docs: guides/custom-models.md#delete-a-model
- **Reserved API names** · shipped · product, engineer, admin
  A deleted model's API name stays reserved; calls say it was deleted.
  UI: Models › Add model, Models › Duplicate, Models › model, Playground · API: GET /api/reserved-names/{name}, GET /api/models/name, POST /v1/chat/completions · Docs: guides/custom-models.md#names-and-avatars
- **Release reserved names** · planned · admin
  Free a deleted model's API name from Settings, with a warning.
  Roadmap: v2
- **Model settings** · shipped · product, ml
  Rename, re-avatar, undeploy, switch base, duplicate or delete in one tab.
  UI: Models › model › Settings · API: PATCH /api/models/{name}, PUT /api/models/{name}/avatar · Docs: guides/custom-models.md#settings
- **Classify preset** · shipped · product, ml
  Sort text into one label from a set that grows.
  UI: Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets · Docs: get-started/first-model.md#3-add-the-model
- **Label proposal** · shipped · product, ml
  Offer to restrict a chat assistant to labels found in its data.
  UI: Models › model · API: PUT /api/models/{name}/label-proposal/dismissal, PUT /api/models/{name}/contract · Docs: guides/custom-models.md#labels-for-a-chat-assistant
- **Extract preset** · shipped · product, ml
  Pull JSON fields out of text against a schema, scored per field.
  UI: Models › Add model › Output, Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets, POST /api/models, PUT /api/models/{name}/contract · Docs: guides/extract.md
- **Rewrite preset** · partial · product
  Rewrite drafts in house style, from pairs or documents.
  UI: Models › Add model › Output, Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets, POST /api/models, PUT /api/models/{name}/contract · Docs: guides/rewrite.md · Roadmap: Task types
- **General preset** · partial · product, ml
  A chat assistant in the organisation's language, formats and policies.
  UI: Models › Add model, Models › model › Evaluation › How it's scored, Evaluations › version, Playground · API: GET /api/presets, POST /api/models · Docs: get-started/first-model.md#3-add-the-model · Roadmap: Task types
- **Text-to-SQL preset** · shipped · product, ml
  Answer questions with SQL on your own schema, scored by running it.
  UI: Models › Add model › Output, Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets, GET /api/sql-databases, POST /api/models, PUT /api/models/{name}/contract, PUT /api/models/{name}/database · Docs: guides/text-to-sql.md
- **Answer preset** · partial · product, ml
  Answer questions from your documents, grounded and cited, scored on citations.
  UI: Models › Add model › Output, Models › model › Index, Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets, POST /api/models, PUT /api/models/{name}/contract · Docs: guides/answer.md · Roadmap: Task types
- **Custom preset** · shipped · ml
  Bring chat JSONL with your own contract and graders.
  UI: Models › model › Evaluation › How it's scored · API: PUT /api/models/{name}/graders · Docs: guides/evaluation.md#how-its-scored
- **Instructions** · shipped · product, ml
  Edit the system prompt with each new version, which keeps its copy.
  UI: Models › model › Train › Instructions · API: POST /api/models/{name}/versions, PUT /api/models/{name}/instructions, POST /api/models/{name}/instructions/tokens · Docs: guides/training.md#start-a-run
- **Task engine** · shipped · ml
  One engine for chat examples, contracts, graders and deploy rules.
  UI: Models › model › Evaluation › How it's scored · Docs: guides/evaluation.md#how-its-scored
- **Contracts** · shipped · engineer, ml
  Free text or a JSON schema; breaking changes confirmed once live.
  UI: Models › model › Evaluation › How it's scored · API: POST /api/models/{name}/contract/check, PUT /api/models/{name}/contract · Docs: api/structured-output.md#models-with-a-contract
- **Chat template parity** · planned · ml
  Prove training and serving render the same prompt per base.
  Roadmap: Base model registry
- **OCI model sources** · planned · admin
  Pull models from Harbor, Quay or KitOps ModelKits.
  Roadmap: v2
- **Guided setup** · planned · product
  Describe the task; an assistant proposes each step for approval.
  Roadmap: v2
- **Vision-language models** · planned · product, ml
  Train and serve models that read images as well as text.
  Roadmap: v2
- **GGUF and adapter imports** · planned · ml
  Import GGUF models and standalone LoRA adapters.
  Roadmap: v2

## Training
- **Training data per model** · shipped · product, ml
  One dataset per model, picked at creation; each run picks its version.
  UI: Models › Add model, Models › model › Train › Data · API: PUT /api/models/{name}/dataset, PUT /api/models/{name}/mapping, POST /api/models/{name}/query, GET /api/models/{name}/preview · Docs: guides/training.md#start-a-run
- **Dataset lock during runs** · shipped · product, ml
  A dataset in use by a run cannot change or be deleted.
  UI: Models › model › Train › Data, Data › dataset › Used by, Data › dataset › … › Delete · API: PUT /api/models/{name}/dataset, DELETE /api/datasets/{slug} · Docs: guides/training.md#what-a-run-does
- **LoRA training** · shipped · product, ml
  Train a LoRA version, then watch it train on its version page.
  UI: Models › model › Train, Versions › Train again · API: POST /api/models/{name}/versions · Docs: guides/training.md#start-a-run
- **Compare loss curves** · shipped · product, ml
  Draw any trained version's loss behind a run; live by default.
  UI: Models › model › Versions › version › Loss, Training › job › Loss · API: GET /api/jobs/{job_id}/metrics · Docs: guides/training.md#follow-the-run
- **Loss chart** · shipped · product, ml
  Loss over a learning-rate lane, marking warmup, epochs, best and overfitting.
  UI: Models › model › Versions › version › Loss, Training › job › Loss · API: GET /api/jobs/{job_id}/metrics · Docs: guides/training.md#follow-the-run
- **Training verdict** · shipped · product, ml
  One line says if held-out loss falls, flattens or overfits.
  UI: Models › model › Versions › version › Loss, Training › job › Loss · API: GET /api/jobs/{job_id}/metrics · Docs: guides/training.md#follow-the-run
- **Loss smoothing** · shipped · ml
  Raw or smoothed training loss, remembered per browser.
  UI: Models › model › Versions › version › Loss, Training › job › Loss · API: GET /api/jobs/{job_id}/metrics · Docs: guides/training.md#follow-the-run
- **Training list** · shipped · product, ml
  Every run with score change, GPU-hours and ETA; filter by method.
  UI: Training · API: GET /api/jobs, GET /api/jobs/facets · Docs: guides/training.md#follow-the-run
- **Bulk job actions** · shipped · product, ml
  Tick jobs to cancel, retry or delete them together, each one audited.
  UI: Training › select runs, Jobs › select jobs · API: POST /api/jobs/cancel, POST /api/jobs/retry, POST /api/jobs/delete · Docs: guides/training.md#follow-the-run
- **Pause and resume training** · shipped · product, ml
  Pause frees the GPU; Resume continues from the checkpoint there.
  UI: Models › model › Versions › version › Training, Training › job · API: POST /api/jobs/{job_id}/pause, POST /api/jobs/{job_id}/resume · Docs: guides/training.md#pause-cancel-and-retry
- **Resume from checkpoints** · shipped · ml, admin
  A retried run continues from its last checkpoint on that machine.
  UI: Training › job, Models › model › Versions › version › Training · API: GET /api/jobs/{job_id} · Docs: guides/training.md#pause-cancel-and-retry
- **Versions** · shipped · product, ml
  Every version and its run; retry failures, deploy better ones in place.
  UI: Models › model › Versions, Models › model › Versions › version, Evaluations · API: GET /api/models/{name}/versions, DELETE /api/models/{name}/versions/{number}, POST /api/models/{name}/versions/{number}/retry · Docs: guides/custom-models.md#versions
- **Training memory planner** · shipped · ml, admin
  Fit LoRA, QLoRA or full weights, checkpointing and batch to the memory.
  UI: Models › model › Train › Pool · API: GET /api/models/{name}/training-plan · Docs: guides/training-recipes.md#memory-planning
- **Live models in training memory** · shipped · ml, admin
  See GPU memory live models hold, and whether a run waits.
  UI: Models › model › Train · API: GET /api/models/{name}/training-plan · Docs: guides/training.md#why-a-queued-job-waits
- **Training pool** · shipped · ml, admin
  Train on a pool used for training; only its workers claim it.
  UI: Models › model › Train › Pool, Models › model › Train › Training › Machine · API: GET /api/models/{name}/training-plan, POST /api/models/{name}/versions · Docs: guides/training.md#start-a-run
- **QLoRA training** · partial · ml, admin
  Train a 4-bit base with bitsandbytes on CUDA, ROCm or Intel GPUs.
  UI: Models › model › Train · Docs: guides/training-recipes.md#memory-planning · Roadmap: Training memory
- **Training settings** · partial · ml
  Fast, Balanced, Best or Custom; tune warmup, schedule, dropout, weight decay.
  UI: Models › model › Train › Training · API: POST /api/models/{name}/versions · Docs: guides/training-recipes.md#presets · Roadmap: For ML engineers
- **Training devices** · shipped · ml, admin
  Train on CUDA, ROCm, Intel XPU, Apple GPU or CPU, picked automatically.
  Config: MINIBRAIN_TRAIN_DEVICE · Docs: guides/training-recipes.md#devices
- **Training methods** · shipped · product, ml
  Pick SFT, full fine-tuning, DPO or GRPO; versions record their method.
  UI: Models › model › Train › Method, Models › model › Versions › version, Evaluations, Training · API: POST /api/models/{name}/versions, GET /api/models/{name}/training-plan, GET /api/jobs · Docs: guides/training.md#pick-a-method
- **Full fine-tuning** · partial · ml, admin
  Train every weight; new weights stored with a SHA-256 per version.
  UI: Models › model › Train › Method › Full fine-tuning · API: POST /api/models/{name}/versions, GET /api/models/{name}/training-plan · Docs: guides/training.md#pick-a-method · Roadmap: Large datasets
- **Preference tuning (DPO)** · partial · ml
  Learn from corrected answers in feedback, preferred over the model's own.
  UI: Models › model › Train › Method › Preference tuning (DPO) · API: GET /api/models/{name}/feedback/pairs, POST /api/models/{name}/versions · Docs: guides/training.md#pick-a-method · Roadmap: Feedback loop
- **Reinforcement fine-tuning (GRPO)** · partial · ml
  Reward sampled answers with the model's graders, the judge included.
  UI: Models › model › Train › Method › Reinforcement fine-tuning (GRPO) · API: GET /api/models/{name}/training-plan, POST /api/models/{name}/versions · Docs: guides/training.md#pick-a-method · Roadmap: Task types
- **Serve full fine-tuned versions** · partial · ml, admin
  Each full version serves from its own engine, SGLang and vLLM included.
  UI: Playground, Models › model › Deploy · API: POST /v1/chat/completions · Docs: guides/training.md#what-a-version-keeps · Roadmap: Serving
- **Rebase** · shipped · product, ml
  Rebuild models on a new base, compare with live, promote winners.
  UI: Models › Rebase, Models › model › Rebase models, Models › model › Overview › Rebases, Models › Rebases › rebase · API: GET /api/rebases, GET /api/rebases/plan, POST /api/rebases, GET /api/rebases/{rebase_id}, POST /api/rebases/{rebase_id}/cancel, POST /api/models/{name}/versions/{number}/promote · Docs: guides/models.md#rebase-onto-a-newer-base
- **Rebase from the CLI** · planned · ml, engineer
  Start a rebase from a script or CI with one command.
  CLI: minibrain rebase · Roadmap: Rebase
- **Models as code** · shipped · ml, engineer
  Keep each model in a minibrain.yaml and rerun it from CI.
  UI: Models › model › Settings › Config as code · API: GET /api/models/{name}/file, PUT /api/models/{name}/file, GET /api/models/{name}/minibrain.yaml, POST /api/models/{name}/run · CLI: minibrain run · Docs: guides/config-as-code.md
- **Exports** · shipped · ml
  Download a version's adapter, merged model or full weights, as safetensors.
  UI: Models › model › version › Export · API: POST /api/models/{name}/versions/{number}/exports, GET /api/models/{name}/versions/{number}/exports, GET /api/artifacts/{artifact_id} · Docs: guides/training.md#what-a-version-keeps
- **GGUF export** · planned · ml
  Download a version merged and quantised as GGUF for llama.cpp.
  UI: Models › model › version › Export · Roadmap: v2
- **Multi-GPU models** · planned · ml, admin
  Train and serve bases larger than one GPU on one machine.
  Roadmap: Review follow-ups (added 2026-11-24)
- **Multi-node training** · planned · ml, admin
  Train across nodes with Ray.
  Roadmap: v2
- **Hyperparameter search** · planned · ml
  Try several settings; keep the best on held-out rows.
  Roadmap: v2
- **On-policy distillation** · planned · ml
  A teacher scores the student's own answers as it trains.
  Roadmap: v2
- **Quantised export** · planned · ml
  Download a version as AWQ, GPTQ or FP8 for vLLM and SGLang.
  UI: Models › model › version › Export · Roadmap: v2
- **MLflow tracking** · planned · ml
  Log runs to an MLflow server you run.
  Roadmap: v2

## Evaluation
- **Prompt-only versions** · shipped · product, ml
  Get a scored version 0 the moment a model exists.
  UI: Models › model › Train › Instructions only, Playground · API: POST /api/models/{name}/versions, POST /api/models/{name}/versions/{number}/test · Docs: guides/training.md#when-to-train
- **Scores** · shipped · product, ml
  Score every version on the test set and held-out split.
  UI: Evaluations · API: GET /api/models/{name}/golden · Docs: guides/evaluation.md#how-a-version-is-scored
- **Evaluations by model** · shipped · product, ml
  One row per model: live version and latest candidate, ready ones first.
  UI: Evaluations · API: GET /api/models · Docs: guides/evaluation.md#the-evaluations-page
- **Mistakes and side by side** · shipped · product, ml
  Read held-out mistakes and compare answers with the base.
  UI: Evaluations › version · Docs: guides/evaluation.md#the-evaluations-page
- **Expected answer checks** · shipped · product, ml
  Find broken schemas, empty fields, copied rewrites or failing queries.
  UI: Models › model › Evaluation › What it's tested on · API: GET /api/models/{name}/answer-checks · Docs: guides/evaluation.md#the-evaluation-tab
- **Query results** · shipped · product, ml
  Read each question, expected and model query, row counts and errors.
  UI: Evaluations › version › Queries · API: GET /api/models/{name}/versions/{number}/answers · Docs: guides/text-to-sql.md#read-the-results
- **Answer results** · shipped · product, ml
  Read each question with its chunks, answer, citations and scores.
  UI: Evaluations › version › Answers and their sources · API: GET /api/models/{name}/versions/{number}/answers · Docs: guides/answer.md#read-the-results
- **Citations on your passages** · shipped · ml, product
  Score citations against each row's own passages, like index chunks.
  UI: Evaluations › version › Answers and their sources, Models › model › Evaluation › How it's scored · API: GET /api/models/{name}/versions/{number}/answers, PUT /api/models/{name}/graders · Docs: guides/your-own-rag.md#how-citations-are-scored
- **Rewrite results** · shipped · product, ml
  Read each original, expected and model rewrite side by side.
  UI: Evaluations › version › Rewrites · API: GET /api/models/{name}/versions/{number}/answers · Docs: guides/rewrite.md#read-the-results
- **Field results** · shipped · product, ml
  Read accuracy per field and each wrong field beside the expected.
  UI: Evaluations › version › Fields, Models › model › Evaluation › Where it fails · API: GET /api/models/{name}/versions/{number}/answers · Docs: guides/extract.md#read-the-results
- **Answer review** · shipped · product, ml
  Read free-text answers beside the expected and live ones, worse first.
  UI: Evaluations › version › Answers · API: GET /api/models/{name}/versions/{number}/answers · Docs: guides/evaluation.md#the-evaluations-page
- **Cost and latency** · partial · product, admin
  See p50, p95 and cost per 1M tokens per version.
  UI: Evaluations · Docs: guides/evaluation.md#the-evaluations-page · Roadmap: Eval and promote
- **Compute prices** · shipped · admin
  Price each pool's GPU hour to get cost per 1M tokens.
  UI: Settings › General › Compute prices · API: GET /api/compute/prices, PUT /api/compute/prices · Config: compute · Docs: guides/evaluation.md#the-evaluations-page
- **Model card** · shipped · product, admin
  A model card and validation report per version, even before data.
  UI: Models › model › Versions › Model card · API: GET /api/models/{name}/versions/{number}/card, PUT /api/models/{name}/versions/{number}/card, GET /api/models/{name}/versions/{number}/card.json, GET /api/models/{name}/versions/{number}/card.md · Docs: guides/training.md#what-a-version-keeps
- **Golden set authoring** · planned · product
  Write 20 to 50 verified examples before any training.
  Roadmap: Eval and promote
- **Target score** · planned · product
  Say when the prompt-only version is good enough to skip training.
  Roadmap: Eval and promote
- **Reference models** · shipped · product, ml
  Score GPT, Claude or Gemini on the same rows, opt-in.
  UI: Models › model › Evaluation › Reference models, Models › model › Evaluation › Scores · API: GET /api/models/{name}/reference-runs, POST /api/models/{name}/reference-runs, DELETE /api/models/{name}/reference-runs/{run_id} · Policy: reference_models · Docs: guides/reference-models.md#score-one
- **General ability** · shipped · ml
  Catch general skills lost in training with a fixed offline set.
  UI: Models › model › version › General ability, Models › model › Versions › Compare, Models › model › Evaluation › How it's scored · API: POST /api/models/{name}/versions/{number}/general, GET /api/models/{name}/versions · Docs: guides/evaluation.md#general-ability
- **Agent evaluation** · planned · ml, engineer
  Score and train multi-turn tool-use conversations from your harness.
  Roadmap: v2
- **Re-score on grader change** · shipped · ml
  Re-score every version when the graders or judge change.
  UI: Models › model › Evaluation › How it's scored · API: POST /api/models/{name}/rescore · Docs: guides/evaluation.md#how-its-scored
- **Graders** · partial · ml
  Score with exact match, labels, JSON, similarity, a judge, SQL, Python.
  UI: Models › model › Evaluation › How it's scored, Evaluations › version · Docs: guides/evaluation.md#how-a-version-is-scored · Roadmap: Task types
- **Judge model** · shipped · ml, admin
  Pick the judge per install or model, or download a recommended one.
  UI: Settings › General › Judge model, Models › model › Evaluation › How it's scored · API: GET /api/settings/judge, PUT /api/settings/judge, PUT /api/models/{name}/judge · Docs: guides/evaluation.md#how-its-scored
- **Deploy rule** · shipped · ml, engineer
  Gate a version on thresholds over its grader scores, in CI.
  UI: Models › model › Evaluation › How it's scored, Evaluations › Deploy · API: PUT /api/models/{name}/promotion, POST /api/models/{name}/versions/{number}/promote · CLI: minibrain run · Docs: guides/evaluation.md#the-deploy-rule
- **Evaluation tab** · shipped · product, ml
  Scores against the rule, failing rows, recall by label, tests, scoring.
  UI: Models › model › Evaluation · API: GET /api/models/{name}/versions, GET /api/models/{name}/versions/{number}/answers · Docs: guides/evaluation.md#the-evaluation-tab
- **Score diff** · shipped · product, ml
  Compare two versions' scores, settings and held-out answers.
  UI: Models › model › Versions › Compare · API: GET /api/models/{name}/versions/{number}/answers · Docs: guides/evaluation.md#compare-two-versions

## Serving
- **Deploy and roll back** · shipped · product, engineer
  Deploy a passing version, or an earlier one again.
  UI: Models › model › Deploy, Models › model › version › Deploy, Evaluations › Deploy, Models › model › Settings › Undeploy · API: POST /api/models/{name}/deploy, POST /api/models/{name}/versions/{number}/promote · Docs: guides/deployments.md#deploy-a-version
- **Deploy to a pool** · shipped · engineer, admin
  Pick a pool used for serving; workers there run it.
  UI: Models › model › Deploy › Pool, Models › model › version › Deploy › Pool, Models › version › Deploy › Pool, Models › … › Deploy › Pool, Models › select › Deploy › Pool · API: POST /api/models/{name}/deploy, POST /api/models/{name}/versions/{number}/promote, GET /api/models/{name}/placement · CLI: minibrain worker · Docs: guides/deployments.md#pools
- **Replicas per deployment** · shipped · engineer, admin
  Keep several replicas, one per machine in the pool.
  UI: Models › model › Deploy › Replicas, Models › version › Deploy › Replicas, Models › model › Settings › Deployment › Replicas · API: POST /api/models/{name}/deploy, POST /api/models/{name}/versions/{number}/promote, GET /api/models/{name}/placement · Docs: guides/deployments.md#replicas
- **Rolling pool moves** · shipped · engineer, admin
  Move a live model to another pool without dropping requests.
  UI: Models › model › Deploy › Pool, Models › model › Overview · API: POST /api/models/{name}/deploy, GET /api/models/{name}/placement, GET /api/models/{name}/overview · Docs: guides/deployments.md#move-to-another-pool
- **Engine failure reasons** · shipped · engineer, admin
  A failed or frozen engine says why, with log, advice and Retry.
  UI: Models › model, Models › model › Monitoring, Models › model › Overview › Health, Infrastructure › Machines, Home › Health · API: GET /api/compute/engines/{engine_id}/log, POST /api/compute/engines/{engine_id}/restart, GET /api/problems, GET /api/compute/pools · Docs: reference/how-serving-works.md#when-an-engine-fails
- **Serve base models** · shipped · engineer
  Serve a downloaded base model by name through the gateway.
  UI: Models › model › Deploy · API: POST /api/models/{name}/deploy · Docs: guides/deployments.md#deploy-a-version
- **OpenAI-compatible API** · shipped · engineer
  Call any model by name or pinned version, streamed token by token.
  UI: Models › model › API · API: POST /v1/chat/completions, GET /v1/models · Docs: api/overview.md#name-the-model
- **Text completions** · shipped · engineer
  Continue a raw prompt without the chat template, for code completion.
  API: POST /v1/completions · Docs: api/text-completions.md
- **Sampling settings** · shipped · engineer
  Set temperature, top_p, top_k, min_p, penalties, seed and stops.
  API: POST /v1/chat/completions, POST /v1/completions · Docs: api/chat-completions.md#sampling
- **Tool calling** · shipped · engineer
  Call functions from Qwen, Llama, Mistral and gpt-oss models, streamed too.
  API: POST /v1/chat/completions · Docs: api/tool-calling.md
- **Reasoning** · shipped · engineer
  Turn reasoning off or set its effort, returned apart.
  API: POST /v1/chat/completions · Docs: api/reasoning.md
- **Safety model** · partial · engineer, admin
  Block unsafe requests and answers with a guard model, audited.
  API: GET /api/settings/safety, PUT /api/settings/safety, PUT /api/models/{name}/safety, POST /v1/chat/completions, POST /v1/completions · Docs: api/safety.md · Roadmap: API and access
- **Structured output** · partial · engineer
  Hold answers to the model's contract or a requested JSON schema.
  API: POST /v1/chat/completions · Docs: api/structured-output.md · Roadmap: API and access
- **API keys** · shipped · engineer, admin
  Issue named keys scoped to models, with expiry and an audit trail.
  UI: API keys, Models › model › API keys · API: GET /api/keys, GET /api/keys/expiry, POST /api/keys, PUT /api/keys/{key_id}/models, DELETE /api/keys/{key_id} · Policy: key_expiry_days · Docs: api/overview.md#create-an-api-key
- **All-model API keys** · shipped · admin
  Let one key call every model, including ones added later.
  UI: API keys · API: POST /api/keys, PUT /api/keys/{key_id}/models · Docs: api/overview.md#create-an-api-key
- **Harness configs** · shipped · engineer
  Copy ready configs, create a key and see the first request.
  UI: Models › model › Use › API Connect · API: POST /api/keys, GET /api/requests, POST /v1/chat/completions · Docs: get-started/first-model.md#8-create-an-api-key
- **MCP server** · shipped · engineer, ml
  Let Claude, Cursor and other agents run minibrain with a key.
  UI: API keys › Create key › Connect an agent · API: GET /api/auth/session · CLI: minibrain mcp · Docs: api/mcp.md
- **Keys with MCP access** · shipped · admin, engineer
  Keys reach MCP as their creator, within their models and documents.
  UI: API keys › Create key › MCP access · API: POST /api/keys, GET /api/keys · Docs: api/mcp.md#create-a-key-with-mcp-access
- **Playground** · shipped · product, engineer
  Chat with any model, streamed, with every API setting and its code.
  UI: Playground · API: GET /api/playground/models, POST /api/playground/chat/completions · Docs: guides/playground.md#chat-with-a-model
- **Playground functions** · shipped · product, engineer
  Define tools in a form or JSON; paste OpenAI tool definitions.
  UI: Playground › Functions · API: POST /api/playground/chat/completions · Docs: guides/playground.md#functions
- **Playground presets** · shipped · product, engineer
  Save, rename and delete named settings, one loading by default.
  UI: Playground › Presets · API: GET /api/playground/presets, POST /api/playground/presets, PUT /api/playground/presets/{preset_id}, DELETE /api/playground/presets/{preset_id} · Docs: guides/playground.md#presets
- **Playground history** · shipped · product, engineer
  Reopen, rename and delete chats grouped by day, saved encrypted.
  UI: Playground › Recent · API: GET /api/playground/sessions, POST /api/playground/sessions, GET /api/playground/sessions/{chat_id}, PUT /api/playground/sessions/{chat_id}, DELETE /api/playground/sessions/{chat_id} · Policy: request_bodies, log_retention_days · Docs: guides/playground.md#recent-chats
- **Staff chat** · planned · product, admin
  A ChatGPT-like app for staff: history, retrieval, sharing, retention.
  Roadmap: Product priorities
- **Engines per machine** · shipped · admin
  Serve on SGLang, vLLM, MLX, transformers or llama.cpp, on any machine.
  CLI: minibrain engine · Config: MINIBRAIN_SGLANG_PYTHON, MINIBRAIN_VLLM_PYTHON · Docs: reference/how-serving-works.md#engines
- **Runtime adapters on SGLang** · partial · admin
  Load and unload LoRA adapters on SGLang without restarts.
  Docs: reference/how-serving-works.md#engines · Roadmap: Serving
- **Gateway routing** · shipped · admin
  Balance replicas by load, stickiness and overflow, with failover.
  Docs: guides/deployments.md#routing
- **Standalone gateways** · shipped · admin
  Keep serving from the last good config while main is down.
  CLI: minibrain gateway · Config: MINIBRAIN_GATEWAY_TOKEN · Docs: reference/how-serving-works.md#when-main-is-down
- **Gateway call limit** · shipped · engineer, admin
  Busy models answer 503 with Retry-After; the app stays fast.
  API: POST /v1/chat/completions, POST /v1/completions · CLI: minibrain gateway · Config: MINIBRAIN_GATEWAY_CONCURRENCY · Docs: api/overview.md#busy-and-starting-models
- **Teacher pool** · planned · ml, admin
  Keep a larger local teacher loaded; API teachers only by opt-in.
  Roadmap: v2
- **Private frontier endpoint** · planned · engineer, admin
  Offer the large teacher model privately, with scoped keys.
  Roadmap: v2
- **Upstream routes** · shipped · engineer, admin
  Forward apps' OpenAI calls to a reference model and log them.
  UI: Settings › Reference models › Upstream routes, Settings › This install › Network, API keys › Create key · API: GET /api/upstream-routes, POST /api/upstream-routes, PUT /api/upstream-routes/{route_id}, DELETE /api/upstream-routes/{route_id} · Policy: reference_models · Config: MINIBRAIN_OFFLINE · Docs: guides/reference-models.md#upstream-routes
- **Retrieval index** · shipped · product, engineer
  Answer from a per-model index of files, folders, buckets or tables.
  UI: Models › model › Index · API: GET /api/models/{name}/index, PUT /api/models/{name}/index, POST /api/models/{name}/index/sources, DELETE /api/models/{name}/index/sources/{source_id}, POST /api/models/{name}/index/files, DELETE /api/models/{name}/index/sources/{source_id}/files/{file_name}, GET /api/models/{name}/index/documents · Docs: guides/answer.md#the-index
- **PDF and Word documents** · shipped · product, engineer
  Index PDF and Word files; citations name the PDF page.
  UI: Models › model › Index › Add source, Models › model › Index › Documents, Playground · API: POST /api/models/{name}/index/files, POST /api/models/{name}/index/sources, GET /api/models/{name}/index/documents, POST /v1/chat/completions · Docs: guides/answer.md#pdf-and-word-files
- **Index sync** · shipped · product, engineer
  Sync as a job that re-embeds only changed documents.
  UI: Models › model › Index › Sync, Jobs · API: POST /api/models/{name}/index/sync · Docs: guides/answer.md#the-index
- **Hybrid search** · shipped · engineer, ml
  Rank chunks by meaning and by words, within a token budget.
  UI: Models › model › Index › Try a search, Models › model › Index › How it answers · API: POST /api/models/{name}/index/search, PUT /api/models/{name}/index · Docs: guides/answer.md#how-it-answers
- **Citations** · shipped · engineer
  Return the chunks an answer was given and which ones it cites.
  UI: Playground · API: POST /v1/chat/completions, POST /api/playground/chat/completions · Docs: api/chat-completions.md#citations
- **Your own passages** · shipped · engineer
  Send passages from your own retrieval and get citations back.
  UI: Playground · API: POST /v1/chat/completions, POST /api/playground/chat/completions · Docs: guides/your-own-rag.md#call-it-with-your-passages
- **Document access** · shipped · engineer, admin
  Show each key, group or person only the documents they may read.
  UI: API keys › Create key › Documents, Models › model › Index › Add source · API: PUT /api/keys/{key_id}/documents, POST /v1/chat/completions · Docs: guides/answer.md#who-sees-which-documents
- **Embedding models** · shipped · admin, ml
  Embed documents on the CPU with a downloaded or imported model.
  UI: Models › Discover, Models › model › Index › How it answers · API: POST /api/models/{name}/index/sync, PUT /api/models/{name}/index · Docs: guides/answer.md#the-embedding-model
- **Batch jobs** · planned · engineer
  Run a version over a file or query, OpenAI batch compatible.
  Roadmap: v2
- **vLLM backend** · partial · admin
  Serve on vLLM; ROCm production images and llama.cpp adapters later.
  CLI: minibrain engine · Docs: install/gpus.md#sglang-and-vllm · Roadmap: Serving
- **Dedicated instances** · planned · admin
  Give high-traffic models their own or merged-adapter instances.
  Roadmap: v2

## Improve
- **Feedback API** · shipped · engineer
  Send thumbs and corrections from apps by response id.
  UI: Models › model › Use › API Connect · API: POST /v1/feedback · Docs: api/chat-completions.md#send-feedback-on-an-answer
- **Playground feedback** · shipped · product
  Rate or correct any playground answer.
  UI: Playground · API: POST /api/models/{name}/feedback · Docs: guides/feedback.md#rate-or-correct-an-answer-in-the-playground
- **Review queue** · partial · product
  Status filter and word diffs; accept, edit, reject or skip each.
  UI: Feedback · API: GET /api/feedback, GET /api/feedback/facets, GET /api/feedback/{feedback_id}, POST /api/feedback/{feedback_id}/assign, POST /api/feedback/{feedback_id}/review · Docs: guides/feedback.md#review-feedback · Roadmap: Feedback loop
- **Train nudge** · shipped · product
  Feedback shows each model's accepted answers since its newest version.
  UI: Feedback · API: GET /api/feedback/untrained · Docs: guides/feedback.md#train-the-next-version
- **Test examples** · shipped · product, ml
  Tests the next version faces, added by hand or from the Playground.
  UI: Playground › Save as test example, Models › model › Evaluation › What it's tested on, Data › dataset › Used by · API: POST /api/models/{name}/test-examples, GET /api/models/{name}/test-examples, DELETE /api/models/{name}/test-examples/{feedback_id} · Docs: guides/evaluation.md#test-examples
- **Train with feedback** · shipped · product, ml
  Retrain with accepted feedback merged in; Train shows how many rows.
  UI: Models › model › Train › Data · API: GET /api/models/{name}/feedback/summary, GET /api/models/{name}/feedback/training-rows · Docs: guides/feedback.md#train-the-next-version
- **Live scoring** · shipped · product, ml
  Score a share of live answers and chart it against held-out.
  UI: Models › model › Monitoring › Live score · API: GET /api/models/{name}/live-scoring, PUT /api/models/{name}/live-scoring, GET /api/models/{name}/live-scores · Docs: guides/monitoring.md#live-scoring
- **Failure modes** · shipped · product, ml
  Group low-scoring live answers and send them to review.
  UI: Models › model › Monitoring › Failure modes · API: GET /api/models/{name}/failure-modes, POST /api/models/{name}/failure-modes/{mode_id}/review · Docs: guides/monitoring.md#failure-modes
- **Retrain on new data** · planned · product, ml
  Retrain in one click when sources change.
  Roadmap: v2
- **Automatic retrain** · planned · ml
  Retrain once feedback since the last version crosses a threshold.
  Roadmap: v2

## Infrastructure
- **One command install** · shipped · admin
  Start UI, API, gateway, worker and engines with one command.
  CLI: minibrain serve · Config: MINIBRAIN_HOME, MINIBRAIN_UI_URL, MINIBRAIN_WEB_DIST · Docs: reference/cli.md#minibrain-serve
- **Compute pools** · shipped · admin
  See each machine's memory use, current work and the setup.
  UI: Infrastructure › Machines, Infrastructure › Setup · API: GET /api/compute/pools, GET /api/system/infrastructure, GET /api/system · Docs: install/machines.md#pools
- **Health** · shipped · admin
  Each area's check and what it found; problems replace it, worst first.
  UI: Home › Health, Models › model › Overview › Health · API: GET /api/problems, GET /api/problems/checks · Docs: guides/monitoring.md#health
- **Resource alerts** · shipped · admin
  Admins hear when main's own machine is short of resources.
  UI: Sidebar › Notifications, Settings › General › Resource alerts, Home › Health · API: GET /api/notifications, GET /api/problems · Policy: main_busy_percent, main_busy_minutes, main_disk_free_gb, main_api_p95_ms · Docs: guides/monitoring.md#resource-alerts
- **Machine list** · shipped · admin
  Pools and machines with GPU memory, CPU, RAM, running work and totals.
  UI: Infrastructure › Machines · API: GET /api/compute/pools · Docs: install/machine-health.md#the-machine-list
- **Machines by pool or model** · shipped · admin
  Group machines by pool, or by the models they serve.
  UI: Infrastructure › Machines › Group by · API: GET /api/compute/pools · Docs: install/machine-health.md#the-machine-list
- **Machine versions** · shipped · admin
  Compare each machine's libraries, CUDA and NVIDIA driver with main.
  UI: Infrastructure › Machines · API: GET /api/compute/pools · Docs: install/machine-health.md#version-drift
- **Live machine metrics** · shipped · admin
  Charts of CPU, GPU and memory over the last hour, per machine.
  UI: Infrastructure › Machines · API: GET /api/compute/pools, GET /api/compute/pools/{pool}/machines/{host}/metrics · Docs: install/machine-health.md#usage
- **Drain and remove machines** · shipped · admin
  Drain a machine of new work, undrain it, or remove it.
  UI: Infrastructure › Machines · API: POST /api/compute/pools/{pool}/machines/{host}/drain, POST /api/compute/pools/{pool}/machines/{host}/undrain, DELETE /api/compute/pools/{pool}/machines/{host} · Docs: install/machine-health.md#drain-and-remove-a-machine
- **Pool use** · shipped · admin
  Use each pool for any work, serving only or training only.
  UI: Infrastructure › Machines › pool menu › Pool settings · API: GET /api/compute/pools/{pool}/settings, PUT /api/compute/pools/{pool}/settings, GET /api/compute/pools · Docs: guides/deployments.md#pool-use
- **Pool description** · shipped · admin
  Say what a pool is for, shown wherever it is picked.
  UI: Infrastructure › Machines › pool menu › Pool settings, Models › model › Deploy, Models › model › Train · API: PUT /api/compute/pools/{pool}/settings, GET /api/compute/pools · Docs: guides/deployments.md#pool-use
- **Pool links** · shipped · product, ml, admin
  Where things run or are stored is named by pool, with details.
  UI: Models › Add model, Models › model › Train, Models › model › Deploy, Models › model › Overview, Models, Jobs › job · API: GET /api/compute/pools · Docs: install/machines.md#pools
- **GPU sharing** · shipped · admin, ml
  Engines and GPU jobs get their own GPU or a fitting share.
  UI: Jobs › job, Models › model › Versions › version · Docs: install/gpus.md#engines-and-jobs-on-one-machine
- **Remote workers** · shipped · admin
  Join GPU machines that run training and scoring jobs.
  CLI: minibrain worker · Config: MINIBRAIN_MAIN_URL, MINIBRAIN_JOIN_TOKEN · Docs: install/machines.md#add-a-machine
- **Add machine** · shipped · admin
  Pick a pool, copy the one command, watch it join.
  UI: Infrastructure › Machines · API: POST /api/compute/join-tokens, GET /api/compute/join-tokens · Docs: install/machines.md#add-a-machine
- **Pool join tokens** · shipped · admin
  One token per pool; rotating it cuts off the old one.
  UI: Infrastructure › Machines · API: GET /api/compute/join-tokens, POST /api/compute/join-tokens · Config: MINIBRAIN_JOIN_TOKEN · Docs: install/machines.md#join-tokens
- **Approve machines** · shipped · admin
  Machines without a token wait until an admin approves them.
  UI: Infrastructure › Machines › Waiting for approval · API: GET /api/compute/join-requests, POST /api/compute/join-requests/{request_id}/approve, POST /api/compute/join-requests/{request_id}/deny · CLI: minibrain worker --main · Docs: install/machines.md#join-by-approval
- **Artifact storage** · shipped · admin
  Keep artifacts in a local folder or an S3-compatible bucket.
  UI: Settings › Storage · API: GET /api/settings/storage, PUT /api/settings/storage, POST /api/settings/storage/test · Config: storage, MINIBRAIN_STORAGE_S3_SECRET · Docs: install/data-folder.md#keep-artifacts-in-a-bucket
- **Base weights in the bucket** · shipped · admin
  Keep base weights in the bucket; machines fetch them by signed links.
  UI: Settings › Storage › Base model files · Docs: reference/how-serving-works.md#weights-on-other-machines
- **Storage usage** · shipped · admin
  Disks and space per group; open a group for its items.
  UI: Infrastructure › Storage › What's using it · API: GET /api/system/infrastructure, GET /api/compute/pools · Docs: install/data-folder.md#see-what-uses-space
- **Stores** · shipped · admin
  See where each kind of file and record lives.
  UI: Infrastructure › Setup › Stores · API: GET /api/system/infrastructure · Config: MINIBRAIN_HOME · Docs: install/data-folder.md#see-what-uses-space
- **Free up space** · shipped · admin
  Suggest unused items to delete, each on its own page.
  UI: Infrastructure › Storage › Free up space · API: GET /api/system/infrastructure, POST /api/system/job-logs/purge · Docs: install/data-folder.md#see-what-uses-space
- **Job log retention** · shipped · admin
  Delete finished jobs' logs and checkpoints after N days.
  UI: Settings › Storage › Job logs · API: GET /api/settings/job-logs, PUT /api/settings/job-logs · Docs: install/data-folder.md#see-what-uses-space
- **Machine caches** · partial · admin
  See each machine's cache of model copies and downloads.
  UI: Infrastructure › Storage › Disks on other machines · API: GET /api/compute/pools · Docs: install/data-folder.md#see-what-uses-space · Roadmap: Artifact storage
- **Compose for one GPU host** · partial · admin
  Run main, a gateway and a GPU worker apart on one host.
  Config: MINIBRAIN_GATEWAY_TOKEN, MINIBRAIN_JOIN_TOKEN · Docs: install/compose.md#main-gateway-and-worker · Roadmap: v1 scope
- **Highly available main** · shipped · admin
  Run several mains on Postgres, sharing tokens, with one leader.
  Config: MINIBRAIN_DATABASE_URL, MINIBRAIN_GATEWAY_TOKEN, MINIBRAIN_WORKER_TOKEN · Docs: install/production.md#more-than-one-main
- **Slurm and cloud launchers** · planned · admin
  Run jobs on Slurm or on cloud VMs started for the run.
  Roadmap: v2
- **Kubernetes launcher** · planned · admin
  Run training as Jobs and engines as autoscaled Deployments.
  Roadmap: v2
- **Helm chart** · partial · admin
  Run main, gateways and GPU workers by pool on Kubernetes.
  Config: MINIBRAIN_GATEWAY_TOKEN, MINIBRAIN_WORKER_TOKEN, MINIBRAIN_MASTER_KEY_FILE · Docs: install/kubernetes.md · Roadmap: v1 scope
- **OpenShift** · planned · admin
  Install on OpenShift with its security constraints.
  Roadmap: v2
- **Reference hardware** · planned · admin
  Tested server configs with exact driver and image versions.
  Roadmap: Production hardware
- **Appliance** · planned · admin
  Run minibrain preinstalled on a ready server.
  Roadmap: v2

## Security
- **Sign-in** · partial · admin
  Local accounts, OIDC or proxy headers; password guesses throttled per address.
  UI: Sign-in page, Sign-in page › Forgot password? · API: GET /api/auth/session, POST /api/auth/login, POST /api/auth/logout, GET /api/auth/oidc/start, GET /api/auth/oidc/callback · Config: auth.oidc, auth.proxy, MINIBRAIN_OIDC_CLIENT_SECRET · Docs: security/accounts.md#ways-to-sign-in · Roadmap: Accounts and roles
- **First admin** · shipped · admin
  Create the first admin by one-time link, environment or SSO.
  API: POST /api/auth/setup · CLI: minibrain admin setup-link, minibrain admin create · Config: auth.admins, MINIBRAIN_ADMIN_EMAIL, MINIBRAIN_ADMIN_PASSWORD_FILE · Docs: install/first-admin.md
- **Accounts** · shipped · admin
  Invite people, set roles, reset passwords; turning one off revokes its keys.
  UI: Settings › Accounts · API: GET /api/accounts, POST /api/accounts, PATCH /api/accounts/{account_id}, POST /api/accounts/{account_id}/password-link, POST /api/auth/reset · CLI: minibrain admin reset-password · Docs: security/accounts.md#invite-people
- **Roles** · shipped · admin
  Viewer, Builder and Admin, enforced per route, mapped from groups.
  UI: Settings › Accounts › Sign-in and roles · Config: auth.roles, auth.default_role · Policy: default_role · Docs: security/accounts.md#roles
- **Sessions** · shipped · admin
  Idle and absolute session limits, with CSRF on every change.
  UI: Settings › Security › Sign-in · Policy: session_idle_minutes, session_hours · Docs: security/accounts.md#sessions
- **Security policies** · shipped · admin
  Change install policies in one place, locked when set by config.
  UI: Settings › Security · API: GET /api/policies, PUT /api/policies/{name} · Config: policy · Docs: security/policies.md#the-policies
- **Network policy** · shipped · admin
  Run open, allowlisted or fully offline.
  UI: Settings › Security › Network · Policy: network, allowed_hosts · Config: MINIBRAIN_OFFLINE · Docs: security/network.md#what-leaves-your-network
- **Reference model keys** · shipped · admin
  Add OpenAI, Anthropic, Google, Bedrock or compatible models with write-only keys.
  UI: Settings › Reference models, Settings › Security › Reference models, Settings › This install › Network · API: GET /api/reference-models, POST /api/reference-models, PUT /api/reference-models/{reference_id}, DELETE /api/reference-models/{reference_id}, POST /api/reference-models/test, POST /api/reference-models/{reference_id}/test · Policy: reference_models · Config: policy.reference_models, MINIBRAIN_POLICY_REFERENCE_MODELS, MINIBRAIN_OFFLINE · Docs: guides/reference-models.md#add-a-reference-model
- **Claude on Amazon Bedrock** · shipped · admin, ml
  Teach, compare and route with Claude in your AWS account.
  UI: Settings › Reference models, Settings › This install › Network · API: POST /api/reference-models, PUT /api/reference-models/{reference_id}, POST /api/reference-models/test · Policy: reference_models, network, allowed_hosts · Config: MINIBRAIN_OFFLINE · Docs: guides/reference-models.md#claude-on-amazon-bedrock
- **Inside your network** · shipped · admin, product
  Mark a private endpoint so pages say data stayed inside.
  UI: Settings › Reference models, Settings › This install › Network, Models › model › Evaluation › Reference models, Feedback › Label rows · API: GET /api/reference-models, GET /api/models/{name}/reference-runs, POST /api/models/{name}/labelling/estimate, GET /api/upstream-routes · Docs: guides/reference-models.md#inside-your-network
- **Model policy** · shipped · admin
  Limit models by publisher, licence and safe weight format.
  UI: Settings › Security › Models · Policy: model_sources, licence_mode, licences, safetensors_only · Docs: security/policies.md#the-policies
- **Request inputs and answers** · shipped · admin, engineer
  Keep or drop prompts and answers per model, lockable install-wide.
  UI: Models › model › Settings › Request content, Settings › Security › Request logs and API keys · API: PUT /api/models/{name}/request-bodies · Policy: request_bodies, request_bodies_locked · Docs: security/policies.md#request-logs
- **Audit log** · shipped · admin
  Search, filter, inspect and export every audited change, linked to its target.
  UI: Settings › Audit log, Settings › Security › Audit retention · API: GET /api/audit, GET /api/audit/facets, GET /api/audit/{event_id}, GET /api/audit/export · Policy: audit_retention_days · Docs: security/audit.md#browse-and-export
- **Tamper-evident audit** · shipped · admin
  Prove no audit event was changed or removed.
  UI: Settings › Security › Audit integrity, Settings › Audit log · API: GET /api/audit/chain · CLI: minibrain audit verify · Docs: security/audit.md#the-hash-chain
- **Automatic audit checks** · shipped · admin
  Verify the chain hourly and in full nightly; raise every break.
  UI: Home › Health, Settings › Audit log · API: GET /api/problems, GET /api/audit/chain · Docs: security/audit.md#check-the-chain
- **Audit break history** · shipped · admin
  Keep every chain break until an admin acknowledges it with a note.
  UI: Home › Health, Settings › Security › Audit integrity · API: GET /api/audit/chain, POST /api/audit/chain/breaks/{break_id}/acknowledge · Docs: security/audit.md#when-the-chain-breaks
- **Audit access record** · shipped · admin
  Record every audit export and who viewed the log, hourly.
  UI: Settings › Audit log · API: GET /api/audit, GET /api/audit/{event_id}, GET /api/audit/export · Docs: security/audit.md#what-an-event-holds
- **Logging failure alert** · shipped · admin
  Warn when the SIEM fails or falls 15 minutes behind.
  UI: Home › Health, Settings › Security › Audit integrity · API: GET /api/problems · Policy: siem_host · Docs: security/audit.md#send-events-to-a-siem
- **SIEM export** · shipped · admin
  Stream audit events to your SIEM as RFC 5424 syslog.
  UI: Settings › Security › Audit log export · Policy: siem_protocol, siem_host, siem_port, siem_ca_bundle · Docs: security/audit.md#send-events-to-a-siem
- **Encryption at rest** · shipped · admin
  Seal every stored file under its own key, with rotation.
  UI: Settings › Security › Encryption at rest · API: GET /api/settings/encryption, PUT /api/settings/encryption, POST /api/settings/encryption/test, POST /api/settings/encryption/tasks · CLI: minibrain keys status, minibrain keys rotate, minibrain keys encrypt-existing · Policy: encryption · Config: MINIBRAIN_MASTER_KEY_FILE · Docs: security/encryption.md
- **External key managers** · shipped · admin
  Wrap keys with Vault Transit, a PKCS#11 HSM or AWS KMS.
  UI: Settings › Security › Encryption at rest · Policy: vault_address, vault_mount, vault_key, vault_namespace, vault_auth, vault_role_id, vault_auth_mount, vault_ca_bundle, hsm_library, hsm_token, hsm_key, kms_key, kms_region, kms_endpoint, kms_fips · Config: MINIBRAIN_VAULT_TOKEN, MINIBRAIN_VAULT_TOKEN_FILE, MINIBRAIN_VAULT_SECRET_ID, MINIBRAIN_VAULT_SECRET_ID_FILE, MINIBRAIN_HSM_PIN, MINIBRAIN_HSM_PIN_FILE, MINIBRAIN_POLICY_HSM_LIBRARY · Docs: security/key-providers.md
- **Gateway-only engines** · shipped · admin
  Engines refuse any call without their pool's call token.
  CLI: minibrain engine, minibrain gateway · Config: MINIBRAIN_GATEWAY_TOKEN · Docs: security/network.md#how-machines-join
- **Engine TLS** · shipped · admin
  Encrypted, certificate-checked gateway calls to engines on other machines.
  UI: Settings › Security › Network, Settings › This install › Network · API: GET /api/system/install · CLI: minibrain engine, minibrain worker · Policy: engine_tls · Config: policy.engine_tls, MINIBRAIN_POLICY_ENGINE_TLS · Docs: security/network.md#engine-tls
- **AI bill of materials** · shipped · admin
  Download a CycloneDX ML-BOM for each version.
  UI: Models › model › Versions › Model card · API: GET /api/models/{name}/versions/{number}/aibom.json · Docs: security/supply-chain.md#ai-bill-of-materials
- **SBOMs** · shipped · admin
  CycloneDX SBOMs for the Python, web and image dependency sets.
  Docs: security/supply-chain.md#software-bills-of-materials
- **Signed releases** · partial · admin
  Verify every release file and image offline with Sigstore.
  Docs: security/supply-chain.md#signed-releases · Roadmap: Security and accreditation
- **FIPS-ready crypto** · shipped · admin
  Only FIPS-approved algorithms, through OpenSSL or cryptography.
  Docs: security/encryption.md#fips-approved-algorithms
- **FIPS 140-3 mode** · planned · admin
  Validated crypto mode, with STIG and Iron Bank images.
  Roadmap: Security and accreditation
- **SAML and CAC login** · planned · admin
  Native SAML and CAC or PIV sign-in.
  Roadmap: Security and accreditation
- **Control mappings** · planned · admin
  Map controls to CMMC, NIST 800-171, NIST 800-53 and HIPAA.
  Roadmap: Security and accreditation
- **Teams** · planned · admin
  Share models and grant rights per team.
  Roadmap: v2

## Operations
- **Home** · shipped · product
  See models, their next steps, running jobs and health at a glance.
  UI: Home › Models, Home › Jobs, Home › Health · Docs: guides/monitoring.md#home
- **Notifications** · shipped · product, ml, engineer, admin
  An inbox: what needs action and how your runs ended.
  UI: Sidebar › Notifications, Sidebar › Notifications › Needs action, Sidebar › Notifications › Clear all · API: GET /api/notifications, POST /api/notifications/read, POST /api/notifications/clear · Docs: guides/monitoring.md#notifications
- **Notification mutes** · shipped · product, ml, engineer, admin
  Mute the kinds of notification you do not want.
  UI: Settings › Your account › Notifications · API: GET /api/notifications/categories, PUT /api/notifications/categories/{category} · Docs: guides/monitoring.md#notifications
- **Journey strip** · shipped · product
  Seven steps from data to requests, counted live, next one marked.
  UI: Home › From data to an app · Docs: guides/monitoring.md#home
- **Monitoring overview** · shipped · engineer, admin
  Chart requests, errors, latency and tokens per model, live.
  UI: Monitoring › Overview · API: GET /api/requests/overview · Docs: guides/monitoring.md#overview
- **Request log** · shipped · engineer, admin
  Filter every /v1 call with its kept input; live while newest first.
  UI: Monitoring › Requests · API: GET /api/requests, GET /api/requests/facets, GET /api/requests/summary, GET /api/requests/{request_id} · Policy: log_retention_days · Docs: guides/monitoring.md#requests
- **Sortable tables** · shipped · product, ml, engineer, admin
  Sort any table; previews sort by column type, long lists server-side.
  UI: Jobs, Training, Monitoring › Requests, Settings › Audit log, Data › source › Preview › Table, Data › dataset › … › Edit dataset › Query › Write SQL · API: GET /api/jobs, GET /api/requests, GET /api/audit, GET /api/sources/{source_id}/rows, POST /api/query · Docs: guides/monitoring.md#jobs
- **Jobs** · shipped · ml, admin
  Every job by kind, status and pool; cancel, retry or delete.
  UI: Jobs · API: GET /api/jobs, GET /api/jobs/facets, GET /api/jobs/{job_id}, GET /api/jobs/{job_id}/events, POST /api/jobs/{job_id}/cancel, POST /api/jobs/{job_id}/retry, GET /api/artifacts/{artifact_id} · Docs: guides/monitoring.md#jobs
- **Job page** · shipped · product, ml, admin
  One job's progress, inputs, loss, result and log; delete it.
  UI: Training › job, Jobs › job, Models › model › Versions › version · API: GET /api/jobs/{job_id}, GET /api/jobs/{job_id}/metrics, GET /api/jobs/{job_id}/events, POST /api/jobs/{job_id}/cancel, POST /api/jobs/{job_id}/retry, DELETE /api/jobs/{job_id} · Docs: guides/monitoring.md#jobs
- **Why a job waits** · shipped · ml, admin
  Queued jobs show each pool's machines, free memory and why they wait.
  UI: Jobs › job › Where it can start, Training › job › Where it can start, Models › model › Versions › version › Training · API: GET /api/jobs/{job_id} · Docs: guides/training.md#why-a-queued-job-waits
- **Job log** · shipped · ml, admin
  Read a job's events by level, from the last line, with jumps.
  UI: Jobs › job › Logs · API: GET /api/jobs/{job_id}/events · Docs: guides/monitoring.md#jobs
- **OpenTelemetry export** · shipped · admin
  Send traces and metrics to your own collector only.
  UI: Settings › Security › OpenTelemetry export · Policy: otel_protocol, otel_endpoint, otel_headers, otel_service_name, otel_ca_bundle · Config: OTEL_EXPORTER_OTLP_ENDPOINT · Docs: observability/opentelemetry.md
- **Feature requests and problem reports** · shipped · product, ml, engineer, admin
  Tell the minibrain team what you need, from the user menu.
  UI: User menu › Send feedback, Settings › This install › Network · API: GET /api/product-feedback, POST /api/product-feedback · Config: MINIBRAIN_FEEDBACK_URL · Docs: reference/troubleshooting.md#request-a-feature-or-report-a-problem
- **GitHub issue forms** · shipped · product, ml, engineer, admin
  Report bugs and request features on GitHub through short forms.
  Docs: reference/troubleshooting.md#on-github
- **Star on GitHub** · shipped · product, ml, engineer, admin
  Star the open-source repository from the user menu, never a pop-up.
  UI: User menu › Star on GitHub, User menu › What's new · Docs: get-started/introduction.md#updates-and-feedback
- **Usage statistics** · shipped · admin
  Anonymous counts daily, on by default; one switch turns them off.
  UI: Settings › This install › Usage statistics, Settings › This install › Network, Sign-in page · API: GET /api/system/install · CLI: minibrain serve · Config: telemetry, MINIBRAIN_TELEMETRY, MINIBRAIN_USAGE_URL · Policy: usage_statistics · Docs: observability/usage-statistics.md
- **Prometheus metrics** · shipped · admin
  Scrape gateway, job, worker, problem and main metrics by token or address.
  API: GET /metrics · Config: metrics, MINIBRAIN_METRICS_TOKEN, MINIBRAIN_METRICS_ADDRESSES · Docs: observability/metrics.md
- **JSON logs** · shipped · admin
  Log JSON lines with request and response ids.
  Config: logging, MINIBRAIN_LOG_FORMAT · Docs: observability/logs.md#turn-on-json-logs
- **Trace IDs** · shipped · admin, engineer
  Follow one request through main, gateway, engine and its jobs.
  UI: Monitoring › Requests › request › Trace ID, Jobs › job › Trace ID · API: GET /api/requests, GET /api/jobs/{job_id} · Config: MINIBRAIN_LOG_FORMAT · Docs: observability/logs.md#follow-a-request
- **Prometheus alert rules** · shipped · admin
  Alert on outages, busy main, errors, latency, disks, machines, jobs, audit.
  API: GET /metrics · Docs: observability/alerts.md
- **Grafana dashboard** · partial · admin
  Import a ready dashboard over the Prometheus metrics.
  Docs: observability/metrics.md#import-the-grafana-dashboard · Roadmap: Observability
- **Error details** · shipped · product, ml, engineer, admin
  Failures keep their place; Details shows status, path and request id.
  UI: Home, Models, Jobs, Settings › Accounts · Docs: reference/troubleshooting.md#where-to-look-first
- **Health checks** · shipped · admin
  Probe liveness and readiness from a load balancer.
  API: GET /healthz, GET /readyz · Docs: install/production.md#check-the-result
- **This install** · shipped · admin
  See versions, locations, pools and outbound access on one page.
  UI: Settings › This install · API: GET /api/system/install · Docs: reference/troubleshooting.md#where-to-look-first
- **Diagnostics** · shipped · admin
  Download a support zip with every secret scrubbed.
  UI: Settings › This install › Download diagnostics · API: GET /api/system/diagnostics · Docs: reference/troubleshooting.md#where-to-look-first
- **Backup and restore** · shipped · admin
  Back up live to one checked archive; restore into an empty install.
  CLI: minibrain backup, minibrain restore · Docs: install/data-folder.md#back-up
- **API reference** · shipped · engineer, ml
  Browse /v1 and /api with this install's examples and try calls.
  UI: User menu › API reference, Models › model › API · API: GET /api/openapi/v1.json, GET /api/openapi/api.json · Docs: api/overview.md#endpoints
- **What's new** · shipped · product, engineer, admin
  Read the running release's highlights, offline, from the user menu.
  UI: User menu › What's new, User menu › What's new › Read all release notes, Sidebar › Notifications · API: GET /api/system/whats-new · Docs: install/upgrades.md#see-whats-new
- **Update notice** · shipped · admin
  Admins hear once when main starts on a newer release.
  UI: Sidebar › Notifications, Settings › Your account › Notifications · API: GET /api/notifications, POST /api/notifications/clear · Docs: install/upgrades.md#see-whats-new
- **OpenAPI schema** · shipped · engineer
  Print the /api and /v1 schema for generated clients.
  CLI: minibrain openapi · Docs: reference/cli.md#minibrain-openapi
- **Command-line help** · shipped · admin, engineer
  List every command by task, with examples and the docs link.
  CLI: minibrain help · Docs: reference/cli.md
- **Install anywhere** · partial · admin
  Install with uvx, pip, Docker or one curl command.
  Docs: get-started/installation.md · Roadmap: Platforms
- **Air-gapped bundle** · planned · admin
  Install from one offline bundle, tested in CI without network.
  Roadmap: v2
- **Signed update bundles** · planned · admin
  Carry signed app and model updates across the gap, with rollback.
  Roadmap: v2
- **PyPI releases** · planned · admin
  Publish wheels to PyPI through Trusted Publishing.
  Roadmap: v1 scope
- **Notification delivery** · planned · product, admin
  Snooze, history, and notifications sent by email or webhook.
  Roadmap: v2
- **Global search** · planned · product
  ⌘K search for models, data, jobs, settings and actions.
  Roadmap: v2

## Settings
- **Your account** · shipped · product, admin
  Change your name and password, and sign out other devices.
  UI: Settings › Your account · API: GET /api/me, PATCH /api/me, POST /api/me/password, GET /api/me/sessions, DELETE /api/me/sessions, DELETE /api/me/sessions/{session_id} · Docs: security/accounts.md#your-account
- **Appearance** · shipped · product
  Choose a light, dark or device theme.
  UI: Settings › Your account › Appearance, Sign-in page › Theme switch · Docs: security/accounts.md#your-account
- **Install name** · shipped · admin
  Name an install so people can tell it apart at sign-in.
  UI: Settings › Security › Sign-in, Sign-in page · API: GET /api/auth/session · Policy: install_name · Config: policy.install_name, MINIBRAIN_POLICY_INSTALL_NAME · Docs: security/accounts.md#ways-to-sign-in
- **Settings search** · shipped · product, admin
  Find any setting by name or keyword.
  UI: Settings › Search · Docs: security/accounts.md#your-account
- **Install config file** · shipped · admin
  Provision every admin setting from minibrain.yaml, locked in the UI.
  Config: MINIBRAIN_CONFIG · Docs: install/configuration.md
- **Config export** · shipped · admin
  Print the effective settings as minibrain.yaml, secrets named only.
  CLI: minibrain config export · Docs: install/configuration.md#export-the-current-settings
- **Config reload and schema** · planned · admin
  Reload minibrain.yaml on change and check it with a JSON Schema.
  Roadmap: Config file

## Use cases
- **Trade break triage** · partial · uses: Classify preset, Dataset versions, Scores
- **Term sheet extraction** · partial · uses: Extract preset, Structured output
- **Communications surveillance** · partial · uses: Classify preset, Deploy rule, Review queue
- **Research notes in house style** · partial · uses: Rewrite preset, Graders
- **Trade requests from chat** · partial · uses: Extract preset, Structured output, Feedback API
- **Complaint responses** · planned · uses: General preset, Graders, Review queue
- **Call notes in your format** · partial · uses: Rewrite preset, Graders, Train with feedback
- **Claims triage** · partial · uses: Classify preset, Dataset versions
- **Contract clause extraction** · partial · uses: Extract preset, Structured output
- **Clinical note coding** · planned · uses: Extract preset, Air-gapped bundle
- **Ticket and request routing** · partial · uses: Classify preset, Feedback API, Train with feedback
- **Distil an assistant** · partial · uses: Distillation data, Upstream routes, General preset
- **Policy and handbook questions** · partial · uses: Answer preset, Retrieval index, Citations, Document access
- **Answers over your own search** · partial · uses: Answer preset, Passages as context, Prompt layout, Your own passages, Citations on your passages
