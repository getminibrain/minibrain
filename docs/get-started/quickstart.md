---
title: Quickstart
description: Install minibrain, add the demo model and get its first answer over the OpenAI-compatible API, in three steps.
sidebar:
  order: 2
---

This quickstart takes three steps from an empty machine to an answer over the API, with no training.

Needs: Linux or a Mac with Apple silicon, and internet access for the downloads.

## 1. Install and start

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
minibrain serve
```

`minibrain: command not found` means the shell has not picked up the new `PATH`: open a new terminal, or run the start
command the installer printed.

The terminal prints a one-time setup link. Open it, enter an email and a password of at least 12 characters, and
click **Create admin account**. You land on **Home**.

## 2. Add the demo model

1. On **Home**, click **Add demo data**.
2. Tick **A demo model** and click **Add demo data**. Adding it accepts the licence of its base, Qwen3 0.6B
   (Apache 2.0), for the install.
3. Click **Open** on the "Demo data added" notice.

The model **Demo travel intents** is a classifier. It sorts travel support messages into 5 intents and comes with a
dataset of 750 rows. Its base downloads first. Then v0 is scored on the held-out rows, and the score shows on the
**Evaluation** tab.

## 3. Deploy and call it

<img class="dark:sl-hidden" src="../assets/screenshots/connect-light.webp" alt="The Connect dialog for Travel desk: Create a key, the base URL http://127.0.0.1:8000/v1 and model travel-desk, and the call as curl">
<img class="light:sl-hidden" src="../assets/screenshots/connect-dark.webp" alt="The Connect dialog for Travel desk: Create a key, the base URL http://127.0.0.1:8000/v1 and model travel-desk, and the call as curl">

1. Once v0 has its score, click **Deploy** in the model's header, then **Deploy v0**. The status under the model's
   name reads **Deployed v0 on local**.
2. Click **Use › Connect**, then **Create a key**. The key starts with `mb_` and is shown once.
3. Copy the call from the **API** tab, which has your key filled in. Or run this one, with your key in place of
   `mb_…`:

```sh
export MINIBRAIN_API_KEY=mb_…
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "demo-travel-intents", "messages": [{"role": "user", "content": "My suitcase did not arrive"}]}'
```

The answer, in `choices[0].message.content`, is one of the 5 intents, such as `lost_luggage`. The dialog's status
line reads "Connected: a request arrived".

The same call from Python (`pip install openai`), in the same terminal:

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="demo-travel-intents",
    messages=[{"role": "user", "content": "My suitcase did not arrive"}],
)
print(reply.choices[0].message.content)
```

## Next

- [Your first model](first-model.md): the same path on your own data, with training.
- [Choose how to install](../install/requirements.md#choose-how-to-install): every way to install.
- [API overview](../api/overview.md): keys, endpoints and errors.
