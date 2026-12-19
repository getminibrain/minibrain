---
title: Production checklist
description: What to have in place before a minibrain install goes live, each item linked to the page that sets it up.
sidebar:
  order: 20
---

Go through this list before real traffic reaches an install. Each item links to the page that sets it up. The steps
to build the layout are in [Deploy in production](production.md); this page checks the result.

## Layout

- [ ] One minibrain release on every machine, pinned to its version ([Deploy in
  production](production.md#before-you-start)).
- [ ] Metadata in Postgres, not SQLite ([Keep metadata in Postgres](data-folder.md#keep-metadata-in-postgres)).
- [ ] Artifacts in an S3-compatible bucket with versioning on ([Keep artifacts in the
  bucket](production.md#4-keep-artifacts-in-the-bucket)).
- [ ] Gateways behind a load balancer, apart from the coordinator ([Start the
  gateways](production.md#6-start-the-gateways)).
- [ ] GPU machines joined to pools, with no **Version drift** under **Infrastructure › Machines** ([Version
  drift](machine-health.md#version-drift)).
- [ ] For high availability, more than one coordinator, and machines spread over zones ([More than one
  coordinator](production.md#more-than-one-coordinator), [Zones](machines.md#zones)).

## Network and access

- [ ] TLS in front of the coordinator and the gateways; workers given the coordinator's `https://` address
  ([TLS](../operate/network.md#tls)).
- [ ] The TLS proxy's address in `server.trusted_proxies`, so the sign-in limits count each person
  ([Client addresses behind a proxy](../operate/accounts.md#client-addresses-behind-a-proxy)).
- [ ] With sign-in through a reverse proxy, only that proxy reaches the coordinator's port, and nothing else connects
  from the addresses in `auth.proxy.addresses` ([Sign in through a reverse
  proxy](../operate/accounts.md#sign-in-through-a-reverse-proxy)).
- [ ] The names people and tools use in `server.hosts`, so a request for any other name is refused; needed when
  `auth.proxy` trusts an address on the coordinator's machine ([Names minibrain answers
  to](../operate/accounts.md#names-minibrain-answers-to)).
- [ ] Only the ports each zone needs are open, and nothing else reaches the GPU machines ([Trust
  zones](../operate/network.md#trust-zones)).
- [ ] The proxy in front of gateways and coordinators caps request bodies too, no lower than minibrain: 8 MiB for
  `/v1`, 32 MiB for the Playground and a gateway's request logs, 16 MiB for the rest, more only for uploads
  ([Bodies are read only for known callers](../operate/network.md#bodies-are-read-only-for-known-callers)).
- [ ] **Engine TLS** stays on under **Settings › Network**, unless a service mesh with mutual TLS carries the traffic
  between gateways and GPU machines ([Engine TLS](../operate/network.md#engine-tls)).
- [ ] GPU machines and coordinator machines have no other interactive accounts: engine servers listen on the machine
  itself ([Engines answer only gateways](../operate/network.md#engines-answer-only-gateways)).
- [ ] The Network policy set to Allowlist or Offline if the install must not reach the internet ([What leaves your
  network](../operate/network.md#what-leaves-your-network)).
- [ ] Where the internet is reached only through a proxy, `MINIBRAIN_OUTBOUND_PROXY` set on the coordinator and on
  workers ([Through a proxy](../operate/network.md#through-a-proxy)).
- [ ] On Kubernetes, `networkPolicy.enabled`, with the ingress controller, Prometheus and each egress minibrain needs
  listed ([Network policy](kubernetes.md#network-policy)).
- [ ] Sign-in through your identity provider, and roles mapped from its groups ([Single sign-on with
  OIDC](../operate/accounts.md#single-sign-on-with-oidc), [Roles](../operate/accounts.md#roles)).
- [ ] A cap on API key lifetime ([API key expiry](../operate/policies.md#api-key-expiry)).

## Data protection

- [ ] The master key outside the data: Vault, an HSM, AWS KMS, or a key file mounted from your secret store ([Key
  providers](../operate/key-providers.md)).
- [ ] The database on an encrypted volume or with storage encryption, and the coordinator's temp folder and the GPU
  machines' working folders on encrypted volumes or tmpfs ([What is
  encrypted](../operate/encryption.md#what-is-encrypted), [Workers, engines and
  gateways](../operate/encryption.md#workers-engines-and-gateways)).
- [ ] The master key file and every secret mounted as a file (`*_FILE`) readable only by minibrain's account ([Local key
  file](../operate/key-providers.md#local-key-file)).
- [ ] Request log retention set, and request inputs and answers kept only for the models that need them ([Request
  logs](../operate/policies.md#request-logs)).
- [ ] Usage statistics left on or turned off, as your policy requires ([Usage
  statistics](../operate/usage-statistics.md#turn-them-off)).
- [ ] Labelling and distillation use reference models whose terms allow training on their answers ([Provider
  terms](../build/distillation.md#provider-terms)).
- [ ] Database connections use minibrain's own read-only account: without `FILE` on MySQL, and without superuser,
  `pg_read_server_files`, `pg_execute_server_program`, `pg_signal_backend` or dblink rights on PostgreSQL
  ([Connections](../build/data.md#connections)).

## Backups

- [ ] `minibrain backup` on a schedule, with the archive stored away from the install ([Back up](backup.md#back-up)).
- [ ] A restore tested on a spare machine, with the master key kept apart ([Restore](backup.md#restore)).
- [ ] Bucket versioning on, since the backup archive does not hold the bucket's files ([What the archive
  holds](backup.md#what-the-archive-holds)).

## Monitoring

- [ ] `/metrics` scraped by Prometheus, and the Grafana dashboard imported ([Metrics](../operate/metrics.md)).
- [ ] The alert rules loaded and routed to someone on call ([Alerts](../operate/alerts.md#load-the-rules)).
- [ ] JSON logs collected, or traces sent to your OpenTelemetry collector ([Logs](../operate/logs.md),
  [OpenTelemetry](../operate/opentelemetry.md)).
- [ ] Audit events sent to your SIEM ([Send events to a SIEM](../operate/audit.md#send-events-to-a-siem)).

## Releases

- [ ] Each release's signature and provenance checked before it is installed ([Verify a release](verify-release.md)).
  Machines that use the installer or `minibrain upgrade` have cosign, so the signature is checked there too
  ([What it does](installer.md#what-it-does)).
- [ ] An upgrade plan: read the release notes, upgrade the coordinator first, then the machines, and know how to roll
  back ([Upgrades](upgrades.md), [Roll back](upgrades.md#roll-back)).

## Last check

Run the checks at the end of [Deploy in production](production.md#check-the-result): health endpoints, the setup
page, every machine online, a model deployed and called through the gateways, and the gateways answering through a
coordinator restart.
