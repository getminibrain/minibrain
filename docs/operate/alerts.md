---
title: Alerts
description: Prometheus alert rules for coordinators, gateways, models, disks, machines, jobs and the audit chain.
sidebar:
  order: 13
---

minibrain ships Prometheus alert rules in
[`deploy/prometheus/minibrain-alerts.yaml`](../../deploy/prometheus/minibrain-alerts.yaml); the
[Kubernetes chart](../install/kubernetes.md#metrics-and-alerts) installs the same rules as a `PrometheusRule`. Each
alert's `runbook_url` links to its section below.

:::note[At a glance]
- Eleven alerts, each with a section below: what it means, what to check and the fix.
- Load `minibrain-alerts.yaml` under `rule_files` and route by `severity`.
:::

## Load the rules

1. Turn on `/metrics` on the coordinator and every standalone gateway, and scrape them as the jobs `minibrain` and
   `minibrain-gateways` ([Scrape it with Prometheus](metrics.md#scrape-it-with-prometheus)). The rules find them by
   these job names.
2. Put the file next to `prometheus.yml`, add it under `rule_files`, check it and reload Prometheus:

   ```yaml title="prometheus.yml"
   rule_files:
     - minibrain-alerts.yaml
   ```

   ```sh
   promtool check rules minibrain-alerts.yaml
   ```

3. Route the alerts in Alertmanager by their `severity` label: `critical` or `warning`.

[`minibrain-alerts.test.yaml`](../../deploy/prometheus/minibrain-alerts.test.yaml) tests each alert:
`promtool test rules minibrain-alerts.test.yaml`. Both were checked with Prometheus 3.15.

## What fires

| Alert | Severity | Fires when |
|---|---|---|
| [`MinibrainCoordinatorDown`](#minibraincoordinatordown) | Critical; warning when other coordinators answer | No coordinator, or one of several, answers a scrape for 3 minutes |
| [`MinibrainGatewayDown`](#minibraingatewaydown) | Critical; warning when other gateways answer | No standalone gateway, or one of several, answers for 3 minutes |
| [`MinibrainModelWithoutReplica`](#minibrainmodelwithoutreplica) | Critical | A live model has had no replica running for 10 minutes |
| [`MinibrainHighErrorRate`](#minibrainhigherrorrate) | Warning | Over 5% of a model's `/v1` calls end in a 5xx for 5 minutes, with at least 10 calls in 5 minutes |
| [`MinibrainHighLatency`](#minibrainhighlatency) | Warning | A model's p95 latency is over 30 seconds for 10 minutes, with at least 10 answered calls in 5 minutes |
| [`MinibrainDiskNearlyFull`](#minibraindisknearlyfull) | Warning | A disk minibrain uses has less free than **Free disk below** (20 GB by default) for 15 minutes |
| [`MinibrainCoordinatorBusy`](#minibraincoordinatorbusy) | Warning | The coordinator's machine has used 90% or more of its CPU or memory for 5 minutes |
| [`MinibrainCoordinatorSlow`](#minibraincoordinatorslow) | Warning | The coordinator's `GET /api` p95 is over 1 second for 5 minutes |
| [`MinibrainMachineOffline`](#minibrainmachineoffline) | Warning | A joined machine that is not drained has been offline for 5 minutes |
| [`MinibrainJobQueueBacklog`](#minibrainjobqueuebacklog) | Warning | The oldest job that could run has waited over 30 minutes, for 10 minutes |
| [`MinibrainAuditChainBroken`](#minibrainauditchainbroken) | Critical | The audit chain has a break nobody has acknowledged |

- Four alerts read `minibrain_problems`, so they agree with **Home › Health**
  ([Health](../build/monitoring.md#health)). The two coordinator alerts read the gauges the bell's
  [resource alert](../build/monitoring.md#resource-alerts) reads. The rest read `up`, the request counter, the
  latency histogram and the job queue gauge ([What is exported](metrics.md#what-is-exported)).
- Only the coordinator's machine has CPU and memory alerts: it serves the UI and the API. Training and serving machines
  are meant to run near full.
- To change a threshold, edit your copy of the file; with the chart, set `metrics.prometheusRule.enabled: false` and
  load your copy.
- With several coordinators, the rules take the highest problem and job gauges. Request rates and latency add up all
  scraped processes.
- The rules keep each `namespace` label apart, so several installs scraped by one Prometheus, such as one Helm release
  per namespace, alert on their own. Without a `namespace` label, everything counts as one install.

## MinibrainCoordinatorDown

Prometheus gets no answer from a coordinator's `/metrics`. With none running, the UI, `/api`, new jobs and deploys
wait; standalone gateways and engines on other machines keep answering
([When the coordinator is down](../reference/how-serving-works.md#when-the-coordinator-is-down)).

**Check:**

- `curl -s https://minibrain.example.com/healthz` returns `{"status":"ok"}` while the coordinator runs; `/readyz`
  returns `{"status":"ready"}` while its database answers.
- The coordinator's log: the `minibrain serve` terminal, `docker compose logs coordinator`, or
  `kubectl logs statefulset/<release>-minibrain-coordinator`. One that stops at start says why
  ([Install and start](troubleshooting.md#install-and-start)).
- A scrape refused with 401, 403 or 404 reads as down too: the token or addresses changed, or `/metrics` is off
  ([Turn on /metrics](metrics.md#turn-on-metrics)).

**Fix:**

- Start the coordinator. With Postgres, check the database first: the coordinator listens only after migrating it.
- A migration error after an upgrade: go back to the previous release and its backup
  ([Roll back](../install/upgrades.md#roll-back)).
- With several coordinators, start one and wait for `/readyz` before the others
  ([More than one coordinator](../install/production.md#more-than-one-coordinator)).

## MinibrainGatewayDown

Prometheus gets no answer from a standalone gateway's `/metrics`. Critical: calls through the gateways' address fail.
Warning: the load balancer should already send calls to the others. The gateway inside `minibrain serve` counts as the
coordinator.

**Check:**

- `curl -s http://<gateway>:8100/healthz`, and `/readyz`, which answers 503 `no config yet` until the gateway has its
  configuration.
- The gateway's log. It needs `--coordinator-url` and the coordinator's `MINIBRAIN_GATEWAY_TOKEN`.
- The load balancer's health check is `/readyz` on port 8100.

**Fix:**

- Start the gateway. One that restarts while the coordinator is down has no configuration until the coordinator is
  back, unless its home folder kept the last one.
- Fix the address or the token ([Start the gateways](../install/production.md#6-start-the-gateways)).
- Busy gateways: add more. Each answers up to 64 calls at once
  ([Busy and starting models](../api/overview.md#busy-and-starting-models)).

## MinibrainModelWithoutReplica

A model is live but no engine for it runs or starts in its pool, so its calls get 503. Home shows "… is down: no
machine is running it" or "… is waiting for a free port on gpu-01". An On demand model that placement unloaded does
not count: it reads **Unloaded · loads on the next request** and loads on its next call
([GPU classes](../build/gpu-classes.md#when-an-on-demand-model-loads)).

**Check:**

- **Home › Health** names the model; its page says where it runs or what it waits for.
- **Infrastructure › Machines**: does the pool have online machines, and is it used for serving
  (**Pool settings › Used for**)? A failed engine is its own problem: "The engine for … failed".
- The worker's log on the pool's machines says why an engine did not start, such as a model that does not fit or a GPU
  in use ([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)).

**Fix:**

- Start or approve a machine in the pool ([Add machines](../install/machines.md)), or move the model to a pool with
  room ([Move to another pool](../build/deployments.md#move-to-another-pool)).
- A failed engine: check the deployment and the base model's files
  ([Machine health](../install/machine-health.md#troubleshooting)).

## MinibrainHighErrorRate

Over 5% of one model's `/v1` calls ended in a 5xx over 5 minutes. The rule waits for at least 10 calls, so one failure
on a quiet model does not fire it.

**Check:**

- **Monitoring › Overview** shows the error rate; **Monitoring › Requests**, filtered by the model and **Server error
  (5xx)**, lists the calls with their response IDs, which JSON logs carry too
  ([Follow a request](logs.md#follow-a-request)).
- A 503 is a busy gateway (`overloaded`), an engine still starting, no engine for the model, or an On demand model
  that did not load within **Wait for a model to load** (`model_load_timeout`) ([Errors](../api/overview.md#errors)).
  A 500 is an engine error.

**Fix:**

- Busy gateways: add gateways or replicas ([Replicas](../build/deployments.md#replicas)), or raise
  `MINIBRAIN_GATEWAY_CONCURRENCY` where engines have room.
- Engines that fail or keep starting: check the pool's machines
  ([Machine health](../install/machine-health.md#troubleshooting)).
- A new version causes it: deploy the previous one ([Roll back](../build/deployments.md#roll-back)).

## MinibrainHighLatency

A model's p95 for answered `/v1` calls is over 30 seconds for 10 minutes. A streamed call counts until its last token,
so a model that writes long answers is slow by this measure.

**Check:**

- **Monitoring › Overview** shows p50 and p95 per model; **Monitoring › Requests** shows each call's latency and
  tokens. Long answers point at `max_tokens`; slow short answers point at the engine. A call to an unloaded On demand
  model waits for its load, which **Loads on request** on the model's **Monitoring** tab times.
- **Infrastructure › Machines** shows GPU load and memory in the model's pool.

**Fix:**

- Add replicas, move the model to faster GPUs, or deploy an On demand model Always on or Fixed so it never waits to
  load ([Deployments](../build/deployments.md), [GPU classes](../build/gpu-classes.md)).
- Have apps set `max_tokens` when they need short answers.
- For a model whose answers are long by design, raise the threshold in your copy of the rules.

## MinibrainDiskNearlyFull

A disk the coordinator or a joined machine uses has less free than **Free disk below**, 20 GB by default: the disk
under the coordinator's home folder, or under `MINIBRAIN_HOME` on a worker. Downloads, training checkpoints and dataset
versions fail when it fills.

**Check:** **Home › Health** names the disk, such as "gpu-01's disk (/data) has only 6.2 GB free".
**Infrastructure › Storage** shows what uses each disk.

**Fix:**

- **Infrastructure › Storage › Free up space**, or delete models you no longer use.
- Shorten **Settings › Storage › Job logs** retention.
- Grow the volume, or keep artifacts in a bucket
  ([Keep artifacts in a bucket](../install/data-folder.md#keep-artifacts-in-a-bucket)).

## MinibrainCoordinatorBusy

The coordinator's machine has used 90% or more of its CPU or memory for 5 minutes, so the UI and `/api` are slow. `/v1`
through standalone gateways, and engines and jobs on other machines, are not affected. Admins see the same under the
bell: "minibrain is short of resources: CPU 98% for 7 min on coordinator-01. The UI and API may be slow. Using it:
training Fast Orchid v6."

**Check:**

- The notification names the cause and what runs on the coordinator. The coordinator's sheet, under
  **Infrastructure › Machines**, shows its CPU and memory over the last hour, and its jobs and engines.
- `minibrain_coordinator_cpu_utilization_ratio` and `minibrain_coordinator_memory_utilization_ratio` show the trend.

**Fix:**

- Move training off the coordinator: join a machine to a training pool and set the coordinator's pool to serving only
  ([Pool use](../build/deployments.md#pool-use)).
- Move live models to a pool of their own ([Move to another pool](../build/deployments.md#move-to-another-pool)).
- Give the coordinator more CPU or memory. **Settings › Compute › Resource alerts** sets when the bell speaks up.

## MinibrainCoordinatorSlow

Over 5 minutes, 5% of the coordinator's `GET /api` requests took more than 1 second to start answering. The coordinator
times its own requests in memory; uploads, `/v1` and `/metrics` do not count.

**Check:**

- `minibrain_coordinator_api_duration_p95_seconds` shows the trend. A busy machine is the usual cause: check
  `MinibrainCoordinatorBusy` first.
- With Postgres, a slow or distant database slows every request.

**Fix:**

- Free the coordinator's machine as for [MinibrainCoordinatorBusy](#minibraincoordinatorbusy).
- Move the database closer, or give it more resources.
- Add a coordinator behind the load balancer
  ([More than one coordinator](../install/production.md#more-than-one-coordinator)).

## MinibrainMachineOffline

A joined machine has not checked in for over 2 minutes, and the alert waits 5 more. Its engines are out of routing and
its jobs go back to the queue. Drained machines do not count.

**Check:** **Infrastructure › Machines** shows it as **Offline** and for how long; its sheet says how to fix it. On the
machine, check that `minibrain worker` runs and reaches the coordinator
([Heartbeats and offline](../install/machine-health.md#heartbeats-and-offline)).

**Fix:**

- Start the worker, or fix the network to the coordinator ([Network](../install/machines.md#network)).
- A machine gone for good: drain or remove it
  ([Drain and remove a machine](../install/machine-health.md#drain-and-remove-a-machine)).

## MinibrainJobQueueBacklog

A job that could start has waited over 30 minutes for a worker: no online worker in its pool takes that kind, every GPU
there is in use, or the pool serves only.

**Check:**

- **Jobs** shows what waits and where. A queued job's page says why per pool, such as "Pool gpu-01: needs 38 GB, 12 GB
  free (live model Fast Orchid v3 holds 24 GB)"
  ([Why a queued job waits](../build/training.md#why-a-queued-job-waits)).
- **Infrastructure › Machines**: are the pool's machines online, and is the pool used for training
  ([Pool use](../build/deployments.md#pool-use))?

**Fix:**

- Start or add machines in the pool, or let it take training under **Pool settings › Used for**.
- Cancel jobs nobody needs.
- When the GPUs are busy, the job starts when one frees up.

## MinibrainAuditChainBroken

A check of the audit chain found an edited, deleted or inserted event, and nobody has acknowledged the break. Home
shows "Audit log integrity broken at #…" to Admins.

**Check:** **Settings › Audit log › Audit integrity** lists it under **Breaks**; `minibrain audit verify` reports the
first break ([Check the chain](audit.md#check-the-chain)).

**Fix:**

1. Treat it as a security incident: compare the events with your SIEM's copy or an earlier export.
2. Click **Acknowledge…** and write what you found and did. The alert clears and the break stays in the list
   ([When the chain breaks](audit.md#when-the-chain-breaks)).
