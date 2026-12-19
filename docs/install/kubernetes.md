---
title: Kubernetes
description: Install minibrain on Kubernetes with its Helm chart, with gateways behind an Ingress and GPU workers by pool.
sidebar:
  order: 6
---

The Helm chart in [`deploy/helm/minibrain`](../../deploy/helm/minibrain) runs minibrain's roles as Kubernetes
workloads, from the same image as the [Compose layout](compose.md#coordinator-gateway-and-worker).

:::note[At a glance]
- `helm install`, open the setup link, then approve the worker pod.
- The defaults are one coordinator on SQLite, two gateways and one pool, `gpu`.
:::

Needs: Kubernetes 1.27 or later and Helm 3 or later; GPU nodes with the NVIDIA device plugin or GPU Operator and a
driver that supports CUDA 13.2; a default StorageClass, or one you name. Several coordinators also need Postgres and an
S3-compatible bucket.

## Install

The chart comes with the repository. Keep your settings in a values file, such as `my-values.yaml`, and pass it to
every `helm` command; this install uses the defaults:

```sh
git clone --depth 1 https://github.com/getminibrain/minibrain.git
helm install minibrain ./minibrain/deploy/helm/minibrain --namespace minibrain --create-namespace
kubectl -n minibrain rollout status statefulset/minibrain-coordinator
kubectl -n minibrain exec minibrain-coordinator-0 -- minibrain admin setup-link --url http://127.0.0.1:8000
kubectl -n minibrain port-forward service/minibrain-coordinator 8000:8000
```

1. Open the setup link to create the admin account; `port-forward` serves the UI at http://127.0.0.1:8000 until you
   stop it. To create the admin from a Secret instead, set `admin.email` and `admin.existingSecret`, a Secret whose
   key `password` holds the password ([First admin](first-admin.md)).
2. The worker pod `minibrain-worker-gpu-0` asks to join the pool `gpu`. Find its code with
   `kubectl -n minibrain logs minibrain-worker-gpu-0 | grep Code`.
3. Open **Infrastructure › Machines › Waiting for approval**, check the code and click **Approve**.

The worker shows online in the pool `gpu`. Deploy a model there and call it through the gateways at
`http://minibrain-gateway.minibrain:8100/v1` inside the cluster, or through the [Ingress](#ingress-and-tls).

| Workload | Runs | Scale with |
|---|---|---|
| StatefulSet `minibrain-coordinator` | `minibrain coordinator`: the UI, `/api` and the jobs that need no GPU, one volume per pod | `coordinator.replicas`: 1 on SQLite, more on Postgres with a bucket |
| Deployment `minibrain-gateway` | `minibrain gateway`, behind the Service `minibrain-gateway` | `gateway.replicas`, or your own autoscaler |
| StatefulSet `minibrain-worker-<pool>` | `minibrain worker --pool <pool>`: each pod is one machine of the pool, with one engine per model deployed there | The pool's `replicas` |
| Secret `minibrain-tokens` | The gateway, worker and metrics tokens, made on the first install and kept on upgrade and uninstall | |

- The names are for the release name `minibrain`; another goes in front, such as `ml-minibrain-coordinator`.
- The coordinator runs no worker, so the `local` pool serves nothing: **Automatic** places models on your GPU pools.
- minibrain creates no pods itself: scale with `replicas` or your own tooling.

## Values

| Value | Default | Does |
|---|---|---|
| `image.registry`, `image.repository`, `image.tag` | `ghcr.io`, `getminibrain/minibrain`, the chart's release with `-cuda` | The image of every pod |
| `image.digest`, `image.variant` | empty, `cuda` | A digest that pins the image; `cpu` for the CPU tag |
| `imagePullSecrets` | none | Credentials for a private registry |
| `coordinator.replicas` | `1` | More than one needs `database`, a bucket and one master key: `masterKey.existingSecret`, or `config.policy.encryption` set to `vault`, `hsm` or `kms` |
| `coordinator.persistence` | 100 GiB, ReadWriteOnce | The coordinator's home folder, one volume per pod |
| `coordinator.models.existingClaim` | empty | A volume of model weights, read-only at `/models` |
| `gateway.replicas` | `2` | Gateways; a PodDisruptionBudget keeps all but one up during node drains |
| `gateway.concurrency` | empty: 64 | `MINIBRAIN_GATEWAY_CONCURRENCY`, the calls each gateway answers at once |
| `pools`, `poolDefaults` | one pool, `gpu` | The worker StatefulSets ([Pools](#pools)) |
| `database.url`, `database.existingSecret` | empty: SQLite on the coordinator's volume | `MINIBRAIN_DATABASE_URL`, or a Secret holding it under the key `database.existingSecretKey` (`url`) |
| `storage.s3` | off | Artifacts in a bucket ([Several coordinators](#several-coordinators-on-postgres)) |
| `masterKey.existingSecret` | empty: the coordinator makes its own key file | A Secret with the master key file, for several coordinators |
| `config` | empty | `minibrain.yaml` for the coordinator and the gateways, from a ConfigMap ([Configuration](configuration.md)) |
| `offline` | `false` | `MINIBRAIN_OFFLINE`, `HF_HUB_OFFLINE` and `HF_DATASETS_OFFLINE` on the coordinator and the workers |
| `tokens.existingSecret` | empty: the chart makes `minibrain-tokens` | Your own Secret with the keys `gateway-token`, `worker-token` and `metrics-token`. Set it when Argo CD or `helm template` renders the chart: they cannot read the Secret the chart made, so each render would make new tokens |
| `coordinator.ingress`, `gateway.ingress` | off | Ingresses for the coordinator (path `/`) and the gateways (path `/v1`) |
| `coordinator.ingress.trustedProxies` | empty | The addresses the ingress controller connects from, as CIDRs: `MINIBRAIN_TRUSTED_PROXIES` on the coordinator ([Ingress and TLS](#ingress-and-tls)) |
| `metrics` | off | `/metrics`, ServiceMonitors and alert rules ([Metrics and alerts](#metrics-and-alerts)) |
| `tmp.medium`, `tmp.sizeLimit` | empty: node disk, no limit | The `emptyDir` at `/tmp` in every pod; `Memory` keeps it in RAM. Uploads to the coordinator pass through it |
| `networkPolicy` | off | NetworkPolicies that allow only the flows minibrain needs ([Network policy](#network-policy)) |

`coordinator`, `gateway` and each pool also take `resources`, `nodeSelector`, `tolerations`, `affinity`,
`podAnnotations` and `extraEnv`. `resources` is empty by default, since what a pod needs depends on its models: set
requests and limits for production, as `values-postgres.yaml` does. Traffic between the chart's pods is plain HTTP
inside the cluster, with tokens on every call; use a service mesh with mutual TLS where the pod network is not
trusted. Every pod runs as uid 1000 without privileges, a service account token or Service
environment variables. The chart refuses to render a setting that cannot work, such as two coordinators on SQLite or
a pool named `local`.

Every container's root file system is read-only. A pod writes only to its volume at `/data` and to an `emptyDir` at
`/tmp`:

- `HOME` is `/data/home`, so the caches of Python libraries, PyTorch, Triton and CUDA land on the pod's volume, and a
  worker keeps its compiled kernels across restarts. Hugging Face downloads go to `/data/huggingface`.
- Python writes no bytecode files (`PYTHONDONTWRITEBYTECODE=1`); the image ships them compiled.
- Engines and jobs start with the same `HOME` and `/tmp`. An SGLang or vLLM environment you mount for
  `MINIBRAIN_SGLANG_PYTHON` or `MINIBRAIN_VLLM_PYTHON` can be read-only.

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

| Key | Default | Does |
|---|---|---|
| `name` | required | The pool: up to 63 lowercase letters, digits, dots, dashes or underscores, starting and ending with a letter or digit, not `local`; two pools must not differ only in those marks, such as `a_b` and `a.b` |
| `replicas` | `1` | Machines in the pool, one pod each |
| `gpus`, `gpuResource` | `1`, `nvidia.com/gpu` | GPUs per pod; `0` for a CPU pool |
| `nodeSelector`, `tolerations`, `affinity` | tolerates the `nvidia.com/gpu` taint | The nodes the pool runs on |
| `joinTokenSecret`, `joinTokenSecretKey` | empty, `token` | A Secret with the pool's join token. Without one, each pod waits for approval |
| `noServe` | `false` | `--no-serve`: jobs only, no engines |
| `persistence` | 200 GiB, ReadWriteOnce | Each pod's home folder: its approval and working copies of models |
| `shmSize` | `8Gi` | Shared memory at `/dev/shm`, for PyTorch data loading |
| `extraArgs` | none | More `minibrain worker` options ([CLI](../reference/cli.md#minibrain-worker)) |

- A pod's machine name is its pod name, such as `minibrain-worker-gpu-a10-0`, and its volume stays with it, so a
  restarted pod keeps its name, approval and model copies.
- Workers advertise their pod IP. Gateways reach the engines there on ports 8300 to 8399, one per engine; workers
  reach the coordinator through the Service `minibrain-coordinator`.
- With GPU sharing off, the default, each engine or job takes a whole GPU, so a pod with `gpus: 2` runs two models,
  or a model and a training run, side by side. With it on, Fixed and On demand models and jobs share a GPU
  ([GPU classes](../build/gpu-classes.md)).
- To shrink a pool, drain the machines with the highest numbers first, as a StatefulSet removes pods from the highest
  ordinal down, then remove them ([Drain and remove a machine](machine-health.md#drain-and-remove-a-machine)).
- For zones, give each zone its own pool entry, with a node selector for the zone and `--zone` in `extraArgs`
  ([Zones](machines.md#zones)).

### Join with a token

Make the pool's token under **Infrastructure › Machines › Add machine**, then put it in the Secret the pool names:

```sh
kubectl -n minibrain create secret generic minibrain-join-gpu-h100 --from-literal=token=mbj_…
kubectl -n minibrain rollout restart statefulset/minibrain-worker-gpu-h100
```

Until the Secret exists, the pods ask for approval instead. After **Rotate join token**, update the Secret and restart
the pool ([Join tokens](machines.md#join-tokens)).

## Several coordinators on Postgres

[`values-postgres.yaml`](../../deploy/helm/minibrain/values-postgres.yaml) runs two coordinators on Postgres with
artifacts in a bucket, three gateways, two pools, metrics and one Ingress host. Copy it to `my-values.yaml`, change its
addresses and names to yours, and create its Secrets before you install:

```sh
kubectl -n minibrain create secret generic minibrain-database \
  --from-literal=url='postgresql+psycopg://minibrain:<password>@db.internal/minibrain'
openssl rand -base64 32 > master.key
kubectl -n minibrain create secret generic minibrain-master-key --from-file=master.key
kubectl -n minibrain create secret generic minibrain-s3 --from-literal=secret-key=<bucket secret key>
helm install minibrain ./minibrain/deploy/helm/minibrain -n minibrain -f my-values.yaml
```

- Every coordinator gets the same tokens from `minibrain-tokens`, the same master key file through
  `MINIBRAIN_MASTER_KEY_FILE` and the same bucket secret through `MINIBRAIN_STORAGE_S3_SECRET`
  ([More than one coordinator](production.md#more-than-one-coordinator)).
- Keep a copy of `master.key` apart from the data. With Vault, an HSM or KMS, leave `masterKey` empty and set the
  provider ([Key providers](../operate/key-providers.md)).
- `storage.s3` sets the bucket through `MINIBRAIN_STORAGE_*` variables, which lock **Settings › Storage**. Set it
  before the first base model is added ([Keep artifacts in the bucket](production.md#4-keep-artifacts-in-the-bucket)).

## Ingress and TLS

`coordinator.ingress` sends `/` to the coordinator and `gateway.ingress` sends `/v1` to the gateways, on one host or
two. Name the TLS Secret under `tls` and your controller's settings under `annotations`.

- Sign-in needs HTTPS ([TLS](../operate/network.md#tls)).
- Uploads to the coordinator stream up to their own limits, and `/v1` bodies go up to 8 MiB: set the controller's
  body limit to match, and its read timeout above your longest answer.
- The coordinator sees the controller as the client of every request. Set `coordinator.ingress.trustedProxies` to the
  addresses the controller's pods connect from (the chart refuses a `coordinator.ingress` with `tls` without them), so the sign-in limits count each person and the session cookie knows
  the page is HTTPS ([Client addresses behind a proxy](../operate/accounts.md#client-addresses-behind-a-proxy)). The
  pod network's CIDR works when the controller's addresses change, but then any pod can name a client address too,
  never a person.
  `config.auth.proxy.addresses` is only for a proxy that signs people in: read
  [Sign in through a reverse proxy](../operate/accounts.md#sign-in-through-a-reverse-proxy) first.
- With `networkPolicy.enabled`, add the controller's namespace to `networkPolicy.clients` ([Network
  policy](#network-policy)).

## Network policy

`networkPolicy.enabled: true` adds one NetworkPolicy each for the coordinator, the gateways and the workers. It allows
only the flows between the chart's pods ([Trust zones](../operate/network.md#trust-zones)), and DNS on port 53:

| Pods | Accept | Reach |
|---|---|---|
| Coordinator | Gateways and workers on 8000 | Gateways on 8100 |
| Gateways | The coordinator on 8100 | The coordinator on 8000; workers on 8300 to 8399 |
| Workers | Gateways on 8300 to 8399 | The coordinator on 8000 |

Everything else is refused, so name what lies outside the chart:

```yaml title="my-values.yaml"
networkPolicy:
  enabled: true
  clients:                            # reach the coordinator on 8000 and the gateways on 8100
    - namespaceSelector:
        matchLabels:
          kubernetes.io/metadata.name: ingress-nginx
    - namespaceSelector:
        matchLabels:
          kubernetes.io/metadata.name: monitoring
  egress:
    coordinator:
      - to:                           # Postgres and the bucket
          - ipBlock:
              cidr: 10.20.0.0/24
        ports:
          - port: 5432
          - port: 443
      - to:                           # Hugging Face, the identity provider and reference models
          - ipBlock:
              cidr: 0.0.0.0/0
              except: [10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16]
        ports:
          - port: 443
    workers:
      - to:                           # the bucket, on links the coordinator signs
          - ipBlock:
              cidr: 10.20.0.0/24
        ports:
          - port: 443
    gateway: []
```

| Value | Does |
|---|---|
| `networkPolicy.clients` | NetworkPolicy peers that reach the coordinator on 8000 and the gateways on 8100: the ingress controller, Prometheus, and the apps that call `/v1` in the cluster. Empty, only the chart's own pods do |
| `networkPolicy.egress.coordinator` | Egress rules for the coordinator: the database, the bucket, the key manager (Vault, KMS or an HSM), the identity provider, Hugging Face and the models of reference models and upstream routes |
| `networkPolicy.egress.workers` | Egress rules for workers: the bucket when Storage is S3. Workers need no internet access |
| `networkPolicy.egress.gateway` | Egress rules for gateways, such as an OpenTelemetry collector |

- Your cluster's network plugin must enforce NetworkPolicies, as Calico and Cilium do.
- Health probes and `kubectl port-forward` keep working: Kubernetes lets a node reach its own pods.
- On an air-gapped cluster, list only what lies inside your network: the database, the bucket, the key manager and
  the identity provider.

## Air-gapped clusters

[`values-airgapped.yaml`](../../deploy/helm/minibrain/values-airgapped.yaml) pulls the image from a private registry,
turns off outbound calls and mounts a volume of model weights at `/models`:

1. Carry the image across with its signatures into your registry
   ([Verify without network access](air-gapped.md#verify-without-network-access)).
2. Create the pull Secret `registry-internal` and a volume claim `minibrain-models` that holds the weights
   ([Carry model weights](air-gapped.md#carry-model-weights)).
3. Set `image.registry`, `image.repository` and `image.tag` to yours, and install with `-f values-airgapped.yaml`.
4. Add each model: in **Add model**, click **Pick a base model**, open **Your imports › Server folder** and give its
   path, such as `/models/Qwen3-0.6B`.

## Metrics and alerts

| Value | Does |
|---|---|
| `metrics.enabled` | Turns on `/metrics` on the coordinator and the gateways, with the token in `minibrain-tokens` |
| `metrics.serviceMonitor.enabled` | Two ServiceMonitors that scrape every coordinator and gateway pod with that token, Ready or not, as the jobs `minibrain` and `minibrain-gateways` |
| `metrics.prometheusRule.enabled` | A PrometheusRule with minibrain's [alert rules](../operate/alerts.md), and `MinibrainGatewayDown` when no gateway is scraped at all |
| `metrics.serviceMonitor.labels`, `metrics.prometheusRule.labels` | Labels your Prometheus selects them by |

ServiceMonitors and PrometheusRules need the Prometheus Operator. Without it, scrape the coordinator and the gateways
yourself with the token from
`kubectl -n minibrain get secret minibrain-tokens -o jsonpath='{.data.metrics-token}' | base64 -d`
([Metrics](../operate/metrics.md)).

## Upgrade

The chart's release sets the image tag. Back up ([Upgrades](upgrades.md)), check out the new release's chart, then:

```sh
helm upgrade minibrain ./minibrain/deploy/helm/minibrain -n minibrain -f my-values.yaml
kubectl -n minibrain delete pod -l app.kubernetes.io/component=coordinator
```

- One coordinator is replaced by the first line alone. Several wait for the second line, since two releases cannot
  share one database: they stop together, then start one at a time, each once the one before answers `/readyz`.
- Gateways roll one at a time, never fewer than `gateway.replicas`, and each worker pod restarts on the new image.
- Gateways keep their last configuration in an `emptyDir`: one moved to another node while the coordinator is down has
  none until it is back.
- `helm uninstall` keeps the volumes and the tokens Secret. Delete them yourself to start over.
