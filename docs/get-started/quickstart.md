---
title: Quickstart
description: Install minibrain, add the demo model and get its first answer over the OpenAI-compatible API, in three steps.
sidebar:
  order: 2
---

Three steps take you from an empty machine to an answer from a model over the API, with no training. You need Linux
or a Mac with Apple silicon, and internet access for the downloads.

## 1. Install and start

Install minibrain and start it:

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
minibrain serve
```

If the terminal answers `minibrain: command not found`, open a new terminal or run the start command the
installer printed: it puts minibrain on the `PATH` of new terminals.

You should see a one-time setup link in the terminal. Open it, enter an email and a password of at least 12
characters, and click **Create admin account**. You land on **Home**.

## 2. Add the demo model

On **Home**, click **Add demo data**, tick **A demo model** and click **Add demo data**.

You should see "Demo data added". minibrain adds the demo datasets to a **Demo** folder under **Data** and builds a
model named **Demo travel intents** on Qwen3 0.6B: a classifier that sorts 750 travel support messages into 5 intents.
It downloads the base first; the dialog names its licence, Apache 2.0, and adding the model accepts it for the
install. Click **Open** on the notice: when the download ends, version 0 is scored on the held-out rows, and the
score is on the **Evaluation** tab.

## 3. Deploy and call it

A model answers its API name once a version is deployed.

1. When version 0 has its score, click **Deploy** in the model's header, then **Deploy v0**. The header reads
   **Deployed · v0 on local**.
2. Click **Use** › **Connect**, then **Create a key**. The **API** tab shows the call with your key filled in, and
   **Send test request** sends one from the dialog.

The same call from your own code, with your key in place of `mb_…` (Python needs `pip install openai`):

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="mb_…")
reply = client.chat.completions.create(
    model="demo-travel-intents",
    messages=[{"role": "user", "content": "My suitcase did not arrive"}],
)
print(reply.choices[0].message.content)
```

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer mb_…" \
  -H "Content-Type: application/json" \
  -d '{"model": "demo-travel-intents", "messages": [{"role": "user", "content": "My suitcase did not arrive"}]}'
```

You should see the model's answer in `choices[0].message.content`: an intent such as `lost_luggage`, or a sentence.
v0 is a chat assistant, prompted with a few examples from the data. To hold it to the five intents, click **Restrict
answers** above the model's tabs ([Labels for a chat assistant](../guides/custom-models.md#labels-for-a-chat-assistant)).
The status line at the foot of the **API** tab turns green when the call arrives.

## Next

- [Your first model](first-model.md): the same path on your own data, with training.
- [Installation](installation.md): every way to install.
- [API overview](../api/overview.md): keys, endpoints and errors.
