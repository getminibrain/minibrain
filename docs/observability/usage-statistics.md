---
title: Usage statistics
description: The anonymous counts minibrain sends to help improve it, and how to turn them off.
sidebar:
  order: 5
---

minibrain sends anonymous usage counts so we can see which features people use and where they get stuck. They are on
by default, the only thing minibrain sends to us, and one setting turns them off.

## What's sent

At most once a day, over HTTPS:

- A random install id made on first start, tied to nothing else.
- The minibrain version, the operating system, and the engines and accelerators in use.
- How many models, versions, datasets, machines and requests there are, in ranges rather than exact numbers.
- Which features were used.

## What's never sent

Prompts, answers, data, the names of models, datasets, machines or people, addresses and keys.

The server that receives the counts sees the address they come from and does not store it. The
[privacy notice](https://getminibrain.com/privacy#software) covers what we do with them.

## Where you see it

- `minibrain serve` prints one line at every start while they are on, with how to turn them off.
- The sign-in page says so at its foot.
- Settings › This install shows the last payload sent, in full, and the destination under Network.

A send that fails is dropped. It never retries in a loop and never delays a start or a request.

## Turn them off

Any one of these turns them off:

```sh
MINIBRAIN_TELEMETRY=0 minibrain serve
```

```yaml title="minibrain.yaml"
telemetry: false
```

- The switch in Settings › This install, a policy, so a config file can lock it.
- `MINIBRAIN_OFFLINE=1` or the Offline network policy ([Air-gapped installs](../install/air-gapped.md)). Under the
  Allowlist policy they are sent only when our host is on the list.
