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
| Can a web page reach it under another name? | Not once `server.hosts` lists the names people and tools use: a request for any other name gets 421, so a page that points a name of its own at minibrain's address (DNS rebinding) reaches nothing. Empty by default ([Names minibrain answers to](accounts.md#names-minibrain-answers-to)) |
| Can outbound calls go through our proxy? | Yes: `MINIBRAIN_OUTBOUND_PROXY` carries reference models, upstream routes and downloads, once the policies allow each destination ([Through a proxy](network.md#through-a-proxy)) |
| What does the browser enforce? | Every response carries a Content Security Policy: scripts, styles, fonts and requests come from minibrain itself, no other site can frame its pages or keep a handle on its window, and pages may not use the camera, microphone, location, payments, or USB, serial or HID devices. Answers from `/api`, `/v1` and `/mcp` carry `Cache-Control: no-store`, so neither the browser nor a proxy keeps a copy. Over HTTPS, including through a [listed proxy](accounts.md#client-addresses-behind-a-proxy), responses also set Strict-Transport-Security for a year |

## Evidence

| Question | Answer |
|---|---|
| What is recorded? | Sign-ins and changes to accounts, policies, models, deployments, keys, machines and encryption, in an append-only, hash-chained log you can verify and send to a SIEM ([Audit log](audit.md)) |
| Which rules can Admins set and lock? | [Policies](policies.md), each lockable from `minibrain.yaml` or the environment |
| What is in a release? | Software bills of materials, vulnerability and licence checks, and Sigstore signatures with build provenance ([Supply chain](supply-chain.md), [Verify a release](../install/verify-release.md)) |
| Which algorithms does it use? | minibrain's code chooses only ones FIPS 140-3 approves, run by OpenSSL or the `cryptography` library. OpenSSL agrees each TLS cipher suite with the other side ([FIPS-approved algorithms](encryption.md#fips-approved-algorithms)) |

## Security model

Each role, key and machine is trusted with a set part of the install, and the server checks it on every call.

| Who | Trusted with | Not trusted with |
|---|---|---|
| Admin | The install: accounts, roles, policies, encryption, machines, storage, connections, provider keys and the addresses minibrain calls | Reading a stored secret back: no route returns one once it is set, to an Admin either |
| Builder | Every dataset, documents open to all or to their [access groups](accounts.md#access-groups), read-only SQL over sources, training, evaluation, deployments, GPU time and API keys | A shell on any machine, files outside the folders an Admin allows ([Policies](policies.md#the-policies)), stored secrets, Admin actions |
| Viewer | Models, scores, deployments, versions and jobs | Data rows, kept inputs and answers, changes to models, data and settings |
| API key | The models it is scoped to, acting as the person who created it with the lower of the two roles; `/api` only with MCP access ([Roles](accounts.md#roles)) | Other models, and more than its creator may do now |
| A joined machine | The data and weights of the jobs and engines the coordinator places in its pool ([What each credential reaches](network.md#what-each-credential-reaches)) | Other pools' data and weights, the gateway token, Admin actions |
| An engine | Its model's weights and adapters; it answers only calls that carry its pool's call token ([Engines answer only gateways](network.md#engines-answer-only-gateways)) | Calls from anyone without that token |
| The coordinator's machine | The database, the stored files and, with the local key file, the master key: minibrain's account there reads everything | |

- What a machine reports never places a model or picks the pool it runs in. Removing an approved machine ends its
  credential, its engines' tokens and its certificates; rotating a pool token ends the workers that joined with it
  ([How machines join](network.md#how-machines-join)).
- Each engine and job runs in its own process and, on NVIDIA machines, sees only the GPUs placement gave it. With **GPU
  sharing** on, several models and a training run can share one GPU: separate processes, but one GPU's memory and
  compute, with no hardware partition. Keep it off, the default, where models must not share a GPU
  ([GPU classes](../build/gpu-classes.md#rules)).
- Physical access, side channels, and the inside of vLLM, SGLang, llama.cpp and MLX are outside this model. minibrain
  chooses their versions and flags, and what reaches them.

### Text in prompts

A model's tokenizer reads certain strings, such as `<|im_end|>` or `<|start_header_id|>`, as control tokens: the marks
that end a turn, open a system, assistant or tool turn, or stop the answer. Only the chat template writes them. Text
that holds one is read as text, so it cannot end its own turn, open another or stop the answer. What the text says can
still sway the model, as any prompt can.

- What is covered: every message, tool definition and tool result in a chat call, the instructions and few-shot
  examples of a model, retrieved passages and your own passages, safety model checks, evaluation examples, and the
  rows a model is trained on, for every engine.
- What counts as a control token: every special token the model's tokenizer lists, and every other token it adds
  that its chat template writes, such as Qwen's `<tool_call>` and `<think>`. minibrain reads them from the model's
  own tokenizer files, or from the GGUF file on llama.cpp.
- How: an invisible zero-width space (U+200B) goes after the first character of each such string before the template
  runs. The model still reads the text, and training and serving treat it alike.
- The exception: a raw prompt to `/v1/completions` is sent as written, control tokens included, as it is your own
  layout ([Text completions](../api/text-completions.md#request)).

## How it is tested

| Check | Runs |
|---|---|
| Attack tests in `tests/security`: every route on every port is called with no credential, a `/v1` key, agent keys, Viewer and Builder sessions and each machine credential, and a route no test has classified fails the build. Other tests cover the SQL sandbox, file paths, machine reach, sessions, outbound addresses, secrets and control tokens in prompt text | On every code change, with the rest of the test suite |
| `tests/test_access.py` calls every `/api` route as each lower role and with keys that must not reach it | On every code change |
| A browser opens every page, fails on any Content Security Policy violation, dialog or request to another origin, and shows hostile names and model answers as text | On every code change |
| Ruff's security rules, the cryptography rules (`scripts/check_crypto.py`) and type checks | On every code change |
| Known vulnerabilities and licences of the Python and web dependencies | On every code change ([Supply chain](supply-chain.md)) |
| The wheel and the sdist hold only the files they ship on purpose | On every code change ([Package contents](supply-chain.md#package-contents)) |
| The release workflows are scanned for unsafe triggers, injected expressions and actions with advisories; the Dockerfile, Compose files and Helm chart for insecure settings | On every code change |
| The built package attacked as a running install: every route called with each kind of caller, the API fuzzed as an Admin and a Viewer key, headers and cookies checked, secrets searched for in its logs and files, and the UI scanned with OWASP ZAP | Before every release and nightly |
| Images scanned before they are published; every file and image signed, with SBOMs and build provenance | Each release ([Verify a release](../install/verify-release.md)) |

## What minibrain leaves to you

| Left to you | What to do |
|---|---|
| TLS at the edge | The coordinator and gateways serve plain HTTP: put a TLS proxy or load balancer in front of them |
| Database encryption | minibrain does not encrypt SQLite or Postgres: use an encrypted volume or your database's storage encryption ([What is encrypted](encryption.md#what-is-encrypted)) |
| Working copies on GPU machines | Workers, engines and gateways keep plain copies of what they pull: put those folders on an encrypted volume ([Workers, engines and gateways](encryption.md#workers-engines-and-gateways)) |
| SAML | minibrain speaks OpenID Connect only; a SAML provider goes through a broker ([SAML providers](accounts.md#saml-providers)) |
| A validated FIPS mode | minibrain's algorithms are FIPS-approved, but a mode with validated modules, which would also keep TLS to approved cipher suites, is not part of this release |
| Provider terms | OpenAI's, Anthropic's and Google's terms forbid training other models on their answers. minibrain warns where labelling or distillation would do so, and blocks nothing ([Provider terms](../build/distillation.md#provider-terms)) |

Report a vulnerability in private, on
[GitHub](https://github.com/getminibrain/minibrain/security/advisories/new).
