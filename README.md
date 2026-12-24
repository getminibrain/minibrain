<div align="center">

<br>

<p>
<img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/logo-light.svg#gh-light-mode-only" alt="minibrain" width="200">
<img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/logo-dark.svg#gh-dark-mode-only" alt="minibrain" width="200">
</p>

Train, evaluate and run your own AI models. Open source.<br>
<br>
[![CI](https://img.shields.io/github/actions/workflow/status/getminibrain/minibrain/ci.yml?branch=main&label=CI)](https://github.com/getminibrain/minibrain/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/getminibrain/minibrain?label=release)](https://github.com/getminibrain/minibrain/releases)
[![Signed](https://img.shields.io/badge/signed-Sigstore-blue)](https://getminibrain.com/docs/install/verify-release)
[![License](https://img.shields.io/github/license/getminibrain/minibrain)](https://github.com/getminibrain/minibrain/blob/main/LICENSE)

[Docs](https://getminibrain.com/docs) · [Quickstart](https://getminibrain.com/docs/get-started/quickstart) ·
[API](https://getminibrain.com/docs/api/overview) · [Changelog](https://github.com/getminibrain/minibrain/blob/main/CHANGELOG.md)

<br>

<img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/hero-framed-light.webp#gh-light-mode-only" alt="Card support's Overview in minibrain: deployed v1 on local; 365 requests in 24 hours at p95 98 ms with no errors; v1 live at 94.0% label accuracy, 38.7 points above v0's 55.3%; and its latest activity" width="920">
<img src="https://raw.githubusercontent.com/getminibrain/minibrain/main/docs/assets/screenshots/hero-framed-dark.webp#gh-dark-mode-only" alt="Card support's Overview in minibrain: deployed v1 on local; 365 requests in 24 hours at p95 98 ms with no errors; v1 live at 94.0% label accuracy, 38.7 points above v0's 55.3%; and its latest activity" width="920">

</div>

---

One open-source platform for the whole loop of building your own LLMs, open-weight and of any size:

**[Data](https://getminibrain.com/docs/build/data)**<br>
Files, folders, Postgres, MySQL, S3, Iceberg and Delta tables, or the logged calls of an upstream model, shaped with
SQL (DuckDB) into versioned datasets with quality checks and personal-data scrubbing.

**[Models](https://getminibrain.com/docs/build/models)**<br>
Open-weight models from a reviewed catalogue (Qwen, Gemma, Llama, GLM, gpt-oss, Mistral and more), Hugging Face, S3 or
a folder, with the GPU memory each needs shown before it downloads.

**[Eval](https://getminibrain.com/docs/build/evaluation)**<br>
A prompt-only baseline as version 0, built-in graders, an LLM judge and reference models side by side, with every
version scored on the same held-out rows.

**[Train](https://getminibrain.com/docs/build/training-methods)**<br>
SFT with LoRA/QLoRA; full fine-tuning, DPO and GRPO in beta. Each run is planned to fit the GPU that trains it, or in
beta several GPUs of one machine; pause a run and resume it from its checkpoint.

**[Serve](https://getminibrain.com/docs/build/deployments)**<br>
vLLM, SGLang, llama.cpp, MLX or transformers behind one OpenAI-compatible `/v1`, with replicas across pools of GPUs,
models larger than one GPU split across a machine's GPUs, and rollback to any version.

**[Retrieve](https://getminibrain.com/docs/build/answer)**<br>
A search index per model over your documents, PDF and Word included, filtered by access group, with citations on
`/v1`.

**[Improve](https://getminibrain.com/docs/build/feedback)**<br>
Ratings and corrections from your app, and rows labelled by a reference model, reviewed and trained into the next
version.

**[Operate](https://getminibrain.com/docs/build/monitoring)**<br>
A request log, Prometheus metrics, OpenTelemetry, single sign-on, roles, encryption with your own key manager, a
tamper-evident audit log and signed releases.

<br>

## Quick start

From an empty machine to a trained model answering over the API in about 10 minutes, on Linux or a Mac with Apple
silicon:

```sh
$ curl -LsSf https://getminibrain.com/install.sh | sh
```

1. Press **Y** to start it, and create the admin account in the page that opens.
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

**Other ways to run it:** [Python and uv](https://getminibrain.com/docs/install/python) · [Docker](https://getminibrain.com/docs/install/docker) · [Docker Compose](https://getminibrain.com/docs/install/compose) ·
[Kubernetes](https://getminibrain.com/docs/install/kubernetes) · [Air-gapped](https://getminibrain.com/docs/install/air-gapped)

<br>

## Will it fit?

`minibrain check` answers for the machine it runs on, before you add a model:

```sh
$ minibrain check
```

```text
Device    mps: Apple GPU (arm64)
          11.8 GB unified memory usable by the GPU
Serving   up to 1.7B on this machine (11.8 GB usable, 16-bit weights load in 32-bit here)
Ready
```

Roughly, a Mac with Apple silicon runs models up to 8B, one 24 GB NVIDIA GPU up to 8B and one 80 GB GPU up to 32B in
FP8. Larger models split across several GPUs of one machine, and a GGUF mixture of experts can keep its experts in
RAM. AMD and Intel GPUs work too: [Requirements](https://getminibrain.com/docs/install/requirements).

<br>

## The API

Three ways in, all with the same `mb_` keys:

<dl>
<dd><b><a href="https://getminibrain.com/docs/api/overview"><code>/v1</code></a></b> &nbsp;·&nbsp; OpenAI-compatible, so any OpenAI client works: chat and text completions, streaming, structured output, tool calling and reasoning. <code>support-triage</code> calls the live version; <code>support-triage@2</code> pins one, and a key names the models it may call.</dd>
<dd><b><a href="https://getminibrain.com/docs/api/management"><code>/api</code></a></b> &nbsp;·&nbsp; Everything the UI does, from a script: add data, train, deploy and follow jobs.</dd>
<dd><b><a href="https://getminibrain.com/docs/api/mcp"><code>/mcp</code></a></b> &nbsp;·&nbsp; An MCP server, or <code>minibrain mcp</code> over stdio, so Claude, Cursor and other agents can run minibrain.</dd>
</dl>

<br>

## Scale out

`minibrain serve` runs all three parts on one machine. As you grow, run each on its own machines:

```sh
# Coordinator: the UI, /api and the job queue. Needs no GPU.
$ minibrain coordinator

# Worker, on each GPU machine: trains models and serves them.
$ MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker \
  --coordinator https://minibrain.example.com --pool gpu-a10

# Gateway: answers /v1 and keeps answering while the coordinator restarts.
$ minibrain gateway --coordinator-url https://minibrain.example.com
```

[Architecture](https://getminibrain.com/docs/reference/architecture) · [Add machines](https://getminibrain.com/docs/install/machines) ·
[Deploy in production](https://getminibrain.com/docs/install/production)

<br>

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

<br>

## Contribute

Pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) has the setup, the checks and how to send one;
outside contributors sign the [contributor licence agreement](CLA.md) once, by a comment on their first pull request.

<br>

## License

[Apache-2.0](https://github.com/getminibrain/minibrain/blob/main/LICENSE)
