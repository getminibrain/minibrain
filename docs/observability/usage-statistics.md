---
title: Usage statistics
description: The anonymous counts minibrain sends once a day, every field they hold, and how to turn them off.
sidebar:
  order: 5
---

minibrain sends anonymous usage counts once a day, so its developers see which features people use. They are on by
default and are the only thing minibrain sends on its own; one setting turns them off. A
[feature request or problem report](../reference/troubleshooting.md#request-a-feature-or-report-a-problem) goes only
when someone sends one.

## Turn them off

Any one of these:

```sh
MINIBRAIN_TELEMETRY=0 minibrain serve
```

```yaml title="minibrain.yaml"
telemetry: false
```

- The **Usage statistics** switch under **Settings › Observability**. It is the policy `usage_statistics`: the two
  settings above, `policy.usage_statistics` and `MINIBRAIN_POLICY_USAGE_STATISTICS` lock it, and every change is
  audited.
- `MINIBRAIN_OFFLINE=1`, or the Offline network policy ([Air-gapped installs](../install/air-gapped.md)).
- Under the Allowlist network policy they go only when `getminibrain.com` is on the list.

## What is sent

Every field, and nothing else:

| Field | Holds |
|---|---|
| `schema` | The payload format, `1` |
| `install_id` | A random UUID made at the first send, tied to nothing else |
| `version` | The minibrain version |
| `os` | The coordinator's operating system: `linux`, `macos`, `windows` or `other`. No version or host name |
| `engines` | Serving engines running now: `sglang`, `vllm`, `mlx`, `transformers`, `llamacpp` |
| `accelerators` | Accelerator kinds on online machines: `cuda`, `rocm`, `xpu`, `mps`, `cpu`. No GPU model or count |
| `counts.models`, `counts.versions`, `counts.datasets`, `counts.machines` | How many, as a range |
| `counts.requests` | `/v1` requests in the last 24 hours, as a range |
| `features` | Features this install has used, from the fixed list below |

Ranges, never exact numbers: `0`, `1`, `2-9`, `10-99`, `100-999`, `1000-9999`, `10000-99999`, `100000-999999` or
`1000000+`.

Features: `upload_sources`, `folder_sources`, `s3_sources`, `database_sources`, `iceberg_sources`, `delta_sources`,
`connections`, `labelling`, `prompt_versions`, `fine_tuning`, `full_fine_tuning`, `dpo`, `grpo`, `deployments`,
`base_model_deployments`, `feedback`, `live_scoring`, `reference_models`, `upstream_routes`, `retrieval`, `rebase`,
`playground`, `api_keys`, `exports`, `single_sign_on`, `proxy_sign_in`, `s3_storage`, `postgres`, `opentelemetry`,
`prometheus`, `siem` and `external_keys` (Vault, an HSM or AWS KMS holding the master key). Each is listed when the
install has at least one, such as a deployment; a feature never carries a name, a count or a setting.

```json
{
  "schema": 1,
  "install_id": "9b2f6c1e-4d7a-4f0e-8a51-3c7e2d90b4a6",
  "version": "0.1.2",
  "os": "linux",
  "engines": ["vllm"],
  "accelerators": ["cpu", "cuda"],
  "counts": {
    "models": "2-9",
    "versions": "10-99",
    "datasets": "2-9",
    "machines": "2-9",
    "requests": "1000-9999"
  },
  "features": ["api_keys", "deployments", "fine_tuning", "prompt_versions", "upload_sources"]
}
```

## What is never sent

Prompts, answers, data, the names of models, datasets, machines or people, host names, addresses and keys.

## When and where

- The leader coordinator sends at most once a day: first about a minute after it starts, then a day after the last
  send. Workers, engines and gateways never send.
- They go over HTTPS to `https://getminibrain.com/usage`, which runs on Cloudflare. It checks each payload and passes
  the counts to OpenPanel, analytics software on servers the developers run, where they are kept. No analytics company
  receives them.
- A failed send is dropped, never retried in a loop, and never delays a start or a request. The next try is a day
  later.
- The receiving server sees the sender's address and does not store, log or pass it on. The
  [privacy notice](https://getminibrain.com/privacy#software) covers what happens to the counts.

## Where you see it

- `minibrain serve` prints one line at every start while they are on, with how to turn them off.
- The setup page, where the first admin is created, says so at its foot.
- **Settings › Observability › Usage statistics** has the switch. **Show what is sent** opens the last send: when, where
  to, whether it arrived, and its full payload.
- **Settings › Network › Destinations** lists `getminibrain.com/usage` and whether the network policy allows it.
- The coordinator keeps the install ID, the last send's time and payload in `usage.json` in its home folder.
