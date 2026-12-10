---
title: Quickstart
description: Install minibrain, add the demo model, train a version that beats its baseline and call it, in 15 minutes.
sidebar:
  order: 2
---

From an empty machine to a trained model that beats its baseline and answers over the API, in about 15 minutes on a
laptop. Needs Linux or a Mac with Apple silicon, and internet access for the downloads.

## 1. Install

<p class="docs-time">About 1 minute</p>

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
```

Press **Y** to start minibrain, then create your admin account in the page that opens.

You land on **Home**, which offers the demo:

<img class="dark:sl-hidden" src="../assets/screenshots/home-first-light.webp" alt="Home on a new install: Get started with Try the demo and Use your own data, above the steps from data to an app, all at 0">
<img class="light:sl-hidden" src="../assets/screenshots/home-first-dark.webp" alt="Home on a new install: Get started with Try the demo and Use your own data, above the steps from data to an app, all at 0">


## 2. Add the demo model

<p class="docs-time">About 3 minutes</p>

On **Home**, click **Add the demo model and data**. The dialog lists what it adds: keep both ticked and click **Add
demo data and model**. This accepts the licence of its base, Qwen3 0.6B (Apache 2.0), for the install.

<img class="dark:sl-hidden" src="../assets/screenshots/demo-dialog-light.webp" alt="The demo dialog with Demo sources and datasets and A demo model ticked, and Add demo data and model ringed">
<img class="light:sl-hidden" src="../assets/screenshots/demo-dialog-dark.webp" alt="The demo dialog with Demo sources and datasets and A demo model ticked, and Add demo data and model ringed">

You land on **Demo travel intents**, a classifier that sorts travel support messages into 5 intents, with 750 rows
of data. It downloads its base (about 1.4 GB), then scores version 0, the base with instructions and no training, on
held-out rows no version trains on.

You should see v0's score on the **Evaluation** tab within a few minutes.

## 3. Train a version that beats v0

<p class="docs-time">About 6 minutes</p>

1. Click **Train** in the model's header.
2. Keep **Supervised (SFT)** and the **Balanced** preset, and click **Train v1**.

The version page follows the run. On an Apple silicon Mac it trains and scores in about 6 minutes. v1 is scored on
the same held-out rows as v0, and its headline compares them:

<img class="dark:sl-hidden" src="../assets/screenshots/version-headline-light.webp" alt="A trained v1 against its untrained baseline: v1 90.2%, meets the 85% target, +30.4 points vs v0, with v1 at 90.2% and v0 at 59.8% side by side, and v1 cheaper and faster">
<img class="light:sl-hidden" src="../assets/screenshots/version-headline-dark.webp" alt="A trained v1 against its untrained baseline: v1 90.2%, meets the 85% target, +30.4 points vs v0, with v1 at 90.2% and v0 at 59.8% side by side, and v1 cheaper and faster">

## 4. Deploy and call it

<p class="docs-time">About 2 minutes</p>

1. Click **Deploy** in the model's header. **Version** picks the best-scoring one: check it reads v1, and click
   **Deploy v1**. The status under the model's name reads **Deployed v1 on local**.
2. Click **Use › Connect**, then **Create a key**.
3. Copy the call from the **API** tab, which has your key filled in, and run it in a terminal.

You should see one of the 5 intents, such as `lost_luggage`, and the dialog's status line reads "Connected: a request
arrived".

Or by hand, with your key:

```sh
export MINIBRAIN_API_KEY=mb_…
```

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "demo-travel-intents", "messages": [{"role": "user", "content": "My suitcase did not arrive"}]}'
```

```python title="app.py"
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="demo-travel-intents",
    messages=[{"role": "user", "content": "My suitcase did not arrive"}],
)
print(reply.choices[0].message.content)
```

`demo-travel-intents` calls the live version, v1. `demo-travel-intents@0` still calls the baseline.

## If something goes wrong

### The installer prints the start command instead of asking

**Fix:** It had no terminal to ask through, such as in CI: run the command it printed.

### `minibrain: command not found`

**Fix:** Open a new terminal, or run the full path the installer printed.

### The setup page did not open

**Fix:** Open the setup link `minibrain serve` printed in the terminal.

### **Train** is greyed out

**Fix:** The base is still downloading; its tooltip says so.

## Next

Do the same on your own data: [Your first model](first-model.md).
