---
title: Kubernetes
description: Install minibrain on Kubernetes with its Helm chart, with the coordinator on SQLite or Postgres, gateways behind an Ingress and a GPU worker StatefulSet per pool.
sidebar:
  order: 15
---

The Helm chart in [`deploy/helm/minibrain`](../../deploy/helm/minibrain) runs minibrain's roles as Kubernetes
workloads, from the same image and tag as the [Compose layout](compose.md#coordinator-gateway-and-worker). It passes
`helm lint`, `helm template` and kubeconform for its default, Postgres and air-gapped values, and has not been
installed on a cluster with GPUs yet.

| Workload | Runs | Scale with |
|---|---|---|
| StatefulSet `minibrain-coordinator` | `minibrain coordinator`: the UI, `/api` and the jobs that need no GPU, reaching models through the gateways' Service, each pod with its own volume | `coordinator.replicas`: 1 on SQLite, more on Postgres with a bucket |
| Deployment `minibrain-gateway` | `minibrain gateway`, behind the Service `minibrain-gateway` and an optional Ingress | `gateway.replicas`, or your own autoscaler |
| StatefulSet `minibrain-worker-<pool>`, one per pool | `minibrain worker --pool <pool>` with its GPUs. Each pod is one machine of the pool and starts one engine per model deployed there | The pool's `replicas` |
| Secret `minibrain-tokens` | The gateway, worker and scrape tokens, made on the first install and kept on upgrades and uninstall | |

The names are for the release name `minibrain`; another release name goes in front, such as `ml-minibrain-coordinator`.
minibrain does not create pods itself: you scale with `replicas` or your own tooling.

## Before you start

- Kubernetes 1.27 or later, and Helm 3 or 4 (checked with 3.22 and 4.3).
- GPU nodes with the NVIDIA device plugin or GPU Operator, so pods can request `nvidia.com/gpu`, and a driver that
  supports CUDA 13.2 ([Requirements](requirements.md)).
- A StorageClass for persistent volumes; the chart uses the default one unless you name another.
- For more than one coordinator: Postgres and an S3-compatible bucket.
- The chart comes with the repository: `git clone --depth 1 https://github.com/getminibrain/minibrain.git`.

## Install

Keep your settings in a values file of your own, such as `my-values.yaml`, and pass it to every `helm` command. With
the defaults:

```sh
helm install minibrain ./minibrain/deploy/helm/minibrain --namespace minibrain --create-namespace
kubectl -n minibrain rollout status statefulset/minibrain-coordinator
kubectl -n minibrain exec minibrain-coordinator-0 -- minibrain admin setup-link --url http://127.0.0.1:8000
kubectl -n minibrain port-forward service/minibrain-coordinator 8000:8000
```

`port-forward` keeps running and makes the UI reachable at http://127.0.0.1:8000 until you stop it.

1. Open the setup link to create the admin account ([First admin](first-admin.md)). To create it from a Secret
   instead, set `admin.email` and `admin.existingSecret`, a Secret whose key `password` holds the password.
2. The worker pod `minibrain-worker-gpu-0` asks to join the pool `gpu`. Find its code with
   `kubectl -n minibrain logs minibrain-worker-gpu-0 | grep Code`.
3. Open **Infrastructure** › **Machines** › **Waiting for approval**, check the code and click **Approve**. The
   approval is kept on the pod's volume.
4. Deploy a model to the pool `gpu` and call it through the gateways: inside the cluster at
   `http://minibrain-gateway.minibrain:8100/v1`, or through the Ingress below.

The coordinator's pod runs no worker, so the `local` pool serves nothing: **Automatic** places models on your GPU pools,
and the Deploy dialog says why `local` is not offered.

## Values

| Value | Default | For |
|---|---|---|
| `image.registry`, `image.repository`, `image.tag` | `ghcr.io`, `getminibrain/minibrain`, the chart's release with `-cuda` | The image of every pod |
| `image.digest`, `image.variant` | empty, `cuda` | A digest to pin the image further; `cpu` for the CPU tag |
| `imagePullSecrets` | none | Credentials for a private registry |
| `coordinator.replicas` | `1` | More than one needs `database` and a bucket |
| `coordinator.persistence` | 100 GiB, ReadWriteOnce | The coordinator's home folder (`MINIBRAIN_HOME`), one volume per coordinator |
| `coordinator.models.existingClaim` | empty | A volume of model weights, mounted read-only at `/models` |
| `gateway.replicas` | `2` | Gateways; a PodDisruptionBudget keeps all but one up during node drains |
| `gateway.concurrency` | empty: 64 | `MINIBRAIN_GATEWAY_CONCURRENCY`, calls each gateway answers at once |
| `pools`, `poolDefaults` | one pool, `gpu` | The worker StatefulSets ([below](#pools)) |
| `database.url` or `database.existingSecret` | empty: SQLite on the coordinator's volume | `MINIBRAIN_DATABASE_URL`, from a Secret whose key is `database.existingSecretKey` (`url`) |
| `storage.s3` | off | Artifacts in a bucket ([below](#several-coordinators-on-postgres)) |
| `masterKey.existingSecret` | empty: the coordinator makes its own key file | A Secret with the master key file, for several coordinators |
| `config` | empty | `minibrain.yaml` for the coordinator and the gateways, mounted from a ConfigMap ([Configuration](configuration.md)) |
| `offline` | `false` | `MINIBRAIN_OFFLINE`, `HF_HUB_OFFLINE` and `HF_DATASETS_OFFLINE` on the coordinator and the workers |
| `tokens.existingSecret` | empty: the chart makes `minibrain-tokens` | Your own Secret with the keys `gateway-token`, `worker-token` and `metrics-token` |
| `coordinator.ingress`, `gateway.ingress` | off | Ingresses for the coordinator (path `/`) and the gateways (path `/v1`) |
| `metrics` | off | `/metrics`, ServiceMonitors and the alert rules ([below](#metrics-and-alerts)) |

Every pod runs as uid 1000 with no privileges, mounts no service account token and gets no Service environment
variables. `coordinator`, `gateway` and each pool also take `resources`, `nodeSelector`, `tolerations`, `affinity`,
`podAnnotations` and `extraEnv`. The chart refuses to render a setting that cannot work, such as two coordinators on SQLite
or a pool named `local`.

## Pools

Each entry in `pools` is one StatefulSet of workers, laid over `poolDefaults`:

```yaml title="my-values.yaml"
pools:
  - name: gpu-a10
    replicas: 2
    gpus: 1
    nodeSelector:
      nvidia.com/gpu.product: NVIDIA-A10G
  - name: gpu-h100
    replicas: 1
    gpus: 2
    joinTokenSecret: minibrain-join-gpu-h100
    persistence:
      size: 500Gi
```

| Key | Default | For |
|---|---|---|
| `name` | | The pool: up to 63 lowercase letters, digits, dots, dashes or underscores, not `local` |
| `replicas` | `1` | Machines in the pool, one pod each |
| `gpus`, `gpuResource` | `1`, `nvidia.com/gpu` | GPUs each pod requests; `0` for a CPU pool |
| `nodeSelector`, `tolerations`, `affinity` | Tolerates the `nvidia.com/gpu` taint | The nodes the pool runs on |
| `joinTokenSecret`, `joinTokenSecretKey` | empty, `token` | A Secret with the pool's join token. Without it, each pod waits for approval |
| `noServe` | `false` | `--no-serve`: jobs only, no engines |
| `persistence` | 200 GiB, ReadWriteOnce | Each pod's home folder: its approval and working copies of models |
| `shmSize` | `8Gi` | Shared memory at `/dev/shm`, for PyTorch data loading |
| `extraArgs` | none | More `minibrain worker` options ([CLI](../reference/cli.md#minibrain-worker)) |

- A pod's machine name is its pod name, such as `minibrain-worker-gpu-a10-0`, and its volume stays with it, so a
  restarted pod keeps its name, its approval and its model copies.
- Workers start with `--advertise` set to their pod IP. The gateways reach the engines on it, on a port from 8300 to
  8399 per engine; workers reach the coordinator through the Service `minibrain-coordinator`.
- One engine or job takes one whole GPU, so a pod with `gpus: 2` runs two models, or a model and a training run, side by side
  ([Engines and jobs on one machine](gpus.md#engines-and-jobs-on-one-machine)).
- To shrink a pool, drain the machines with the highest numbers first: a StatefulSet removes pods from the highest
  ordinal down. Then remove them under **Infrastructure** › **Machines** ([Drain and remove a machine](machine-health.md#drain-and-remove-a-machine)).

### Join with a token

Make the pool's token under **Infrastructure** › **Machines** › **Add machine**, then put it in the Secret the pool
names:

```sh
kubectl -n minibrain create secret generic minibrain-join-gpu-h100 --from-literal=token=mbj_…
kubectl -n minibrain rollout restart statefulset/minibrain-worker-gpu-h100
```

The Secret is optional for the pod: until it exists, the pod asks for approval instead. After **Rotate join token**,
update the Secret and restart the pool ([Join tokens](machines.md#join-tokens)).

## Several coordinators on Postgres

[`values-postgres.yaml`](../../deploy/helm/minibrain/values-postgres.yaml) runs two coordinators on Postgres with artifacts
in a bucket, three gateways, two pools, metrics, and one Ingress host for both. Copy it to `my-values.yaml`, change
its addresses and names to yours, and create its Secrets before you install:

```sh
kubectl -n minibrain create secret generic minibrain-database \
  --from-literal=url='postgresql+psycopg://minibrain:<password>@db.internal/minibrain'
openssl rand -base64 32 > master.key
kubectl -n minibrain create secret generic minibrain-master-key --from-file=master.key
kubectl -n minibrain create secret generic minibrain-s3 --from-literal=secret-key=<bucket secret key>
helm install minibrain ./minibrain/deploy/helm/minibrain -n minibrain -f my-values.yaml
```

- Every coordinator gets the same `MINIBRAIN_GATEWAY_TOKEN` and `MINIBRAIN_WORKER_TOKEN` from the tokens Secret, the same
  master key file through `MINIBRAIN_MASTER_KEY_FILE`, and the same bucket secret key through
  `MINIBRAIN_STORAGE_S3_SECRET` ([More than one coordinator](production.md#more-than-one-coordinator)).
- Keep a copy of `master.key` apart from the data. With Vault, an HSM or KMS, leave `masterKey` empty and set the
  provider ([Key providers](../security/key-providers.md)).
- `storage.s3` sets the bucket through `MINIBRAIN_STORAGE_*` variables, which lock **Settings** › **Storage** in the
  UI. Set it before the first base model is added ([Keep artifacts in the bucket](production.md#4-keep-artifacts-in-the-bucket)).
- With one coordinator, `helm upgrade` replaces it by itself. With several, the StatefulSet waits until you delete its pods,
  because two releases cannot share one database yet ([Upgrade](#upgrade)).

## Ingress and TLS

`coordinator.ingress` sends `/` to the coordinator and `gateway.ingress` sends `/v1` to the gateways. Give them one host, as the
Postgres example does, or two. Name the TLS Secret under `tls`, and your controller's settings under `annotations`.

- Sign-in needs HTTPS ([TLS](../security/network.md#tls)).
- Uploads to the coordinator stream with no size limit, and `/v1` bodies go up to 32 MiB: raise your controller's body limit and
  its read timeout above your longest answer.
- The coordinator sees the controller's address as the client of every request. To count sign-in attempts per person, read
  [Sign in through a reverse proxy](../security/accounts.md#sign-in-through-a-reverse-proxy) before you set
  `config.auth.proxy.addresses`.
- The chart has no NetworkPolicy. If you add one, let gateway pods reach worker pods on 8300 to 8399, gateway and worker
  pods reach the coordinator on 8000, and the coordinator reach gateway pods on 8100
  ([Network and ports](../security/network.md#trust-zones)).

## Air-gapped clusters

[`values-airgapped.yaml`](../../deploy/helm/minibrain/values-airgapped.yaml) pulls the image from a private
registry, turns off every outbound call and mounts a volume of model weights at `/models`:

1. Carry the image across with its signatures and load it into your registry
   ([Verify without network access](air-gapped.md#verify-without-network-access)).
2. Create the pull Secret `registry-internal` and a volume claim `minibrain-models` holding the weights
   ([Carry model weights](air-gapped.md#carry-model-weights)).
3. Install with `-f values-airgapped.yaml`, after setting `image.registry`, `image.repository` and `image.tag` to
   yours.
4. Add each model under **Add model** › **Change** › **Your imports** › **Server folder**, such as
   `/models/Qwen3-0.6B`.

The image carries the DuckDB extensions, so database and lakehouse sources need no download.

## Metrics and alerts

| Value | Does |
|---|---|
| `metrics.enabled` | Turns on `/metrics` on the coordinator and the gateways with the token in `minibrain-tokens` |
| `metrics.serviceMonitor.enabled` | Two ServiceMonitors, which scrape with that token as the jobs `minibrain` and `minibrain-gateways` |
| `metrics.prometheusRule.enabled` | A PrometheusRule with minibrain's [alert rules](../observability/alerts.md) |
| `metrics.serviceMonitor.labels`, `metrics.prometheusRule.labels` | Labels your Prometheus selects them by |

ServiceMonitors and PrometheusRules need the Prometheus Operator. Without it, scrape the coordinator and the gateways yourself
with the token from `kubectl -n minibrain get secret minibrain-tokens -o jsonpath='{.data.metrics-token}' | base64 -d`
([Metrics](../observability/metrics.md)).

## Upgrade

The chart's release sets the image tag. Check out the new release's chart, back up ([Upgrades](upgrades.md)), then:

```sh
helm upgrade minibrain ./minibrain/deploy/helm/minibrain -n minibrain -f my-values.yaml
kubectl -n minibrain delete pod -l app.kubernetes.io/component=coordinator
```

The second line is for several coordinators only: they stop together, and the StatefulSet starts them again one at a time,
each once the one before answers `/readyz`. Gateways roll one at a time with none missing, and each worker pod restarts
on the new image.

- Gateways keep their last configuration in an `emptyDir`: one that moves to another node while the coordinator is down has none
  until the coordinator is back.
- `helm uninstall` keeps the volumes and the tokens Secret. Delete them yourself to start over.
