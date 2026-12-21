---
title: Management API
description: Script minibrain through /api, the API the UI runs on, to list models, train, deploy and follow jobs.
sidebar:
  order: 10
---

`/api` is the API the minibrain UI runs on: data, models, training, versions, evaluations, deployments, jobs, keys,
monitoring and settings. Scripts and CI use it to start a training run, deploy a version or wait for a job. Apps call
models on [`/v1`](overview.md) instead.

:::caution
`/api` is not versioned. Its paths and fields can change in any release, unlike `/v1`. Pin scripts to a minibrain
version, and check [Get the full schema](#get-the-full-schema) when you upgrade.
:::

## Base URL

Your install's address, the one the UI opens at: `http://127.0.0.1:8000` on a default install. Paths start with
`/api/`, as in `http://127.0.0.1:8000/api/models`. In a distributed install the load balancer sends `/api` to the
coordinators ([The load balancer](../reference/distributed.md#the-load-balancer)).

## Authenticate

A call carries an API key or a signed-in session. With neither, it answers 401 `Sign in to use minibrain`.

| | API key | Session |
|---|---|---|
| For | Scripts, CI, agents | The UI, and a script that signs in as a person |
| Send | `Authorization: Bearer mb_…` | The `minibrain_session` cookie, and `X-CSRF-Token` on every `POST`, `PUT`, `PATCH` and `DELETE` |
| Reaches | The routes in [Routes a key reaches](#routes-a-key-reaches), within the key's models and documents | Every route the person's role allows |
| Role | The key's **Agents (MCP)** role, or its creator's own role when that is lower. Never Admin | The person's role |

### With an API key

Needs: a key with **Agents (MCP)** set to **Viewer** or **Builder**, created under **API keys**
([Create a key with MCP access](mcp.md#create-a-key-with-mcp-access)). Builder can start runs and deploy; Viewer only
reads. A key with **Agents (MCP)** set to **None** calls models on `/v1` only.

```sh
export MINIBRAIN_API_KEY=mb_…
curl http://127.0.0.1:8000/api/models -H "Authorization: Bearer $MINIBRAIN_API_KEY"
```

The key acts as the person who created it, needs no CSRF token, and every change it makes is in the
[audit log](../operate/audit.md) under that person with the key's ID.

### Routes a key reaches

A key reaches the routes the MCP tools, `minibrain run` and file uploads use. Every other `/api` route answers 403,
so a key cannot manage keys, accounts, sign-ins or settings.

| Route | Needs |
|---|---|
| `GET /api/auth/session` | Any key |
| `GET /api/models`, `GET /api/jobs` | Viewer; lists only the key's models and their jobs |
| `GET /api/models/{name}`, `GET /api/models/{name}/versions` | Viewer |
| `GET /api/models/{name}/versions/{number}/card.md` | Viewer |
| `GET /api/jobs/{job_id}` | Viewer; a job of another model answers 404 |
| `POST /api/playground/chat/completions` | Viewer |
| `POST /api/models/{name}/versions` | Builder: start a training run, or add a prompt-only version |
| `POST /api/models/{name}/versions/{number}/promote` | Builder: make a version live |
| `POST /api/models/{name}/deploy` | Builder: deploy or undeploy, move pools, change replicas or the GPU class |
| `POST /api/models/{name}/rescore` | Builder |
| `POST /api/jobs/{job_id}/pause`, `POST /api/jobs/{job_id}/resume` | Builder: pause or resume training |
| `GET /api/models/{name}/model.yaml`, `POST /api/models/{name}/run` | Builder ([Config as code](../install/config-as-code.md)) |
| `GET /api/models/{name}/versions/{number}/answers` | Builder, and a person or key that reads every document in the model's index |
| `GET /api/datasets`, `POST /api/models`, `PUT /api/models/{name}/file` | Builder, on **All models** |
| `POST /api/sources` | Builder, on **All models** ([Send rows from a script](../build/data.md#send-rows-from-a-script)) |

A model outside the key's models answers 403 `This API key does not cover …`.

### With a session

Sign in with a local account's email and password. `POST /api/auth/login` sets the session cookie and answers with
`csrf_token`:

```sh
CSRF=$(curl -s -c cookies.txt http://127.0.0.1:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d "{\"email\": \"admin@example.com\", \"password\": \"$MINIBRAIN_PASSWORD\"}" | jq -r .csrf_token)
```

Send the cookie on every call, and the token on every change:

```sh
curl -b cookies.txt http://127.0.0.1:8000/api/models/demo-travel-intents/deploy \
  -H "X-CSRF-Token: $CSRF" -H "Content-Type: application/json" -d '{"deployed": false}'
```

The session ends like one in the browser: after the install's idle and total limits, or with
`POST /api/auth/logout` ([Accounts and sign-in](../operate/accounts.md)). Accounts that sign in with single sign-on
have no password here: use a key.

## Examples

These run against the demo model, **Demo travel intents** (`demo-travel-intents`), added with
[Demo data](../build/data.md#demo-data), with a Builder key in `MINIBRAIN_API_KEY`. `jq` trims each answer to the
fields shown.

### List models

```sh
curl -s http://127.0.0.1:8000/api/models -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  | jq '.[] | {key, kind, current_version, score, deployment: .deployment.label}'
```

```json
{
  "key": "demo-travel-intents",
  "kind": "custom",
  "current_version": 1,
  "score": 0.9017857142857143,
  "deployment": "v1 · Running"
}
{
  "key": "qwen3-0.6b",
  "kind": "base",
  "current_version": null,
  "score": null,
  "deployment": "Not deployed"
}
```

Custom and base models share one list, keyed by their API name; `?kind=custom` or `?kind=base` keeps one kind.
`score` is the held-out score of the live version, or of the newest scored one, from 0 to 1.

### Start a training run

`POST /api/models/{name}/versions` with `"kind": "lora"` trains a new version on the newest dataset version and
answers at once with the version and its job:

```sh
curl -s http://127.0.0.1:8000/api/models/demo-travel-intents/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "lora", "epochs": 2}' | jq '{number, status, job: .job.id}'
```

```json
{
  "number": 2,
  "status": "training",
  "job": 7
}
```

The body takes the Train page's settings, such as `method`, `rank`, `learning_rate` and `epochs`. A field left out
takes the API's own default, which is not the Balanced preset
([Training API](../build/training-recipes.md#training-api)).

### Follow a job

`GET /api/jobs/{job_id}` reads one job. Its `status` is `queued`, `running`, `paused`, `succeeded`, `failed` or
`cancelled`, and `progress` runs from 0 to 1:

```sh
curl -s http://127.0.0.1:8000/api/jobs/7 -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  | jq '{id, kind, model, version, status, progress, error}'
```

```json
{
  "id": 7,
  "kind": "train",
  "model": "demo-travel-intents",
  "version": 2,
  "status": "succeeded",
  "progress": 1.0,
  "error": null
}
```

Scoring runs as its own job after training ([How jobs run](../reference/jobs.md)), so wait on the version instead:
its `status` goes `training`, `evaluating`, then `ready`, or `failed` or `cancelled`.

```sh
curl -s http://127.0.0.1:8000/api/models/demo-travel-intents/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" | jq -c '.[] | {number, status, score}'
```

```json
{"number":2,"status":"ready","score":0.9017857142857143}
{"number":1,"status":"ready","score":0.9017857142857143}
{"number":0,"status":"ready","score":0.5982142857142857}
```

### Deploy a version

`POST /api/models/{name}/versions/{number}/promote` makes a version live, as **Deploy** does. `"pool": "auto"` picks
the pool where it fits; left out, the model stays on its pool:

```sh
curl -s http://127.0.0.1:8000/api/models/demo-travel-intents/versions/2/promote \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"pool": "auto"}' | jq '{slug, current_version, deployed}'
```

```json
{
  "slug": "demo-travel-intents",
  "current_version": 2,
  "deployed": true
}
```

`gpu_class` (`always_on`, `fixed` or `on_demand`), `memory_gb` and `longest_request` set its
[GPU class](../build/gpu-classes.md); left out, a deployed model keeps its class and a new one takes the pool's
default. A version that fails the [deploy rule](../build/evaluation.md#the-deploy-rule), or is not `ready`, answers
409 with the reason. `POST /api/models/{name}/deploy` with `{"deployed": false}` undeploys the model.

### The same in Python

```python title="train_and_deploy.py"
import os
import time

import requests

BASE = os.environ.get("MINIBRAIN_URL", "http://127.0.0.1:8000")
MODEL = "demo-travel-intents"
DONE = ("ready", "failed", "cancelled")

api = requests.Session()
api.headers["Authorization"] = f"Bearer {os.environ['MINIBRAIN_API_KEY']}"

run = api.post(f"{BASE}/api/models/{MODEL}/versions", json={"kind": "lora", "epochs": 2})
run.raise_for_status()
number = run.json()["number"]

while True:
    versions = api.get(f"{BASE}/api/models/{MODEL}/versions").json()
    version = next(found for found in versions if found["number"] == number)
    if version["status"] in DONE:
        break
    time.sleep(10)
print(f"v{number} {version['status']}, score {version['score']}")

if version["status"] == "ready":
    live = api.post(f"{BASE}/api/models/{MODEL}/versions/{number}/promote", json={"pool": "auto"})
    print(live.json()["detail"] if live.status_code == 409 else f"v{live.json()['current_version']} is live")
```

## Get the full schema

Every route, with its fields, is in the OpenAPI schema. The install does not serve `/openapi.json` or FastAPI's
`/docs` pages.

| Where | Holds |
|---|---|
| **API reference**, in the menu under your name | `/api` with each route's role, and `/v1`, browsable, with this install's examples |
| `GET /api/openapi/api.json` | The same `/api` document as JSON, for a signed-in Viewer or above; keys get 403 |
| [`minibrain openapi`](../reference/cli.md#minibrain-openapi) | One schema of `/api` and `/v1`, printed with no server running, for generating a client |

## Errors

Errors are a plain `{"detail": "…"}`, such as `{"detail": "This needs the Builder role"}`. A body that fails
validation answers 422 with a `detail` list naming each field.

| Status | When | Do |
|---|---|---|
| 401 | No key and no session, or the key is unknown or expired | Send a valid key, or sign in |
| 403 | The role is too low, the key does not cover the model or route, the key has no MCP access, or a session change has no `X-CSRF-Token` | Read the message: it names what is missing |
| 404 | No model, version or job by that name or number | Check the name: `GET /api/models` lists them |
| 409 | The version is not ready, fails the deploy rule, or the run does not fit any machine; or another request changed or deleted the same thing at the same moment ([MB-SERVE-24](../operate/troubleshooting.md#mb-serve-24)) | Read the message; it gives the reason |
| 422 | A field is missing or out of range, or a deploy does not fit its pool: no room for its GPU class, a size under its minimum, a longest request past the model's context | Fix the field the `detail` list names, or read the message |

`/v1` errors: [API overview](overview.md#errors).
