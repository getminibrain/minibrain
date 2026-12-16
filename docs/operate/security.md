---
title: Security overview
description: Where your data lives, who can reach it, what is encrypted and recorded, and what leaves your network.
sidebar:
  order: 1
---

minibrain runs on your machines. Data, prompts, model weights, scores and logs stay on your infrastructure. This page
answers the questions a security review asks, each with the page that holds the detail.

## Data

| Question | Answer |
|---|---|
| Where is data stored? | In the coordinator's home folder or your S3 bucket, and in SQLite or your Postgres ([Where data lives](../install/data-folder.md)) |
| Is it encrypted at rest? | Uploads, datasets, adapters, job logs and stored secrets, each file under its own AES-256-GCM key. The database and base model files on the coordinator's disk are not. The master key is a local file, HashiCorp Vault, a PKCS#11 HSM or AWS KMS ([Encryption at rest](encryption.md#what-is-encrypted), [Key providers](key-providers.md)) |
| Is it encrypted in transit? | Engines on other machines serve TLS with certificates the coordinator issues. Your proxy or load balancer adds TLS in front of the coordinator and gateways ([TLS](network.md#tls)) |
| Are prompts and answers kept? | Every `/v1` call is logged without its content. A model keeps inputs and answers only when a Builder turns that on for it; it is off by default ([Request logs](policies.md#request-logs)) |
| How long are request logs kept? | 30 days by default, set by the Log retention policy ([Policies](policies.md#the-policies)) |

## Access

| Question | Answer |
|---|---|
| Who can sign in? | Only people with an account, on `localhost` too: a password, single sign-on over OpenID Connect, or a reverse proxy you trust ([Ways to sign in](accounts.md#ways-to-sign-in)) |
| Who can do what? | Three roles, Viewer, Builder and Admin, given by an Admin or mapped from identity provider groups ([Roles](accounts.md#roles)) |
| How do apps authenticate? | API keys scoped to all models or selected ones, shown once, with an expiry an Admin can cap ([Create an API key](../api/overview.md#create-an-api-key)) |
| How do machines join? | With a pool token or an Admin's approval, never with database credentials. Engines answer only gateways ([How machines join](network.md#how-machines-join)) |
| Who reads which documents? | Access groups on people and keys decide, for models that answer from documents ([Access groups](accounts.md#access-groups)) |

## Network

| Question | Answer |
|---|---|
| Which ports does it need? | Four zones and their ports: [Trust zones](network.md#trust-zones) |
| What leaves the network? | Only the calls the Network policy allows: Open, Allowlist or Offline. Every destination is listed ([What leaves your network](network.md#what-leaves-your-network)) |
| Does it send data to its developers? | Anonymous usage counts once a day, on by default, off with one setting. Never prompts, data or names ([Usage statistics](usage-statistics.md)) |
| Does it run with no internet access? | Yes ([Air-gapped installs](../install/air-gapped.md)) |
| What does the browser enforce? | Every response carries a Content Security Policy: scripts, styles, fonts and requests come from minibrain itself, no other site can frame its pages or keep a handle on its window, and pages may not use the camera, microphone, location, payments or USB devices. Answers from `/api`, `/v1` and `/mcp` carry `Cache-Control: no-store`, so neither the browser nor a proxy keeps a copy. Over HTTPS, including through a [listed proxy](accounts.md#client-addresses-behind-a-proxy), responses also set Strict-Transport-Security for a year |

## Evidence

| Question | Answer |
|---|---|
| What is recorded? | Sign-ins and changes to accounts, policies, models, deployments, keys, machines and encryption, in an append-only, hash-chained log you can verify and send to a SIEM ([Audit log](audit.md)) |
| Which rules can Admins set and lock? | [Policies](policies.md), each lockable from `minibrain.yaml` or the environment |
| What is in a release? | Software bills of materials, vulnerability and licence checks, and Sigstore signatures with build provenance ([Supply chain](supply-chain.md), [Verify a release](../install/verify-release.md)) |
| Which algorithms does it use? | Only ones FIPS 140-3 approves, through OpenSSL or the `cryptography` library ([FIPS-approved algorithms](encryption.md#fips-approved-algorithms)) |

## What minibrain leaves to you

| Left to you | What to do |
|---|---|
| TLS at the edge | The coordinator and gateways serve plain HTTP: put a TLS proxy or load balancer in front of them |
| Database encryption | minibrain does not encrypt SQLite or Postgres: use an encrypted volume or your database's storage encryption ([What is encrypted](encryption.md#what-is-encrypted)) |
| Working copies on GPU machines | Workers, engines and gateways keep plain copies of what they pull: put those folders on an encrypted volume ([Workers, engines and gateways](encryption.md#workers-engines-and-gateways)) |
| SAML | minibrain speaks OpenID Connect only; a SAML provider goes through a broker ([SAML providers](accounts.md#saml-providers)) |
| A validated FIPS mode | The algorithms are FIPS-approved, but a mode with validated modules is not part of this release |

Report a vulnerability in private, on
[GitHub](https://github.com/getminibrain/minibrain/security/advisories/new).
