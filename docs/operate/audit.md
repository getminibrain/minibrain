---
title: Audit log
description: What minibrain records, how the hash chain shows tampering, retention, and export to files or a SIEM.
sidebar:
  order: 7
---

The audit log records who changed what on the install, and when: sign-ins, accounts, policies, models, deployments,
keys, machines and encryption. Events are append-only and hash-chained, so an edit or a deletion shows. Admins read it
under **Settings › Audit log**.

:::note[At a glance]
- `minibrain audit verify` checks the hash chain.
- Every event is kept by default.
:::

<img class="docs-shot dark:sl-hidden" data-path="/settings/audit" src="../assets/screenshots/audit-log-light.webp" alt="Settings › Audit log: search and filters above the events, each with its time, actor, action and target">
<img class="docs-shot light:sl-hidden" data-path="/settings/audit" src="../assets/screenshots/audit-log-dark.webp" alt="Settings › Audit log: search and filters above the events, each with its time, actor, action and target">

## What an event holds

| Field | Value |
|---|---|
| Time | When it happened, UTC |
| Actor | A person, `command line`, the system, or `unknown` for a failed sign-in before the person is known |
| IP address | The client address, when known |
| Action | Such as `policy.update` or `model.delete` |
| Target | What was acted on |
| Detail | For a change, the value before and after. Values under secret names show as `[redacted]` everywhere |

- A change made with an API key names the key's creator as actor, and adds `key` (its ID), `key_name`, `via` (`mcp`
  or `api`) and `sign_in: api_key` to the detail ([MCP server](../api/mcp.md)).
- Reading the log is recorded as `audit.view`, at most once an hour per person; every export as `audit.export`, with
  its filters.

## Sign-in events

| Action | When | Detail |
|---|---|---|
| `auth.sign_in` | Someone signs in | `sign_in`: `local` (a password), `oidc` or `proxy`. For single sign-on and proxy people, `role`; `no_role` when no group maps to one; `email_unverified` when the provider's email was dropped as unverified |
| `auth.sign_in_failed` | A sign-in ends without a session | `reason` in words. For single sign-on also `code`: `denied`, `refused`, `sign_in_there` or `unavailable` (the provider said no), `unreachable`, `misconfigured` (issuer or client secret), `unverified` (ID token), `expired` or `mismatch` (another browser finished it), `no_code`, `turned_off` |
| `account.provider_role` | A single sign-on or proxy person's role changes with their groups or email at the provider | `from`, `to`, the groups now sent, `sign_in`. The actor is the person |
| `auth.trust_email` | The first start after `auth.oidc.trust_email` changed | `from`, `to`. The actor is the system |

- A failed single sign-on names the person only once their ID token has verified; before that the actor is `unknown`.
- No event holds a token, a sign-in code or the provider's error text; the server log keeps that.
- Attempts beyond 30 per address in 5 minutes, those an account's wait refuses, and those refused while the server is
  checking 4 other passwords get no event, so one address adds at most 30 failed sign-ins in 5 minutes
  ([Passwords](accounts.md#passwords)).

## Download events

| Action | When | Detail |
|---|---|---|
| `artifact.download` | Someone downloads a stored file from `GET /api/artifacts/{id}`: an adapter, full weights, a dataset version, a source file or a job log. At most once an hour per person and file | `kind`, `name`, `size_bytes`; the target is the file's SHA-256 |
| `version.export_download` | Someone downloads a version's merged export, every time | `name`, `format`, `sha256`, `size_bytes` |
| `diagnostics.download` | An Admin downloads the support zip from **Settings › This install › Download diagnostics**, every time | `name`, `size_bytes` |

## Browse and export

1. Open **Settings › Audit log**.
2. Narrow with **Search**, **Area**, **Actor** and **Time range**.
3. Click an event for its detail, sequence number and hashes.
4. Click **Export › CSV** or **Export › JSONL** for the filtered events.

The API does the same: `GET /api/audit/export?format=jsonl`.

## The hash chain

The leader coordinator seals new events about once a second. Each gets the next sequence number (`seq`), the previous
event's hash (`prev_hash`) and its own `hash`: SHA-256 over its fields and that previous hash. The chain follows commit
order and skips nothing.

It shows any edit, deletion or insertion inside the retained log, and deletions at either end.

:::caution
The chain uses no key, so on its own it cannot show someone with database write access rewriting every hash from the
event they changed onwards. A copy kept elsewhere is the witness: the copy in your SIEM (your security team's log
system), or an earlier export, stops matching from the rewritten event on. Turn on
[SIEM export](#send-events-to-a-siem) for that reason.
:::

### Check the chain

| How | When |
|---|---|
| Automatically, on the leader | New events every hour. The whole chain on the first check, in the 03:00 local hour once 12 hours have passed since the last full check, and at least every 36 hours |
| **Settings › Audit log › Audit integrity** | Shows the last result. **Verify again** checks every event now |
| `GET /api/audit/chain` | The same report |
| `minibrain audit verify` | Exits 1 on a break. `--json` prints the report as JSON; `--file export.jsonl` checks an unfiltered JSONL export instead of the database |

A check walks events in `seq` order and reports the first break: an event whose fields no longer match its hash, one
that does not link to the event before it, a missing `seq`, events minibrain did not seal, or a newest event that does
not match the chain's recorded end.

### When the chain breaks

Each break is recorded as `audit.chain_broken`. Home shows "Audit log integrity broken at #N", and **Audit integrity**
lists it under **Breaks** for good.

1. Compare the events with your SIEM's copy or an earlier export to see what changed.
2. Click **Acknowledge…** and write what you found and did.

The alert clears, the break stays in the list, and your note is recorded as `audit.chain_break_acknowledged`.

### Check events without minibrain

`hash` is the lowercase hex SHA-256 of a JSON object with these keys, as ASCII with keys sorted at every level, no
whitespace and non-ASCII characters escaped as `\uXXXX`: Python's
`json.dumps(fields, sort_keys=True, separators=(",", ":"))`.

| Key | Value |
|---|---|
| `seq` | Sequence number, from 1 |
| `prev_hash` | The previous event's `hash`; 64 zeros for `seq` 1 |
| `at` | UTC time with six fractional digits and `Z`, as `2026-11-03T12:34:56.123456Z` |
| `actor`, `ip`, `action`, `target` | As recorded; `ip` is `null` when not recorded |
| `actor_id` | The acting person's account ID; `null` for the system, the command line, API keys and failed sign-ins |
| `detail` | The detail with secrets as `[redacted]`, as the API and exports show it |

The row ID is not hashed, so the chain survives a copy into another database. The redacted detail is what is hashed,
so every export and SIEM message can be checked on its own.

## Retention

**Audit log retention**, under **Settings › Audit log › Audit retention**, keeps every event by default.

:::caution
A number of days deletes older events for good; most standards (PCI DSS, SOC 2, ISO 27001) expect at least 365.
Export first if you need a copy.
:::

The hourly prune keeps the chain checkable:

- It deletes sealed events up to the newest one that, with every event before it, is past the period. It never deletes
  an unsealed event, nor, with SIEM export on, one the SIEM has not received.
- It writes an `audit.prune` event with `cut_seq` and `cut_hash`, the last deleted event's `seq` and `hash`, chained
  like any other.
- Checks then start at the oldest remaining event, which must link to `cut_hash`.

## Send events to a SIEM

Needs: the Admin role, and a syslog receiver.

1. Open **Settings › Audit log › Audit log export**.
2. **SIEM export**: **TLS**, **TCP** or **UDP**.
3. **SIEM host**, and **SIEM port** (0 uses 6514 for TLS, 514 otherwise).
4. **SIEM CA bundle**: a PEM file on the server, or empty for the system's CAs.

Or set it in `minibrain.yaml`, which locks it:

```yaml title="minibrain.yaml"
policy:
  siem_protocol: tls
  siem_host: siem.corp.example
  siem_port: 6514
  siem_ca_bundle: /etc/minibrain/siem-ca.pem
```

The leader sends every sealed event, in `seq` order, to that one address. The network policy does not apply. The first
time export is on, the whole retained log goes, oldest first.

| What | How |
|---|---|
| Format | RFC 5424 syslog, facility 13 (log audit), severity 5 (notice): PRI `<109>`. Timestamp is the event time, app name `minibrain`, MSGID the action, structured data `[origin software="minibrain" swVersion="…"]`, message the event as ASCII-only JSON: the hashed fields plus `id` and `hash` |
| TLS, TCP | RFC 5425 and octet-counting framing (RFC 6587). TLS 1.2 or later through OpenSSL, checking certificate and host name |
| UDP | RFC 5426, one message per datagram. No delivery check: events can be lost without notice |
| Batches | Up to 500 events per fresh connection. minibrain closes its side and waits up to 2 seconds for the receiver to close before counting the batch as sent |
| Restarts | A restart or new leader resumes at the next event. A batch that fails midway is sent again whole, so the SIEM may see an event twice, with the same `seq` and `hash` |
| Outages | Retried every 15 seconds; events wait in the database. **Audit integrity** shows the error and the backlog, and Home shows "Audit events are not reaching the SIEM" |
| Slow receivers | Events waiting over 15 minutes raise "N audit events have waited over 15 minutes for the SIEM" on Home |
