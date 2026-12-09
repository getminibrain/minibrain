---
title: Usage statistics
description: The anonymous counts minibrain sends to help improve it, every field they hold, and how to turn them off.
sidebar:
  order: 5
---

minibrain sends anonymous usage counts so we can see which features people use and where they get stuck. They are on
by default, the only thing minibrain sends to us on its own, and one setting turns them off. A
[feature request or problem report](../reference/troubleshooting.md#request-a-feature-or-report-a-problem) goes only
when someone sends one.

## When and where

- The coordinator sends them at most once a day: the first time about a minute after it starts, then a day after the last send.
  Workers, engines and standalone gateways never send them. With several coordinators, only the one running the background
  jobs sends.
- They go over HTTPS to `https://getminibrain.com/usage`, which runs on Cloudflare. It checks each payload and passes
  the counts on to our analytics software, OpenPanel, on servers we run, where they are kept. No analytics company
  receives them.
- A send that fails is dropped. It never retries in a loop and never delays a start or a request; the next try is a
  day later.
- The server that receives them sees the address they come from and does not store, log or pass it on. The
  [privacy notice](https://getminibrain.com/privacy#software) covers what we do with them.

## What's sent

Every field, and nothing else:

| Field | What it holds |
|---|---|
| `schema` | The payload format, `1`. |
| `install_id` | A random id (UUID) made the first time the coordinator sends, tied to nothing else. |
| `version` | The minibrain version. |
| `os` | The coordinator's operating system: `linux`, `macos`, `windows` or `other`. No version or host name. |
| `engines` | The serving engines running now: `sglang`, `vllm`, `mlx`, `transformers` or `llamacpp`. |
| `accelerators` | The kinds of accelerator on machines that are online: `cuda`, `rocm`, `xpu`, `mps` or `cpu`. No GPU model or count. |
| `counts.models`, `counts.versions`, `counts.datasets`, `counts.machines` | How many there are, as a range. |
| `counts.requests` | How many `/v1` requests came in the last 24 hours, as a range. |
| `features` | Which features this install has used, by name from a fixed list below. |

Counts are ranges, never exact numbers: `0`, `1`, `2-9`, `10-99`, `100-999`, `1000-9999`, `10000-99999`,
`100000-999999` or `1000000+`.

The features are: `upload_sources`, `folder_sources`, `s3_sources`, `database_sources`, `iceberg_sources`,
`delta_sources`, `connections`, `labelling`, `prompt_versions`, `fine_tuning`, `full_fine_tuning`, `dpo`, `grpo`,
`deployments`, `base_model_deployments`, `feedback`, `live_scoring`, `reference_models`, `upstream_routes`,
`retrieval`, `rebase`, `playground`, `api_keys`, `exports`, `single_sign_on`, `proxy_sign_in`, `s3_storage`,
`postgres`, `opentelemetry`, `prometheus`, `siem` and `external_keys` (Vault, an HSM or AWS KMS holding the master
key). Each is listed when this install has at least one, such as a deployed model or a reference model; a feature
never carries a name, a count or a setting.

An example:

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

## What's never sent

Prompts, answers, data, the names of models, datasets, machines or people, host names, addresses and keys.

## Where you see it

- `minibrain serve` prints one line at every start while they are on, with how to turn them off.
- The setup page, where the first admin account is created, says so at its foot.
- **Settings › Observability › Usage statistics** has the switch and **What is sent**: **Show what is sent** opens the
  last send, when it went, where to and whether it arrived, with its payload in full and a button to copy it.
  **Settings › Network › Destinations** lists the destination and whether the network policy allows it.
- The coordinator keeps the install id, the time of the last send and the last payload in `usage.json` in its home folder.

## Turn them off

Any one of these turns them off:

```sh
MINIBRAIN_TELEMETRY=0 minibrain serve
```

```yaml title="minibrain.yaml"
telemetry: false
```

- The switch in Settings › Observability. It is a policy (`usage_statistics`), so `MINIBRAIN_TELEMETRY`, `telemetry:`
  in `minibrain.yaml`, `policy.usage_statistics` or `MINIBRAIN_POLICY_USAGE_STATISTICS` lock it, and every change
  is in the audit log.
- `MINIBRAIN_OFFLINE=1` or the Offline network policy ([Air-gapped installs](../install/air-gapped.md)).
- Under the Allowlist network policy they are sent only when `getminibrain.com` is on the list.
