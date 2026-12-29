---
title: Network and ports
description: Trust zones and ports, where TLS goes, how machines join, and every connection that can leave your network.
sidebar:
  order: 4
---

This page says which zone each part of minibrain belongs in, which ports to open, how other machines prove who they
are, and what minibrain sends outside your network.

:::note[At a glance]
- Put a TLS proxy or load balancer in front of the coordinator and gateways: they serve plain HTTP.
- Admins set what leaves the network under **Settings › Network**. The Network policy is Open by default.
:::

<img class="docs-shot dark:sl-hidden" data-path="/settings/network" src="../assets/screenshots/security-light.webp" alt="Settings › Network: the Network policy at Open, Allowed hosts, Engine TLS on, the gateway limits with Wait for a model to load at 5 minutes, and Hugging Face, allowed, first of the hosts this install reaches">
<img class="docs-shot light:sl-hidden" data-path="/settings/network" src="../assets/screenshots/security-dark.webp" alt="Settings › Network: the Network policy at Open, Allowed hosts, Engine TLS on, the gateway limits with Wait for a model to load at 5 minutes, and Hugging Face, allowed, first of the hosts this install reaches">

## Trust zones

<img class="dark:sl-hidden" src="../diagrams/distributed.svg" alt="Distributed: a load balancer, gateway machines, coordinator machines with Postgres and an S3 bucket, and GPU machines whose workers start engines and jobs">
<img class="light:sl-hidden" src="../diagrams/distributed-dark.svg" alt="Distributed: a load balancer, gateway machines, coordinator machines with Postgres and an S3 bucket, and GPU machines whose workers start engines and jobs">

| Zone | Holds | Accepts connections from | Ports |
|---|---|---|---|
| Corporate network | Apps, browsers | | |
| Edge | Load balancers | The corporate network | 443 |
| Internal network | Gateways, coordinators, Postgres, S3 | The edge; the GPU network reaches the coordinator, and the bucket when Storage is S3 | Gateway 8100, coordinator 8000, Postgres 5432, S3 443 |
| GPU network | Workers, engines | Engines: gateways only. Workers: nothing | Engines 8300 to 8399. Outbound: workers to the coordinator; workers and engines to the bucket when Storage is S3 |

- GPU machines need no internet access. Workers pull dataset versions, adapters and base weights from the coordinator,
  and engines through their worker's Unix socket. With S3 storage both read the bucket on short-lived links the
  coordinator signs; they never hold bucket keys.
- The worker socket passes an engine only its own state, weights, adapters and certificate. A path with `.`, `..` or
  `%` is refused.
- Gateways reach engines at the worker's `--advertise` address, one port per engine from `--engine-ports`. An engine
  address is `http://` or `https://`, a host and a port, nothing more: the coordinator refuses one with a user, path,
  query or fragment, or on an unspecified, link-local, multicast or reserved IP address (422), and gateways skip it.
  A machine of a pool other than `local` never announces a loopback address (422): gateways on other machines would
  reach their own.
- Gateways reach a pool's engines, the `local` pool's aside, through a resolver they check: a name that resolves to
  a loopback, link-local, unspecified, multicast or reserved address is refused, with or without engine TLS, and the
  gateway connects to the address it checked. Keep engine TLS on ([Engine TLS](#engine-tls)).
- `minibrain serve` listens on `127.0.0.1:8000` unless `--host` or `--port` say otherwise. Its gateway answers there:
  `/v1` itself, everything else passed to the coordinator, which listens on a free port on `127.0.0.1` only.

## TLS

The coordinator and gateways serve plain HTTP: put a TLS proxy or load balancer in front of them. Engines on other
machines serve TLS themselves, with certificates the coordinator issues.

- Give workers the coordinator's `https://` address: that channel carries tokens, data, adapters, data keys and engine
  certificates.
- Sign-in needs HTTPS anywhere but localhost ([Sessions](accounts.md#sessions)).
- Content hashes and signatures use SHA-256 through OpenSSL or the `cryptography` library, never MD5 or SHA-1.

For the TLS connections minibrain makes itself, these settings trust an internal CA. Empty trusts the system's CAs.

| Connection | Setting |
|---|---|
| OIDC provider | `auth.oidc.ca_bundle` |
| SIEM | `siem_ca_bundle` |
| OpenTelemetry collector | `otel_ca_bundle` |
| HashiCorp Vault | `vault_ca_bundle` |
| Engines on other machines | None: gateways trust only the coordinator's engine CA |

### Engine TLS

The coordinator is a small certificate authority for engines. There are no certificates to make, copy or renew.

1. The first time an engine on another machine starts, the coordinator makes its engine CA: a P-256 key, kept in the
   database encrypted under the master key, and a certificate valid for 10 years.
2. Each engine makes its own P-256 key at start. The key stays in the engine's memory and is never written to disk
   unencrypted. The engine sends a signing request through its worker, with its `--advertise` address.
3. The coordinator checks the engine's token, as for every engine call, and issues a certificate for that one address,
   naming the engine's pool and the engine, valid for 90 days, signed with SHA-256. An engine asks only under its own
   ID: the ID of another pool's engine, or of an engine on another machine of its pool, answers 403, and an approved
   machine's engines ask only for that machine. The engine serves HTTPS on it.
4. Gateways get the CA certificate and the revocation list with their configuration. They check that the engine's
   certificate chains to the CA, names the address they connect to, has not expired and is not revoked, over TLS 1.2
   or later, and, before they send anything, that it was issued to the pool and the engine they mean to reach; a
   certificate that names no engine is refused. A
   gateway that cannot check an engine sends it nothing and logs why: "the engine for qwen3-8b in pool gpu-a10 failed
   this gateway's TLS check (https://gpu-01:8300: its certificate was issued to pool lab, not gpu-a10)".
5. An engine renews its certificate 30 days before it expires, while it serves.

| When | Certificates |
|---|---|
| A worker or engine restarts | Each new engine gets a new key and certificate; the old keys ended with their processes |
| An Admin removes a machine | Every certificate of that machine, and every certificate issued through its approval, is revoked at once |
| An Admin rotates a pool's join token | Every certificate issued through the old token is revoked at once |

- Gateways pick up a revocation with their next configuration, within a few seconds.
- A certificate serves only the pool and the engine it names: gateways refuse it for any other, so one pool's machine
  cannot pose as another pool's engine, even at the same address. Each pool gets its own certificate for an address.
- Issuing and revoking are audited (`engine_certificate.*`). **Settings › Network** shows whether engine TLS is on,
  the CA's SHA-256 fingerprint and how many certificates are live.
- TLS runs in the engine's own process. SGLang and vLLM run behind it as children, SGLang on `127.0.0.1` and vLLM
  on a Unix socket; MLX, `transformers` and llama.cpp run inside it.
- Engines that listen on localhost, such as those on the coordinator's machine, use plain HTTP.

### Turn engine TLS off

:::caution
Turn **Engine TLS** off under **Settings › Network** only where the network between gateways and GPU machines already
encrypts traffic, such as a service mesh with mutual TLS. Engines then serve plain HTTP, and prompts, answers and the
engine call token cross that network in the clear.
:::

- Engines on other machines restart within about 10 seconds and load their model again.
- The change is audited as `policy.update`. `policy.engine_tls: false` or `MINIBRAIN_POLICY_ENGINE_TLS=false` sets
  and locks it ([Policies](policies.md)).
- While it is on, a gateway sends nothing to an engine on another machine that serves plain HTTP.

## How machines join

A worker on another machine joins a pool with a pool token or an Admin's approval: never with database credentials.
No setting lets machines join unchecked. Steps: [Add machines](../install/machines.md).

| Credential | Format | Kept by the coordinator | Ends when |
|---|---|---|---|
| Pool token (`MINIBRAIN_JOIN_TOKEN`) | `mbj_` and 256 random bits, shown once | SHA-256 and the first 12 characters | An Admin rotates it: its workers get 401 and stop, its engine tokens end |
| Machine credential, after approval | `mbm_` and 256 random bits, handed out once, saved in `<home>/worker/approval.json` (mode 0600) | SHA-256, bound to one pool and host | An Admin removes the machine. Rotating the pool token does not end it |
| Engine token | Given by the worker to each engine it starts | Signed by the coordinator over the pool and the credential that admitted the worker | Its pool token is rotated or its machine removed (401) |

A worker started without a token asks to join with its host name, hardware and wanted pool, and prints a 6-character
code. The request waits under **Infrastructure › Machines › Waiting for approval** for 1 hour. An Admin checks the
code and approves it into a pool, or denies it. At most 5 requests wait per network, a /24 for IPv4 or a /64 for IPv6,
and 50 in all (429). The host name and hardware a machine sends take printable characters only (422). A new request
from the same host and address replaces the older one.

### What each credential reaches

- Each credential works for its own pool only. Using it for another pool, or an approved credential from another host,
  answers 403.
- A model is **placed** in a pool when the coordinator puts it there: a deployment in that pool, or a model loaded
  for trying (the Playground, a base model's **Try** box, or a call to a version that is not deployed) that the
  coordinator started there, until it has been idle 15 minutes. With **Automatic** the coordinator may place a model in
  any pool that takes serving. Picking a pool pins the whole model while it is deployed there: every version loaded
  for trying, through the Playground, the **Try** box or `NAME@N` on `/v1`, is placed in that pool only, and waits or
  says it cannot start there rather than use another pool, so the model's weights stay on the machines you chose. A
  model on Automatic, or with no deployment, has no pin: its versions loaded for trying may be placed in any pool that
  takes serving. What a machine reports never places a model, nor picks the pool the coordinator places one in.
- An engine token, or a worker's credential used for its engines, announces an engine, and reports one that failed,
  only for a model placed in its pool; anything else answers 403 and is audited as a refusal, with no engine record,
  no route and no change to the model's health. A report about an engine of another pool answers 403 too. The token
  lists, and reads the base weights, full weights and adapters of, only the models placed in its pool. It never gets
  the gateway token, whose configuration carries routes and API key digests.
- After a coordinator restarts, an engine a worker still runs keeps running until it has been idle 15 minutes, but it
  gets no weights and no traffic until the coordinator places its model there again. Models loaded for trying are kept
  in the database, so every coordinator agrees where they run.
- A worker downloads through its own routes only what its jobs need: the dataset version, adapter and base model named
  in a running job leased to a worker of the same pool. Anything else answers 403, including the same job's inputs
  after its lease ends.
- A file a worker uploads, such as a trained adapter or a job log, is named with a plain file name; a name with a
  folder in it answers 422, and a file is never unpacked outside the folder that receives it.
- A joined worker uploads only while it holds a job's lease, and only what that job makes: the adapter or weights of a
  training job, the file of an export, any job's log. Anything else answers 403 and is audited as a refusal, and a job
  completes only with outputs of those kinds. Base model weights are stored only by the coordinator's own transfers.
- Each upload states its size: one without `Content-Length` answers 411, one that sends more stops at the size it
  stated (413), and one that would leave less than 1 GB free on the disk that holds the artifact store answers 507.
- The worker `minibrain serve` starts beside the coordinator joins only the `local` pool, which takes no other machine.
  Its engines use the gateway token.
- Making and rotating tokens, first joins, requests, approvals, denials, revocations and refusals are audited
  (`join_token.*`, `join_request.*`); refusals at most once per credential, reason and address in 10 minutes.

### Bodies are read only for known callers

A call with a body to `/v1`, `/internal` or `/mcp` without a known credential (an API key, a machine credential, an
engine token or the gateway token) answers 401 before its body is read, whatever its method, and `/api` refuses one
without a session or key the same way, through the front door too. Sign-in, setup, password reset and join requests, open to anyone, read at most 64 KiB, and so does a call with a revoked or expired credential, which its route then refuses. A pending join request's key counts only on the join routes, and an engine token only on engine routes. Bodies are
capped at 8 MiB on `/v1`, 16 MiB on `/internal` (32 MiB for a gateway's request logs), 32 MiB on
`/api/playground` and 16 MiB elsewhere,
uploads aside, and each process reads at most 4 bodies over 1 MiB at once: a fifth waits up to 5 seconds, then
answers 503.

### Engines answer only gateways

Every call to an engine, health checks included, carries a call token for the engine's pool: HMAC-SHA256 of the pool
name keyed with the gateway token, checked in constant time. Gateways work it out themselves; an engine learns it from
the coordinator when it announces. Without it, or with another pool's, an engine answers 401 and runs nothing.

So nobody on the GPU network can skip API keys, safety models and request logs by calling an engine directly, and one
pool cannot call another's engines. The coordinator reaches models through a gateway too.

The SGLang or vLLM server behind an engine listens only on its machine, with a random key of its own that the engine
sends on every call; the key never appears on a command line, where other accounts on the machine could read it.

| Server | Where it listens | How it gets its key | What the key covers |
|---|---|---|---|
| SGLang | `127.0.0.1` | A file only minibrain's account reads, named with `--config`; its admin key in its environment | Every route but health and metrics; loading and unloading adapters and weights need the admin key |
| vLLM | A Unix socket in a folder only minibrain's account opens; no TCP port | `VLLM_API_KEY` in its environment; its development routes are kept off | Routes under `/v1`, loading and unloading adapters included. Some of vLLM's own routes, such as `/invocations` and `/tokenize`, take no key, so only minibrain's account reaches them through the socket |

Other accounts on a GPU machine or the coordinator's machine reach only SGLang's health and metrics: still give those
machines no other interactive accounts.

### Sockets between an engine's own processes

SGLang and vLLM run several processes, one per GPU when a model is split across GPUs with tensor parallelism. They meet
through a PyTorch rendezvous store and talk over NCCL and Gloo sockets, which by default listen on every interface,
the public one included. minibrain keeps them on the machine:

| Socket | SGLang | vLLM |
|---|---|---|
| Rendezvous store | On `127.0.0.1`: the engine hosts it on a free port and names it with `--dist-init-addr`; SGLang's own processes only connect to it | On loopback with vLLM 0.35.0, started with `VLLM_HOST_IP` at `127.0.0.1` (measured, below) |
| NCCL and Gloo | On `127.0.0.1` (`NCCL_SOCKET_IFNAME=lo`, `GLOO_SOCKET_IFNAME=lo`) | On `127.0.0.1`, the same way, with `VLLM_HOST_IP` and `VLLM_LOOPBACK_IP` at `127.0.0.1` |
| Its other sockets between its processes | Loopback (`127.0.0.1`, `::1`) and Unix sockets | Loopback and Unix sockets |

Measured on 2 × A100 80GB on 21 December 2026, with a model split over both GPUs: sampled every 4 seconds while it
loaded and once ready, no SGLang 1.0.1 or vLLM 0.35.0 process listened on anything but `127.0.0.1` and `::1` (169
samples). Another vLLM release can bind its rendezvous store differently, so check with `ss -ltnp` after an upgrade.

Other accounts on the machine can still reach these loopback sockets. On a GPU machine reachable from networks you do
not trust, let a host firewall accept only the engine ports (8300 to 8399 by default) and SSH.

## What leaves your network

The **Network** policy governs every outbound call made for people's work: Open (the default), Allowlist (only
**Allowed hosts**) or Offline (none).

| Destination | Sends | When |
|---|---|---|
| Hugging Face or your mirror | Download requests for base model files, and for the names model the personal data check uses | A model or the names model is downloaded or retried |
| S3 | Requests for model files | A model is imported from S3 |
| `getminibrain.com/catalog/v2.json` | One `GET` | An Admin checks for catalogue updates, or **Check every day** is on |
| Your buckets and databases | Queries and reads | A connection is added, tested or used |
| An HTTPS JSON source's host | One `GET`, with the source's header when it has one; no rows of yours | The source is added or read |
| DuckDB extension repository | Extension downloads | An extension is installed from a URL |
| A reference model's provider | Rows and calls, below | Scoring, labelling, upstream routes, also behind the **Reference models** policy |
| `getminibrain.com/usage` | Anonymous counts | Once a day, unless turned off ([Usage statistics](usage-statistics.md)) |
| `getminibrain.com/feedback` | What a person types in **Send feedback** | They send it ([Request a feature or report a problem](troubleshooting.md#request-a-feature-or-report-a-problem)) |

Every request is checked, each redirect too. Hugging Face answers file downloads with a redirect to separate download
hosts, so with Allowlist a download stops at the first host that is not on the list, and the error names it:
`Network policy is Allowlist and <host> is not on it; add <host> to Allowed hosts in the Network settings to allow it`.
Add the hosts it names, or point `MINIBRAIN_HF_ENDPOINT` at a mirror that serves files itself. Downloads, repairs,
the Hugging Face look-up, the connection check and catalogue updates work this way.

Not governed by the Network policy, because an Admin configured them: artifact storage in a bucket, the SIEM, the
OpenTelemetry collector, Vault or AWS KMS holding the master key, and the OIDC provider. With Offline, nothing else
leaves the install.

Commands someone runs on a machine reach their own destinations, outside the Network policy, and none with
`MINIBRAIN_OFFLINE=1`. `minibrain version` and `minibrain upgrade` read the latest release and its changelog on
GitHub (`github.com`, `raw.githubusercontent.com`), and an upgrade downloads the release there and its dependencies
from PyPI. `minibrain check` asks whether `huggingface.co` and `pypi.org` answer.

Training, scoring and export jobs and the engines run with the Hugging Face Hub offline (`HF_HUB_OFFLINE=1`) and
transformers' Hub kernels off (`USE_HUB_KERNELS=NO`), whatever the policy: they read only files already on the
machine, and never fetch code from the Hub while they run.

**Settings › Network › Destinations** lists every destination, each reference model, upstream route and HTTPS JSON
source included, and whether it is allowed. The OpenTelemetry exporter ignores proxy variables and follows no redirects.
Installs with no outside access: [Air-gapped installs](../install/air-gapped.md).

### Through a proxy

Where the coordinator reaches the internet only through a proxy, set `MINIBRAIN_OUTBOUND_PROXY` on the coordinator and
on workers, such as `http://user:password@proxy.internal:3128`. Reference models, upstream routes, model downloads,
repairs, the Hugging Face look-up, the connection check and catalogue updates then go through it: `https://` addresses
through a `CONNECT` tunnel, so the proxy never sees the provider key or the rows.

- The Network policy and the **Reference models** policy check each destination before minibrain connects to the
  proxy, so the proxy never sees a call to a host the policies refuse.
- A destination that is or resolves here to loopback, a link-local address such as a cloud metadata service, or an
  unspecified, multicast or reserved address is refused before the proxy. A name that does not resolve here is left
  to the proxy.
- `localhost` and loopback addresses never go through the proxy. `MINIBRAIN_OUTBOUND_NO_PROXY` lists other hosts that
  are reached directly, comma-separated; an entry covers the host and its subdomains, such as `llm.internal` or
  `.corp.example`.
- The proxy's user name and password go only to the proxy, in `Proxy-Authorization`; minibrain never logs them or
  shows them in an error or the audit log.

Without `MINIBRAIN_OUTBOUND_PROXY`, reference models and upstream routes connect directly and ignore `HTTP_PROXY` and
`HTTPS_PROXY`; downloads follow them. HTTPS JSON sources, artifact storage, databases, the SIEM and the OpenTelemetry
collector never use `MINIBRAIN_OUTBOUND_PROXY`.

### HTTPS JSON sources

The host is checked against the Network policy when the source is added and on every read. Redirects are not followed.
A host that resolves to loopback, a link-local address such as a cloud metadata service (169.254.169.254 or AWS's
`fd00:ec2::254`), or an unspecified, multicast or reserved address is always refused, also when an IPv6 address
carries it (mapped, 6to4 or Teredo), and so is one that resolves to nothing. The host is
resolved once per connection and minibrain connects to the address it checked, directly: proxy variables are ignored. Private addresses are allowed: internal APIs are what
these sources are for. The header value is encrypted under the master key and never returned by the API.

:::caution
With Open, a Builder can reach any HTTPS host the coordinator can, so use Allowlist to limit them.
:::

### Reference models

Reference models need the **Reference models** policy too, off by default and off with `MINIBRAIN_OFFLINE=1`. The
provider is OpenAI, Anthropic, Google, Amazon Bedrock (`bedrock-mantle.<region>.api.aws`, or the VPC or on-premises
endpoint an Admin set) or an OpenAI-compatible URL an Admin set. Everything is sent from the coordinator only.

| Use | Sends |
|---|---|
| Scoring ([Reference models](../build/reference-models.md)) | A model's test set and held-out rows, with v0's instructions and few-shot examples |
| Labelling ([Labelling](../build/labelling.md)) | The dataset's rows without an answer, with instructions and answer format |
| Upstream routes ([Upstream routes](../build/reference-models.md#upstream-routes)) | Each call an app sends to the route's name, as sent. A standalone gateway passes these calls to the coordinator |
| **Test** | One short message, no data |

- Calls to a reference model's address connect to the address minibrain resolved and checked, directly: proxy
  variables are ignored; set `MINIBRAIN_OUTBOUND_PROXY` to use a proxy ([Through a proxy](#through-a-proxy)). A
  link-local address such as a cloud metadata service, or an unspecified, multicast or reserved one, is refused,
  however it is written in IPv6; an OpenAI-compatible server on this machine (loopback) is allowed, since only Admins
  set the address.
- Scoring and labelling runs and route changes are audited; every call through a route is in the request log.
- An address marked **Inside your network**, such as a Bedrock VPC endpoint, only changes what the pages say
  ([Inside your network](../build/reference-models.md#inside-your-network)). The policies apply as before.
- Bedrock requests carry a Bedrock API key as a bearer token, or are signed with AWS Signature Version 4 by `botocore`.

### Metrics and request IDs

`/metrics` is off until `metrics.addresses` or a scrape token is set, and then answers only that address or token
([Metrics](metrics.md)). Every response carries an `X-Request-ID`, which JSON logs carry on each line.

## TLS in DuckDB extensions

S3, Iceberg and Delta Lake sources are read by DuckDB extensions: native code outside minibrain's Python crypto.
Checked on DuckDB v2.0.0:

| Extension | Sources | TLS and S3 request signing |
|---|---|---|
| httpfs | S3, Iceberg data and metadata | OpenSSL 3.6.0, linked into the extension |
| iceberg, avro | Iceberg | None of their own: they read through httpfs |
| delta | Delta Lake | The table log: its own Rust HTTP client with rustls and ring, not OpenSSL. Data files: httpfs |

So minibrain reads Delta tables only from server folders listed under **Settings › Data › Folder sources**: local disk,
NFS or SMB, or a bucket mounted by a client whose TLS you control.

- `s3://`, `https://` and every other URL is refused when the source is added.
- Dataset SQL cannot call `delta_*` functions. In `FROM` it calls only `range`, `generate_series`, `unnest`,
  `json_each` and `json_tree`, and no function or view that reads settings, DuckDB's catalogue or files.
- On a local path the extension opens no connection, does no cryptography, and reads only the table's folder.
- A `_delta_log` that is a symbolic link is refused.
- DuckDB's unsigned extensions setting stays off.
