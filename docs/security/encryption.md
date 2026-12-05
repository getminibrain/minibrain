---
title: Encryption at rest
description: What minibrain encrypts on disk and in buckets, what it leaves to you, and how other machines read encrypted files.
sidebar:
  order: 4
---

Encryption at rest is on by default. The files the coordinator keeps for you (uploads, dataset versions, adapters, job logs,
staging databases, and base model files when Storage is an S3 bucket) are each encrypted with their own random 256-bit
data key, and that data key is wrapped by a master key kept somewhere else: a local key file made on first start,
HashiCorp Vault Transit, a PKCS#11 HSM or AWS KMS ([Key providers](key-providers.md)).

**Settings › Security › Encryption at rest** picks the provider and tests it before saving, lists the key versions and
how many files use each, and runs checks, rotations and the encryption of older files. Everything there is
admin-only and audited, and locked when `minibrain.yaml` (`policy:`) or `MINIBRAIN_POLICY_<NAME>` sets it.

## What is encrypted

| Kept by the coordinator | Encrypted | Notes |
|---|---|---|
| Uploads, dataset versions, adapters and job logs | Yes, in the local folder and in an S3 bucket | The bucket only ever holds ciphertext: files are encrypted before they are sent |
| Staging databases built from uploads (`<home>/staging`) | Yes | Built in a private temporary folder, encrypted, and the plaintext removed straight away |
| Base model files in an S3 bucket | Yes | Each file is encrypted like any other artifact |
| Connection secrets, OpenTelemetry collector headers, saved Playground chats | Yes, with the same master key | Encrypted one value at a time, each bound to its row |
| Gateway and worker tokens, the engine token key, a bucket's secret key saved in the UI | Yes, in the database, with the same master key | Every coordinator on the database reads the same ones. The coordinator keeps copies of the tokens in `<home>/secrets`, mode 0600, for a gateway or worker on its machine |
| The database (SQLite or Postgres) | No | It holds the request inputs and answers kept for the models you choose: put SQLite on an encrypted volume, or use Postgres with storage encryption |
| Base model files on the coordinator's disk (`<home>/models`, when Storage is the folder) | No | Public weights; imported private weights are not encrypted by minibrain either |

The coordinator never writes decrypted copies of these files. Queries, previews, diffs and the gateway's prompt context read the
encrypted files directly, decrypting a chunk at a time; the data sandbox still refuses every path it was not given.
The cost is a little CPU per read ([Performance](#performance)) instead of a decrypted cache on disk.

## Workers, engines and gateways

Training, evaluation and serving read plain files, and those machines hold no master key. The coordinator decrypts an artifact
when a worker or engine pulls it, and the machine keeps plain working copies of what it uses in its own home:
`<home>/worker`, `<home>/worker/models`, `<home>/engines`, `<home>/gateway` and `<home>/models`.

- Put those folders on an encrypted volume, or tmpfs, on GPU machines. They are caches and can be wiped at any time.
- A worker's outputs are encrypted the moment the coordinator stores them.
- Run the channel to the coordinator over HTTPS ([TLS](network.md#tls)).
- Prompts and answers between gateways and engines on other machines travel over TLS, with certificates from the coordinator's
  engine CA ([Engine TLS](network.md#engine-tls)). The CA's private key is kept in the database, encrypted under the
  master key like the shared tokens; each engine's key stays in its own memory.

### Base weights from a bucket

With Storage on S3, base model files stay encrypted in the bucket and machines download them from there, not
through the coordinator:

1. The machine asks the coordinator for a base model over its authenticated channel.
2. The coordinator answers, marked not to be cached, with each file's path, size and SHA-256, a presigned download link valid
   for 15 minutes for the configured endpoint only, and the file's data key, which the coordinator unwraps with the master key.
3. The machine downloads the object, decrypts it chunk by chunk, checks the plaintext's size and SHA-256, and only
   then moves it into its working copy. A changed byte, chunk or header fails, and the file is refused.

The machine never holds the bucket's keys or the master key. A data key opens one file only, stays in memory and is
never written to disk; a verify job gets its links and keys on standard input, not in its job file. The channel to
The coordinator carried these files' plaintext before, so it carries nothing new.

## How a file is encrypted

- AES-256-GCM over 1 MiB chunks, each with its own nonce and tag, under a data key used for this one file only, so
  a nonce never repeats under a key.
- Reordering, dropping, duplicating or appending chunks, cutting the file anywhere, or changing its header all fail
  authentication.
- A 4 KiB header holds the wrapped data key in two slots, so a rotation can replace it without a moment where a crash
  leaves the file unreadable.
- The wrapped data key is bound to its file: a header copied onto another file does not open.
- Files without the header are read as plaintext, so files written before encryption at rest stay readable.

Content hashes stay over the plaintext: an artifact's ID is still the SHA-256 of its plain bytes. Identical uploads
and dataset versions are still stored once, a re-saved version still matches its earlier copy, and model cards and
AI-BOMs keep hashes you can check against your own files. The hash reveals only what any copy of the same content
would hash to, which the content-addressed file name already revealed.

## FIPS-approved algorithms

Every cryptographic step in minibrain, at rest and elsewhere, uses an algorithm FIPS 140-3 approves, through OpenSSL
or the `cryptography` library and never code of its own:

| Use | Algorithm |
|---|---|
| Files and secrets at rest | AES-256-GCM |
| Content hashes, model files, audit chain | SHA-256 |
| Session CSRF tokens, engine call tokens | HMAC-SHA256 |
| Local passwords | PBKDF2-HMAC-SHA256 |
| TLS to engines, S3, Iceberg, OIDC providers and the SIEM | OpenSSL, through Python's `ssl` and DuckDB's httpfs |

MD5, SHA-1, BLAKE2, ChaCha20, scrypt, bcrypt and argon2 are not used; MinHash for near duplicates is not security
and is marked so. Every change is checked for them before it is merged. Delta Lake tables read only from folders on
the server because DuckDB's Delta reader brings its own TLS, outside OpenSSL
([TLS in DuckDB extensions](network.md#tls-in-duckdb-extensions)). This makes minibrain ready for a validated
OpenSSL; a FIPS mode with validated modules is not part of this release.

## Turn it off or on later

Set the master key to Off (`MINIBRAIN_POLICY_ENCRYPTION=off`) only for an install with several coordinators that do not
share a key file yet. While it is off, new files are written unencrypted; connection secrets and other encrypted
settings still use the local key file.

Turned on again, every new file is encrypted, and files stored while it was off stay readable as they are. Encrypt
them when convenient, without downtime, with `minibrain keys encrypt-existing` or **Encrypt existing files**
([Rotate, check and encrypt older files](key-providers.md#rotate-check-and-encrypt-older-files)).

## Performance

Measured on an Apple M1 Pro (macOS, `cryptography` 50.0.2 on OpenSSL 4.0.3) with a 1 GiB file of random bytes,
reading and writing the local SSD, best of two runs:

| Operation | Plaintext | Encrypted |
|---|---|---|
| Store: read, SHA-256, write | 1,009 MB/s | 712 MB/s |
| Read: read, SHA-256 | 1,929 MB/s | 1,427 MB/s |
| AES-256-GCM alone, in memory, 1 MiB chunks | | 4,349 MiB/s encrypt, 2,104 MiB/s decrypt |

Memory stays flat: chunks are encrypted and decrypted one at a time, and random reads keep at most 8 decrypted chunks
per open file.
