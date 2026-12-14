<div align="center">

<img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/logo-light.svg#gh-light-mode-only" alt="minibrain" width="300">
<img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/logo-dark.svg#gh-dark-mode-only" alt="minibrain" width="300">

**Own your intelligence.**<br>
Train, evaluate and run your own AI models. Open source.

[![CI](https://img.shields.io/github/actions/workflow/status/getminibrain/minibrain/ci.yml?branch=main&label=CI)](https://github.com/getminibrain/minibrain/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/getminibrain/minibrain?label=release)](https://github.com/getminibrain/minibrain/releases)
[![Signed](https://img.shields.io/badge/signed-Sigstore-blue)](https://getminibrain.com/docs/install/verify-release)
[![License](https://img.shields.io/github/license/getminibrain/minibrain)](https://github.com/getminibrain/minibrain/blob/main/LICENSE)

[Docs](https://getminibrain.com/docs) · [Quickstart](https://getminibrain.com/docs/get-started/quickstart) ·
[Install](https://getminibrain.com/docs/install/requirements#choose-how-to-install) · [API](https://getminibrain.com/docs/api/overview) ·
[Changelog](https://github.com/getminibrain/minibrain/blob/main/CHANGELOG.md) ·
[Roadmap](https://github.com/getminibrain/minibrain/blob/main/ROADMAP.md)

<img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/model-overview-light.webp#gh-light-mode-only" alt="A model's Overview in minibrain: v1 deployed, with its requests, latency, errors and cost, its task, target, base, data and API name, and its latest activity and versions" width="920">
<img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/model-overview-dark.webp#gh-dark-mode-only" alt="A model's Overview in minibrain: v1 deployed, with its requests, latency, errors and cost, its task, target, base, data and API name, and its latest activity and versions" width="920">

<table>
  <tr>
    <td width="33%" valign="top" align="center">
      <img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/add-model-light.webp#gh-light-mode-only" alt="Add model: a base model, a dataset or none yet, the output and the instructions" width="290">
      <img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/add-model-dark.webp#gh-dark-mode-only" alt="Add model: a base model, a dataset or none yet, the output and the instructions" width="290">
      <br><sub>Add a model</sub>
    </td>
    <td width="33%" valign="top" align="center">
      <img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/version-results-light.webp#gh-light-mode-only" alt="A trained version at 90.2% against its 59.8% baseline, meeting the 85% target, with its cost and latency" width="290">
      <img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/version-results-dark.webp#gh-dark-mode-only" alt="A trained version at 90.2% against its 59.8% baseline, meeting the 85% target, with its cost and latency" width="290">
      <br><sub>Score every version</sub>
    </td>
    <td width="33%" valign="top" align="center">
      <img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/monitoring-light.webp#gh-light-mode-only" alt="Monitoring: requests, error rate, latency and tokens for each live model" width="290">
      <img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/monitoring-dark.webp#gh-dark-mode-only" alt="Monitoring: requests, error rate, latency and tokens for each live model" width="290">
      <br><sub>Watch it serve</sub>
    </td>
  </tr>
</table>

</div>

---

A rented model runs on someone else's servers, sees every prompt you send and changes when its provider decides.
minibrain turns your data into models you own: score a prompt-only baseline, train only when the numbers say it pays,
and serve the winner on an OpenAI-compatible endpoint, on your own hardware or cloud.

- **Any size.** From a fast task model to a private frontier endpoint, on the open model that fits the job: Qwen,
  Gemma, Llama, GLM, gpt-oss, Mistral and more from a reviewed catalogue, or any model from Hugging Face.
- **Eval first.** Every model starts as a baseline, scored once it has data; each trained version is compared on the
  same held-out rows, with its cost and latency.
- **Easy to start.** Presets for classify, extract, rewrite, text-to-SQL and answers from your documents; datasets
  from a few picks or your own SQL.
- **Runs where you run.** Signed releases, single sign-on, encryption with your own key manager, and fully air-gapped
  when you need it.
- **Yours to keep.** Weights, data, scores and logs stay on your infrastructure; export a model at any time.

## Quick start

From an empty machine to a trained model answering over the API in about 10 minutes, on Linux or a Mac with Apple
silicon:

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
minibrain serve
```

1. Open the setup link it prints and create the admin account.
2. On **Home**, click **Add the demo model and data**. minibrain adds the demo datasets and a classifier on Qwen3
   0.6B, and scores version 0, the prompt-only baseline.
3. Click **Train**, keep the **Balanced** preset and click **Train v1**. About 6 minutes later on an Apple silicon
   Mac, v1 is scored on the same held-out rows as v0, side by side.
4. Click **Deploy**, create a key under **Use › Connect**, and call the model with any OpenAI client:

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="mb_...")
reply = client.chat.completions.create(
    model="demo-travel-intents",
    messages=[{"role": "user", "content": "My suitcase did not arrive"}],
)
print(reply.choices[0].message.content)
```

Next, train a version on your own data: [Your first model](https://getminibrain.com/docs/get-started/first-model).

### Will it run here?

| Machine | Models | Good for |
|---|---|---|
| Apple silicon Mac | Up to 8B (16 GB serves up to 1.7B, 64 GB up to 8B) | The quick start, trying minibrain, building small models |
| 24 GB NVIDIA GPU, such as an L4, A10G or RTX 4090 | Up to 8B | Training and serving one model at a time |
| 80 GB NVIDIA GPUs, such as an H100 or A100 | Up to 32B in FP8 | Production: several models, on one machine or many |

**Discover** shows the memory each model needs to run and to train, and where it fits, before anything downloads.
AMD and Intel GPUs work with their own PyTorch builds: [Requirements](https://getminibrain.com/docs/install/requirements).

<details>
<summary>Other ways to run it</summary>

```sh
uvx --python 3.12 minibrain serve                     # straight from PyPI with uv
pip install minibrain && minibrain serve              # any Python 3.12 or 3.13

docker run --name minibrain -p 127.0.0.1:8000:8000 -v minibrain-data:/data \
  ghcr.io/getminibrain/minibrain                      # CPU

docker run -d --name minibrain --gpus all --shm-size 8g -p 127.0.0.1:8000:8000 -v minibrain-data:/data \
  ghcr.io/getminibrain/minibrain:cuda                 # NVIDIA GPUs
```

In Docker, `docker logs minibrain | grep setup` finds the setup link. Requirements, PyTorch backends, Compose,
air-gapped installs, upgrades and signature checks are in the
[install guide](https://getminibrain.com/docs/install/requirements).

</details>

## How it works

| | Step | What happens |
|---|---|---|
| 1 | **Add data** | Upload files, or read databases, buckets and lakehouse tables in place, then pick the columns or write SQL. Held-out rows are set aside for scoring. |
| 2 | **Add a model** | Pick a base model, a dataset (or none yet) and a preset (classify, extract, rewrite, write SQL, answer), or your own output: labels, JSON or free text. |
| 3 | **Baseline** | Version 0, the base model plus instructions, is scored as soon as there are rows to score it on. |
| 4 | **Train** | Start a run. The new version is scored on the same held-out rows and compared with version 0. |
| 5 | **Deploy** | Deploy the version that wins; the API name now routes to it. |
| 6 | **Improve** | Reviewed feedback and new data lead to the next version. |

## What's inside

| | |
|---|---|
| [Data](https://getminibrain.com/docs/build/data) | CSV, TSV, JSON, JSON Lines and Parquet files, server folders, S3, PostgreSQL, MySQL, Iceberg and Delta Lake tables, and the logged calls of an [upstream route](https://getminibrain.com/docs/build/distillation), shaped in a few picks or with SQL into versioned datasets, with quality and personal-data checks |
| [Base models](https://getminibrain.com/docs/build/models) | A reviewed catalogue of open models, or any model from Hugging Face, an S3 bucket or a folder, with the fit on your machines shown before you download |
| [Answers from documents](https://getminibrain.com/docs/build/answer) | A search index per model over uploads, folders, buckets or a table, PDF and Word included and filtered by access group; answers cite the page and are scored on how well the documents support them |
| [Training](https://getminibrain.com/docs/build/training) | LoRA, QLoRA and full fine-tuning, DPO on feedback pairs and GRPO with your graders as rewards, planned to fit the memory of the machine that trains |
| [Evaluation](https://getminibrain.com/docs/build/evaluation) | A scored baseline, every version on the same held-out rows, built-in graders and a judge model, reference models side by side, and a model card for each version |
| [Serving](https://getminibrain.com/docs/build/deployments) | SGLang, vLLM, MLX, transformers or llama.cpp behind one OpenAI-compatible API, with replicas across pools of machines and rollback to any version |
| [Feedback](https://getminibrain.com/docs/build/feedback) | Ratings and corrections from the Playground or your app, and rows [labelled by a reference model](https://getminibrain.com/docs/build/labelling), reviewed, then trained into the next version |
| [Operations](https://getminibrain.com/docs/build/monitoring) | A request log, Prometheus metrics, OpenTelemetry and JSON logs, Docker Compose and Helm, and several coordinators on Postgres |
| [Security](https://getminibrain.com/security) | Single sign-on, roles, encryption at rest with your own key manager, a tamper-evident audit log, network policies and signed releases |

## The API

Any OpenAI client works: chat and text completions, streaming,
[structured output](https://getminibrain.com/docs/api/structured-output),
[tool calling](https://getminibrain.com/docs/api/tool-calling) and
[reasoning](https://getminibrain.com/docs/api/reasoning).

- `support-triage` follows the live version; `support-triage@2` pins one.
- Keys start with `mb_` and name the models they may call.
- An [MCP server](https://getminibrain.com/docs/api/mcp) at `/mcp`, or `minibrain mcp` over stdio, lets Claude,
  Cursor and other agents run minibrain with an API key.

Details: [API overview](https://getminibrain.com/docs/api/overview).

## Scale out

One command runs everything on one machine. The same package adds machines as you grow:

| Command | Runs |
|---|---|
| `minibrain serve` | Everything on one machine: the coordinator (UI, API, gateway), a job worker and one engine per base model |
| `minibrain coordinator` | The coordinator alone, on a machine with no GPU |
| `minibrain worker --coordinator http://coordinator:8000 --pool gpu` | A GPU worker on another machine, pulling jobs from the coordinator |
| `minibrain gateway --coordinator-url http://coordinator:8000 --port 8100` | A standalone `/v1` gateway that keeps answering while the coordinator restarts |

Base models come from Hugging Face or a mirror, an S3 bucket, or a local folder; `MINIBRAIN_OFFLINE=1` turns off
every outbound call. The steps for a production layout are in
[Deploy in production](https://getminibrain.com/docs/install/production).

## Security and help

- **Found a vulnerability?** Report it in private: see
  [SECURITY.md](https://github.com/getminibrain/minibrain/blob/main/SECURITY.md).
- **Check a release** before you install it: [Verify a release](https://getminibrain.com/docs/install/verify-release).
- **Usage statistics.** minibrain sends anonymous usage counts once a day, never prompts, data or names;
  `MINIBRAIN_TELEMETRY=0` turns them off: [Usage statistics](https://getminibrain.com/docs/operate/usage-statistics).
- **Stuck?** Start with [Troubleshooting](https://getminibrain.com/docs/operate/troubleshooting), then open an
  [issue](https://github.com/getminibrain/minibrain/issues).
- **Want a first model built with you, on your own data?** [Talk to us](https://getminibrain.com/#talk), or write to
  hello@getminibrain.com.

## Develop

Needs [uv](https://docs.astral.sh/uv/), Node with pnpm, and [mise](https://mise.jdx.dev).

```sh
mise run setup    # install Python and web dependencies
mise run dev      # API and worker on :8000, UI with hot reload on :5173
mise run check    # tests, ruff, pyright, biome, tsc
mise run build    # wheel with the built UI inside
mise run e2e      # the core journey in a browser, with fake serving and jobs
```

Inside the repo, with mise activated in your shell, `minibrain <command>` runs the repo's version against the dev
install in `.minibrain/` (for example `minibrain backup` or `minibrain admin reset-password`); `mise exec -- minibrain
<command>` does the same without activation.

`mise run setup-link` prints a fresh link to create the first admin; `mise run api-types` regenerates the TypeScript
client after API changes.

Pull requests are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) says how, and outside contributors sign the
[contributor licence agreement](CLA.md) once, by a comment on their first pull request.

## License

[Apache-2.0](https://github.com/getminibrain/minibrain/blob/main/LICENSE)
