---
title: Alerts
description: Prometheus alert rules for the coordinator, its own machine, gateways, live models, errors, latency, disks, machines, the job queue and the audit chain, with a runbook for each.
sidebar:
  order: 4
---

minibrain ships Prometheus alert rules in
[`deploy/prometheus/minibrain-alerts.yaml`](../../deploy/prometheus/minibrain-alerts.yaml), and the
[Kubernetes chart](../install/kubernetes.md#metrics-and-alerts) installs the same rules as a `PrometheusRule`. Each
alert links to its section on this page, with what it means, how to check and what to do.

## Load the rules

1. Turn on `/metrics` on the coordinator and on every standalone gateway, and scrape them as the jobs `minibrain` and
   `minibrain-gateways` ([Scrape it with Prometheus](metrics.md#scrape-it-with-prometheus)). The rules find the coordinator and
   the gateways by these job names.
2. Put the file next to `prometheus.yml`, name it under `rule_files`, check it and reload Prometheus:

   ```yaml title="prometheus.yml"
   rule_files:
     - minibrain-alerts.yaml
   ```

   ```sh
   promtool check rules minibrain-alerts.yaml
   ```

3. Route the alerts in Alertmanager by their `severity` label: `critical` or `warning`.

Next to the rules, [`minibrain-alerts.test.yaml`](../../deploy/prometheus/minibrain-alerts.test.yaml) holds a test
for each alert: `promtool test rules minibrain-alerts.test.yaml`. The rules and the tests were checked with
Prometheus 3.15.

## What fires

| Alert | Severity | Fires when |
|---|---|---|
| `MinibrainCoordinatorDown` | Critical; warning when other coordinators still answer | Prometheus reaches no coordinator, or one of several, for 3 minutes |
| `MinibrainGatewayDown` | Critical; warning when other gateways still answer | Prometheus reaches no standalone gateway, or one of several, for 3 minutes |
| `MinibrainModelWithoutReplica` | Critical | A live model has had no replica running for 10 minutes |
| `MinibrainHighErrorRate` | Warning | Over 5% of a model's `/v1` calls end in a 5xx for 5 minutes, with at least 10 calls in 5 minutes |
| `MinibrainHighLatency` | Warning | A model's p95 latency is over 30 seconds for 10 minutes, with at least 10 answered calls in 5 minutes |
| `MinibrainDiskNearlyFull` | Warning | A disk on the coordinator or on a joined machine has less free than the **Free disk below** setting (20 GB by default) for 15 minutes |
| `MinibrainCoordinatorBusy` | Warning | The coordinator's own machine has used 90% or more of its CPU or memory for 5 minutes |
| `MinibrainCoordinatorSlow` | Warning | The coordinator's GET `/api` requests took over a second at p95 for 5 minutes |
| `MinibrainMachineOffline` | Warning | A joined machine that is not drained has been offline for 5 minutes |
| `MinibrainJobQueueBacklog` | Warning | The oldest job that could run has waited over 30 minutes, for 10 minutes |
| `MinibrainAuditChainBroken` | Critical | The audit log's hash chain has a break nobody has acknowledged |

- Four alerts read `minibrain_problems`, which counts what **Home** › **Health** shows, so an alert and its Health line
  agree ([Health](../guides/monitoring.md#health)). `MinibrainCoordinatorBusy` and `MinibrainCoordinatorSlow` read the same gauges
  as the resource alert under the bell ([Resource alerts](../guides/monitoring.md#resource-alerts)). The others read
  `up`, the request counter, the latency histogram and the job queue gauge
  ([What is exported](metrics.md#what-is-exported)).
- Only the coordinator's own machine has these alerts: it serves the UI and the API. Machines in training and serving pools are
  meant to run near full, so there is no alert for their CPU or memory.
- The thresholds are in the file. To change them, edit your copy; with the chart, turn off
  `metrics.prometheusRule.enabled` and load your copy instead.
- With several coordinators, each reports the problem and job gauges, and the rules take the highest. Request rates and
  latency add up the coordinator and the gateways.

## MinibrainCoordinatorDown

**What it means.** Prometheus gets no answer from the coordinator's `/metrics`: critical when no coordinator answers, warning when one
of several coordinators is down. While no coordinator runs, the UI, `/api`, new jobs and deploys wait; standalone gateways and the
engines on other machines keep answering ([When the coordinator is down](../reference/how-serving-works.md#when-the-coordinator-is-down)).

**How to check.**

- `curl -s https://minibrain.example.com/healthz` returns `{"status":"ok"}` while the coordinator runs, and `/readyz` returns
  `{"status":"ready"}` while its database answers.
- Read the coordinator's log: the terminal that runs `minibrain serve`, `docker compose logs coordinator`, or
  `kubectl logs statefulset/<release>-minibrain-coordinator`. A coordinator that stops on start says why, such as a bad key in
  `minibrain.yaml` ([Install and start](../reference/troubleshooting.md#install-and-start)).
- A scrape refused with 401, 403 or 404 also reads as down: the scrape token or the allowed addresses changed, or
  `/metrics` is off on that coordinator ([Turn on /metrics](metrics.md#turn-on-metrics)).

**What to do.**

- Start the coordinator again. With Postgres, check that the database answers first: the coordinator does not listen until it has
  migrated it.
- If it stopped after an upgrade with a migration error, go back to the previous release and its backup
  ([Roll back](../install/upgrades.md#roll-back)).
- With several coordinators, start one and wait for `/readyz` before the others ([More than one coordinator](../install/production.md#more-than-one-coordinator)).

## MinibrainGatewayDown

**What it means.** Prometheus gets no answer from a standalone gateway's `/metrics`: critical when none answers, so
calls through the gateways' address fail; warning when one of several is down, and the load balancer should already
send calls to the others. Gateways inside `minibrain serve` count as the coordinator.

**How to check.**

- `curl -s http://<gateway>:8100/healthz` while it runs, and `/readyz`, which answers 503 `no config yet` until the
  gateway has a configuration from the coordinator.
- Read the gateway's log. It needs the coordinator's address (`--coordinator-url`) and the same `MINIBRAIN_GATEWAY_TOKEN` as the coordinator.
- Check that the load balancer's health check is `/readyz` on port 8100.

**What to do.**

- Start the gateway again. A gateway that restarts while the coordinator is down has no configuration until the coordinator is back,
  unless its home folder kept the last one.
- Fix the address or the token ([Start the gateways](../install/production.md#6-start-the-gateways)).
- Add gateways when they are busy: each answers up to 64 calls at once ([Busy and starting models](../api/overview.md#busy-and-starting-models)).

## MinibrainModelWithoutReplica

**What it means.** A model is live but no engine for it runs or starts in its pool, so calls to it get 503. Home
shows the same problem: "… is down: no machine is running it", or "… is waiting for a free port on gpu-01".

**How to check.**

- **Home** › **Health** names the model. Its page says where it runs, or that it waits for a machine.
- **Infrastructure** › **Machines**: does the model's pool have online machines, and is the pool used for serving
  (**Pool settings** › **Used for**)? A failed engine shows as its own problem, "The engine for … failed".
- On the pool's machines, the worker's log says why an engine did not start, such as a model that does not fit or a
  GPU that is in use ([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)).

**What to do.**

- Start or approve a machine in the pool ([Add machines](../install/machines.md)), or move the model to a pool that
  has room ([Move to another pool](../guides/deployments.md#move-to-another-pool)).
- For a failed engine, open the model and check its deployment and its base model's files
  ([Machine health](../install/machine-health.md#troubleshooting)).

## MinibrainHighErrorRate

**What it means.** Over 5% of `/v1` calls to one model ended in a server error over 5 minutes, counted across the coordinator and
the gateways. The rule waits for at least 10 calls in 5 minutes, so one failed call to a quiet model does not fire it.

**How to check.**

- **Monitoring** › **Overview** shows the model's error rate; **Monitoring** › **Requests**, filtered by the model and
  **Server error (5xx)**, lists the calls. Each row's detail has the response ID, which the JSON logs carry too
  ([Follow a request](logs.md#follow-a-request)).
- A 503 is a busy gateway (`overloaded`, with `Retry-After`), an engine still starting or fetching weights, or no
  engine serving the model ([Errors](../api/overview.md#errors)). A 500 is an error from the engine.

**What to do.**

- For busy gateways, add gateways or replicas ([Replicas](../guides/deployments.md#replicas)), or raise
  `MINIBRAIN_GATEWAY_CONCURRENCY` where the engines have room.
- For engines that fail or keep starting, check the machines in the model's pool
  ([Machine health](../install/machine-health.md#troubleshooting)).
- If a new version causes it, deploy the previous one ([Roll back](../guides/deployments.md#roll-back)).

## MinibrainHighLatency

**What it means.** The 95th percentile of a model's answered `/v1` calls took over 30 seconds for 10 minutes. A
streamed call counts until its last token, so a model that writes long answers is slow by this measure.

**How to check.**

- **Monitoring** › **Overview** shows p50 and p95 latency per model; **Monitoring** › **Requests** shows each call's
  latency and tokens. Long answers point at `max_tokens`; short answers that are slow point at the engine.
- **Infrastructure** › **Machines** shows the GPU load and memory of the machines in the model's pool.

**What to do.**

- Add replicas, or move the model to faster GPUs ([Deployments](../guides/deployments.md)).
- Have apps set `max_tokens` when they need short answers.
- For a model whose answers are long by design, raise the threshold in your copy of the rules.

## MinibrainDiskNearlyFull

**What it means.** A disk that the coordinator or a joined machine uses has less free than the **Free disk below** setting, 20 GB by default: the disk under the coordinator's home
folder, or the one under `MINIBRAIN_HOME` on a worker. Downloads, training checkpoints and dataset versions fail when
it fills.

**How to check.** **Home** › **Health** names the disk, such as "gpu-01's disk (/data) has only 6.2 GB free".
**Infrastructure** › **Storage** shows what uses the coordinator's disks and the disks on other machines.

**What to do.**

- Free space with **Infrastructure** › **Storage** › **Free up space**, or delete models you no longer use.
- Shorten job log retention under **Settings** › **Storage** › **Job logs**.
- Grow the volume, or keep artifacts in a bucket ([Keep artifacts in a bucket](../install/data-folder.md#keep-artifacts-in-a-bucket)).

## MinibrainCoordinatorBusy

**What it means.** The machine the coordinator runs on has used 90% or more of its CPU or memory for 5 minutes. The coordinator serves the
UI and the API, so pages load slowly and calls to `/api` wait. Calls to `/v1` through standalone gateways are not
affected, and neither are engines and jobs on other machines. Admins see the same thing under the bell: "minibrain is
short of resources: CPU 98% for 7 min on coordinator-01. The UI and API may be slow. Using it: training Fast Orchid v6."

**How to check.**

- The notification names the cause and what runs on the coordinator. **Infrastructure** › **Machines** › the coordinator's row shows its CPU and
  memory over the last hour, and the jobs and engines on it.
- `minibrain_coordinator_cpu_utilization_ratio` and `minibrain_coordinator_memory_utilization_ratio` show the trend.

**What to do.**

- Move training off the coordinator: join a machine to a pool used for training, and set the coordinator's pool to serving only
  ([Pool use](../guides/deployments.md#pool-use)).
- Move live models to a pool of their own ([Move to another pool](../guides/deployments.md#move-to-another-pool)).
- Give the coordinator more CPU or memory. To change when the bell speaks up, set **Settings** › **General** ›
  **Resource alerts**; the rule's thresholds are in your copy of the file.

## MinibrainCoordinatorSlow

**What it means.** Over the last 5 minutes, 5% of the coordinator's `GET /api` requests took more than a second before the coordinator
started to answer. The coordinator times its own requests in memory; streamed answers count until their first byte, and uploads,
`/v1` and `/metrics` do not count.

**How to check.**

- `minibrain_coordinator_api_duration_p95_seconds` shows the trend. A busy machine is the usual reason: check
  `MinibrainCoordinatorBusy` and the bell first.
- With Postgres, a slow or distant database slows every request; check its load and latency.

**What to do.**

- Free the coordinator's machine as for [MinibrainCoordinatorBusy](#minibraincoordinatorbusy).
- Move the database closer to the coordinator, or give it more resources.
- Add a coordinator behind the load balancer ([More than one coordinator](../install/production.md#more-than-one-coordinator)).

## MinibrainMachineOffline

**What it means.** A joined machine has not checked in with the coordinator for over 2 minutes, and the alert waits 5 more. Its
engines are out of routing and its jobs go back to the queue. A drained machine does not count.

**How to check.** **Infrastructure** › **Machines** shows it as **Offline** and for how long; its sheet says how to
fix it. On the machine, check that `minibrain worker` runs and reaches the coordinator
([Heartbeats and offline](../install/machine-health.md#heartbeats-and-offline)).

**What to do.**

- Start the worker again, or fix the network between the machine and the coordinator ([Network](../install/machines.md#network)).
- For a machine you took away for good, drain or remove it so it stops counting
  ([Drain and remove a machine](../install/machine-health.md#drain-and-remove-a-machine)).

## MinibrainJobQueueBacklog

**What it means.** A job that could start has waited over 30 minutes for a worker. Jobs wait when no online worker in
their pool takes that kind of job, when every GPU there is in use, or when the pool is used for serving only.

**How to check.**

- **Jobs**, filtered by status, shows what waits and in which pool; a queued job's page says why for each pool, such
  as "Pool gpu-01: needs 38 GB, 12 GB free (live model Fast Orchid v3 holds 24 GB)"
  ([Why a queued job waits](../guides/training.md#why-a-queued-job-waits)).
- **Infrastructure** › **Machines**: are the pool's machines online, and is the pool used for training
  ([Pool use](../guides/deployments.md#pool-use))?

**What to do.**

- Start or add machines in the pool, or let it take training under **Pool settings** › **Used for**.
- Cancel jobs nobody needs any more.
- Wait for running work to finish when the GPUs are busy: the job starts when a GPU frees up.

## MinibrainAuditChainBroken

**What it means.** A check of the audit log's hash chain found an event that was edited, deleted or inserted, and
nobody has acknowledged the break yet. Home shows "Audit log integrity broken at #…" to admins.

**How to check.** **Settings** › **Security** › **Audit integrity** lists it under **Breaks**, and
`minibrain audit verify` reports the first break from the command line
([Check the chain](../security/audit.md#check-the-chain)).

**What to do.**

- Treat it as a security incident: compare the events with your SIEM's copy or an earlier export to see what changed.
- Then choose **Acknowledge…** and write what you found and did. That clears the alert and keeps the break in the list
  ([When the chain breaks](../security/audit.md#when-the-chain-breaks)).
