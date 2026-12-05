---
title: Network and ports
description: Trust zones, ports, how machines join, where TLS goes, and every connection that can leave your network.
sidebar:
  order: 3
---

The coordinator, gateways, workers and engines talk to each other over HTTP, and gateways reach engines on other machines over
TLS. This page shows which zone each belongs in, which ports to open, how other machines prove who they are, where to
add TLS, and what minibrain sends outside your network.

## Trust zones

<img class="dark:sl-hidden" src="../diagrams/distributed.svg" alt="Distributed: a load balancer, gateway machines, coordinator machines with Postgres and an S3 bucket, and GPU machines whose workers start engines and jobs">
<img class="light:sl-hidden" src="../diagrams/distributed-dark.svg" alt="Distributed: a load balancer, gateway machines, coordinator machines with Postgres and an S3 bucket, and GPU machines whose workers start engines and jobs">

| Zone | Holds | Accepts connections from | Ports |
|---|---|---|---|
| Corporate network | Apps, browsers | | |
| Edge | Load balancers | The corporate network | 443 |
| Internal network | Gateways, coordinators, Postgres, S3 | The edge; the GPU network reaches the coordinator only, and the bucket when Storage is S3 | Gateway 8100, the coordinator 8000, Postgres 5432, S3 443 |
| GPU network | Workers, engines | Engines: gateways only, on 8300 to 8399. Workers: nothing | Outbound HTTPS: workers to the coordinator; workers and engines to the bucket when Storage is S3 |

- GPU machines need no internet access. Workers pull dataset versions, adapters and base weights from the
  coordinator, and engines through their worker's Unix socket; when Storage is S3, both read the bucket on short-lived
  links the coordinator signs. They never hold bucket keys. The socket passes an engine only its own state, weights,
  adapters and certificate; a path with `.` or `..` segments or percent signs is refused, not passed on.
- Gateways reach engines over TLS at the worker's `--advertise` address, on ports 8300 to 8399, one per engine
  (`--engine-ports`) ([Engine TLS](#engine-tls)).
- `minibrain serve` listens on `127.0.0.1:8000` unless `--host` or `--port` change it. Its gateway answers there: `/v1`
  itself, everything else passed to the coordinator, which listens on a free port on `127.0.0.1` only.

## TLS

The coordinator and gateways serve plain HTTP: put TLS in front of them. Engines on other machines serve TLS themselves, with
certificates the coordinator issues.

- A TLS reverse proxy or load balancer in front of the coordinator and gateways. Give workers the coordinator's `https://` address: that
  channel carries tokens, data, adapters and data keys, and the certificates below.
- Gateways reach engines on other machines over TLS 1.2 or later and check each engine's certificate before they send
  a prompt ([Engine TLS](#engine-tls)). Engines that listen on localhost, such as those on the coordinator's own
  machine, use plain HTTP.
- Sign-in needs HTTPS anywhere but localhost ([Sessions](accounts.md#sessions)).

For the TLS connections minibrain makes itself, these settings trust an internal CA; empty trusts the system's CAs:

| Connection | Setting |
|---|---|
| OIDC provider | `auth.oidc.ca_bundle` |
| SIEM | `siem_ca_bundle` |
| OpenTelemetry collector | `otel_ca_bundle` |
| HashiCorp Vault | `vault_ca_bundle` |
| Engines on other machines | None: gateways trust only the coordinator's own engine CA ([Engine TLS](#engine-tls)) |

Content hashes and signatures use SHA-256 through OpenSSL or the `cryptography` library, never MD5 or SHA-1.

### Engine TLS

The coordinator is a small certificate authority for engines: there are no certificates for you to make, copy or renew.

1. The first time an engine on another machine starts, the coordinator makes its engine CA: a P-256 key, kept in the database
   encrypted under the master key like the other shared secrets, and a certificate valid for 10 years.
2. Each engine makes its own P-256 key when it starts and keeps it in memory: it never leaves the engine's process and
   is never written to disk unencrypted. It sends the coordinator a signing request through its worker, with the address
   gateways reach it at (`--advertise` on the worker).
3. The coordinator checks the engine's token or approval, as for every other engine call, and issues a certificate for that one
   address, a host name or an IP address, valid for 90 days and signed with SHA-256. The engine then serves HTTPS and
   announces its `https://` address.
4. Gateways get the CA certificate and the list of revoked certificates with their configuration from the coordinator. They check
   that the engine's certificate chains to the CA, names the address they connect to, has not expired and has not
   been revoked. A gateway that cannot check an engine sends it nothing and says why: "the engine for qwen3-8b in pool
   gpu-a10 failed this gateway's TLS check (https://gpu-01:41234: certificate revoked)".
5. An engine renews its certificate 30 days before it expires, while it keeps serving.

An address serves one pool at a time. While an engine in one pool is live at an address, the coordinator refuses (409) a
certificate for that address to a machine in any other pool, and that engine reports why on its model: "the coordinator
certified gpu-01 for a live engine on gpu-01 in pool gpu-a10, and an address serves one pool at a time; stop that
engine or advertise another address for this machine". So a machine in one pool cannot obtain a certificate to pose as
another pool's live engine. Machines in the same pool share its call token already, so the address can move between
them, as pod addresses do on Kubernetes. A refused engine asks again every minute.

| When | Certificates |
|---|---|
| A worker or an engine restarts | Each new engine gets a new key and certificate. The old keys ended with their processes, so the old certificates are never presented again |
| An admin removes a machine | Every certificate of that machine is revoked at once |
| An admin rotates a pool's join token | Every certificate issued through the old token is revoked at once |

Gateways pick up a revocation with their next configuration, within a few seconds. Issuing, refusing and revoking
certificates are audit events (`engine_certificate.*`). **Settings › This install › Network** shows whether engine TLS
is on, the CA's SHA-256 fingerprint and how many engine certificates are live.

TLS runs in the engine's own process, whatever serves the model behind it: SGLang and vLLM run as child processes
that listen on `127.0.0.1` only, and MLX, `transformers` and llama.cpp run inside the engine.

#### Turning it off

**Engine TLS** under **Settings › Security › Network** is on by default. Turn it off only where the network between
gateways and GPU machines already encrypts traffic, such as a service mesh with mutual TLS. Then engines serve plain
HTTP, and prompts, answers and the engine call token cross that network in the clear.

- The change is audited (`policy.update`), and the Security page and This install show it as off.
- Engines on other machines restart to switch within about 10 seconds, and load their model again.
- `policy.engine_tls: false` in `minibrain.yaml` or `MINIBRAIN_POLICY_ENGINE_TLS=false` sets it and locks it in the
  UI ([Policies](policies.md)).
- While it is on, a gateway sends nothing to an engine on another machine that still serves plain HTTP.

## How machines join

A worker or engine on another machine joins a pool with a pool token or with an admin's approval: never with
database credentials, and there is no switch that lets machines join unchecked. Steps: [Add machines](../install/machines.md).

- Pool token (`MINIBRAIN_JOIN_TOKEN`): 256 random bits after `mbj_`, shown once when an admin makes or rotates it.
  the coordinator keeps only its SHA-256 and first 12 characters. Rotating revokes the old token at once: its workers get 401
  and stop with the reason, and the engine tokens minted from it end too.
- Approval: a worker started without a token asks to join with its host name, a hardware summary and the pool it
  wants, and prints a 6-character code. The request waits under Infrastructure › Machines › **Waiting for approval**
  for an hour, then expires. An admin checks the code and approves it into a pool, or denies it. The worker then gets
  a machine credential bound to that pool and host, handed out once, kept by the coordinator only as a SHA-256, and saved by the
  worker in `<home>/worker/approval.json` (mode 0600). Removing the machine revokes it; rotating the pool token does
  not.
- Join requests are limited to 5 waiting per address and 50 in all (429). A new request from the same host and
  address replaces its older one.
- Each credential works for its own pool only. Registering, claiming jobs, asking for engines or announcing an engine
  in another pool answers 403, as does an approved credential used from another host.
- Engines a worker starts get a narrower engine token for their pool: announce in that pool, read base weights, and
  read adapters of models served in that pool. They never get the gateway token, whose configuration carries routes
  and API key digests. Rotating the pool token or removing the approved machine ends its engines' tokens at once
  (401), in that pool only.
- Engines answer only gateways; the coordinator reaches models through a gateway. Every call, health checks included,
  carries a call token for the engine's pool: an HMAC-SHA256 of the pool name keyed with the gateway token, so gateways
  work it out themselves and an engine learns it from the coordinator, through its worker, when it announces. Without it, or with another pool's, an engine answers 401 and runs
  nothing: no generation, drain, adapter unload or health detail. So nobody on the GPU network can skip API keys,
  safety models and request logs by calling an engine directly, and a machine in one pool cannot call another pool's
  engines. The token is checked in constant time. With [engine TLS](#engine-tls), the token and every prompt travel
  encrypted, to an engine whose certificate the coordinator issued for that address.
- A worker downloads only what the jobs it holds need: the coordinator serves only the dataset version, adapter and base model
  named in a running job leased to a worker of the same pool. Anything else, including another pool's dataset or the
  same job's inputs after its lease ends, answers 403. An engine gets an adapter only when a version on a base model
  deployed, or running, in its pool uses it.
- The worker `minibrain serve` starts beside the coordinator joins only the `local` pool, which takes no other machine.
  Its engines use the gateway token, and the pool token rules above do not apply to them.
- Making and rotating tokens, first joins, requests, approvals, denials, revocations and every refusal (wrong pool or
  host, revoked, too many requests) are audit events (`join_token.*`, `join_request.*`), refusals at most one per
  credential, reason and address in 10 minutes.
- A machine's engines get their TLS certificates through the same credentials, so removing the machine or rotating
  its pool's join token revokes them too ([Engine TLS](#engine-tls)).

## What leaves your network

- Governed by the Network policy (Open, Allowlist or Offline; [Policies](policies.md)): Hugging Face downloads, model
  imports from S3, catalogue updates from `getminibrain.com/catalog.json` when an admin checks or **Check every day**
  is on, connections to buckets and databases, HTTPS JSON sources, DuckDB extension
  installs from a URL, reference models, anonymous [usage statistics](../observability/usage-statistics.md) to
  `getminibrain.com` once a day, which their own switch also turns off, and the feature requests and problem reports
  people send with **Send feedback** to `getminibrain.com/feedback`
  ([Request a feature or report a problem](../reference/troubleshooting.md#request-a-feature-or-report-a-problem)).
- HTTPS JSON sources ([Data](../guides/data.md#https-json)) send one `GET` from the coordinator to the source's URL each time it is
  read, with the source's header when it has one, and receive rows; the request carries no rows of yours. The host is
  checked against the Network policy when the source is added and on every read, so moving to Allowlist or Offline
  stops a source that is no longer allowed. Redirects are not followed. A host that resolves to the coordinator's own machine
  (loopback), a link-local address such as a cloud metadata service (169.254.169.254), or an unspecified, multicast or
  reserved address is always refused; private network addresses are allowed, since internal APIs are what these
  sources are for. Builders add these sources: with Open, the coordinator reaches any other HTTPS host it can, internal ones
  included, so use Allowlist to limit them to the hosts you name. The
  header value is encrypted under the master key, like a connection's secret, and never returned by the API.
- Reference models also need the Reference models policy, off by default and off with `MINIBRAIN_OFFLINE=1`. Three
  things send data to the provider (OpenAI, Anthropic, Google, Amazon Bedrock at `bedrock-mantle.<region>.api.aws`
  or the VPC or on-premises endpoint an admin set, or the OpenAI-compatible URL an admin set):
  - Scoring: a model's test set and held-out rows, with v0's instructions and few-shot examples, from the
    coordinator only, when a Builder scores one ([Reference models](../guides/reference-models.md)).
  - Labelling: the rows of a model's dataset without an answer, with its instructions and answer format, from the
    coordinator only, when a Builder starts a run ([Labelling](../guides/labelling.md)).
  - Upstream routes: each call an app sends to a route's name, as the app sent it, from the coordinator only; a standalone
    gateway passes those calls to the coordinator ([Upstream routes](../guides/reference-models.md#upstream-routes)).

  Scoring and labelling runs and every change to a route are audited, and every call through a route is in the
  request log. Test sends one short message and no data.

  An admin can mark a reference model's address **Inside your network**, such as an Amazon Bedrock VPC endpoint or an
  on-premises endpoint ([Inside your network](../guides/reference-models.md#inside-your-network)). The pages then say
  the data stays inside your network; the policies above apply exactly as before. Requests to Amazon Bedrock carry a
  Bedrock API key as a bearer token, or are signed with AWS Signature Version 4 by `botocore` (SHA-256 and HMAC
  through OpenSSL).
- Always used, because an admin configured them: artifact storage in a bucket, the SIEM, the OpenTelemetry collector,
  Vault or AWS KMS holding the master key, and the OIDC provider.

With Offline, nothing leaves the install except to the last list. **Settings › This install › Network** lists each
destination, each reference model, upstream route and HTTPS JSON source host included, and whether it is allowed; Settings › Security shows the key service. The OpenTelemetry exporter ignores
proxy variables and does not follow redirects. Installs with no outside access: [Air-gapped installs](../install/air-gapped.md).

`/metrics` is off until `metrics.addresses` or a scrape token is set, and then needs that address or token, not a
session ([Metrics](../observability/metrics.md)). Every response carries an `X-Request-ID`, and JSON logs
(`MINIBRAIN_LOG_FORMAT=json`) carry it on each line.

## TLS in DuckDB extensions

S3, Iceberg and Delta Lake sources are read by DuckDB extensions: native code that minibrain's Python crypto checks
cannot see. Checked on DuckDB v2.0.0:

| Extension | Sources | TLS and S3 request signing |
|---|---|---|
| httpfs | S3, Iceberg data and metadata | OpenSSL 3.6.0, linked into the extension |
| iceberg, avro | Iceberg | None of their own: they read through httpfs |
| delta | Delta Lake | The table log: its own Rust HTTP client with rustls and ring, not OpenSSL. Data files: httpfs |

So minibrain reads Delta tables only from server folders listed under Settings › Security › Data ›
**Folder sources**: local disk, NFS or SMB, or a bucket mounted by a client whose TLS you control.

- `s3://`, `https://` and every other URL is refused when the source is added, and dataset SQL cannot call `delta_*`
  functions: in `FROM` it calls only `range`, `generate_series`, `unnest`, `json_each` and `json_tree`, and no
  function that reads settings, DuckDB's catalog or files.
- On a local path the extension opens no connection and does no cryptography, and may read only the table's folder.
- A `_delta_log` that is a symbolic link is refused.
- DuckDB's unsigned extensions setting stays off.
