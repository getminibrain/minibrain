---
title: Quickstart
description: Install minibrain, add the demo model, train a version that beats its baseline and call it, in 10 minutes.
sidebar:
  order: 2
---

From an empty machine to a trained model that beats its baseline and answers over the API, in about 10 minutes on a
laptop. Needs Linux or a Mac with Apple silicon, and internet access for the downloads.

On a remote GPU machine, log in with `ssh -L 8000:127.0.0.1:8000 <machine>`, so the setup link opens in your own
browser. NVIDIA GPUs need a driver that supports CUDA 13.2 ([GPUs](../install/requirements.md#gpus)).

<div class="docs-flow">

1. Install minibrain:

   ```sh
   curl -LsSf https://getminibrain.com/install.sh | sh
   ```

2. Press **Y** to start it, and create your admin account in the page that opens. You land on **Home**:

   <img class="dark:sl-hidden" src="../assets/screenshots/home-first-light.webp" alt="Home on a new install: Get started with Try the demo and Use your own data, above the steps from data to an app, all at 0">
   <img class="light:sl-hidden" src="../assets/screenshots/home-first-dark.webp" alt="Home on a new install: Get started with Try the demo and Use your own data, above the steps from data to an app, all at 0">

3. Click **Add the demo model and data**. The dialog lists what it adds:

   <img class="dark:sl-hidden" src="../assets/screenshots/demo-dialog-light.webp" alt="The demo dialog with Demo sources and datasets and A demo model ticked, and Add demo data and model ringed">
   <img class="light:sl-hidden" src="../assets/screenshots/demo-dialog-dark.webp" alt="The demo dialog with Demo sources and datasets and A demo model ticked, and Add demo data and model ringed">

4. Click **Add demo data and model**. You land on **Demo card payments**, a classifier for customers' card payment questions.
   It downloads its base, Qwen3 0.6B (1.4 GB), and scores version 0, the untrained baseline, in about 3 minutes.

5. Click **Train**, keep the **Balanced** preset, and click **Train v1**. It trains and scores in about 6 minutes on
   an Apple silicon Mac.

   <img class="dark:sl-hidden" src="../assets/screenshots/qs-train-light.webp" alt="The Train page's Training panel with the Balanced preset picked, and Train ringed">
   <img class="light:sl-hidden" src="../assets/screenshots/qs-train-dark.webp" alt="The Train page's Training panel with the Balanced preset picked, and Train ringed">

6. When it finishes, the version page shows how v1 compares with v0, tested on the same rows that training never
   saw:

   <img class="dark:sl-hidden" src="../assets/screenshots/version-headline-light.webp" alt="A trained v1 against its untrained baseline: v1 94.0%, meets the 85% target, +38.7 points vs v0, with v1 at 94.0% and v0 at 55.3% side by side, and v1 cheaper and faster">
   <img class="light:sl-hidden" src="../assets/screenshots/version-headline-dark.webp" alt="A trained v1 against its untrained baseline: v1 94.0%, meets the 85% target, +38.7 points vs v0, with v1 at 94.0% and v0 at 55.3% side by side, and v1 cheaper and faster">

7. Click **Deploy**, then **Deploy v1**. The status under the model's name reads **Deployed v1 on local**.

   <img class="dark:sl-hidden" src="../assets/screenshots/deploy-light.webp" alt="The Deploy dialog: version v1, the automatic pool, one replica and GPU class Always on, with Deploy v1 ringed">
   <img class="light:sl-hidden" src="../assets/screenshots/deploy-dark.webp" alt="The Deploy dialog: version v1, the automatic pool, one replica and GPU class Always on, with Deploy v1 ringed">

8. Click **Use**, then **Connect**:

   <img class="dark:sl-hidden" src="../assets/screenshots/qs-use-menu-light.webp" alt="The model's Use menu open, with Connect ringed">
   <img class="light:sl-hidden" src="../assets/screenshots/qs-use-menu-dark.webp" alt="The model's Use menu open, with Connect ringed">

9. Click **Create a key**, and run the call from the **API** tab. The answer is one of the 10 intents, such as
   `refund_missing`.

</div>

The same call by hand, with your key in `MINIBRAIN_API_KEY`:

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "demo-card-payments", "messages": [{"role": "user", "content": "My refund has not arrived"}]}'
```

```python title="app.py"
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="demo-card-payments",
    messages=[{"role": "user", "content": "My refund has not arrived"}],
)
print(reply.choices[0].message.content)
```

`demo-card-payments` calls the live version, v1. `demo-card-payments@0` still calls the baseline.

## If something goes wrong

### MB-INS-18

The installer prints the start command instead of asking

**Fix:** It had no terminal to ask through, such as in CI: run the command it printed.

### MB-INS-01

```text
minibrain: command not found
```

**Fix:** Open a new terminal, or run the full path the installer printed.

### MB-INS-19

The setup page did not open

**Fix:** Open the setup link `minibrain serve` printed in the terminal.

### MB-TRAIN-01

**Train** is greyed out

**Fix:** The base is still downloading; its tooltip says so.

## Next

Do the same on your own data: [Your first model](first-model.md).
