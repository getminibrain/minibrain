---
title: Encryption at rest
description: What minibrain encrypts on disk and in buckets, what it leaves to you, and how other machines read it.
sidebar:
  order: 5
---

Encryption at rest is on by default. Each file the coordinator stores gets its own random 256-bit data key, and that
key is wrapped by a master key kept elsewhere: a local key file made on first start, HashiCorp Vault Transit, a PKCS#11
HSM or AWS KMS ([Key providers](key-providers.md)).

<img class="docs-shot dark:sl-hidden" data-path="/settings/encryption" src="../assets/screenshots/encryption-light.webp" alt="Settings › Encryption: the local key file as the master key provider, its current key version, and the Check now, Encrypt existing files and Rotate master key buttons">
<img class="docs-shot light:sl-hidden" data-path="/settings/encryption" src="../assets/screenshots/encryption-dark.webp" alt="Settings › Encryption: the local key file as the master key provider, its current key version, and the Check now, Encrypt existing files and Rotate master key buttons">

**Settings › Encryption** picks the provider and tests it before saving, lists key versions and how many files use
each, and runs checks, rotations and the encryption of older files. It needs the Admin role, and every change is
audited.

## What is encrypted

| Kept by the coordinator | Encrypted | Notes |
|---|---|---|
| Uploads, dataset versions, adapters, job logs | Yes, in the local folder and in an S3 bucket | Encrypted before they are sent: the bucket holds only ciphertext |
| Staging databases built from uploads (`<home>/staging`) | Yes | Built in a private temporary folder; the plaintext is removed at once |
| Base model files in an S3 bucket | Yes | Like any other artifact |
| Connection secrets, OpenTelemetry collector headers, saved Playground chats | Yes | One value at a time, each bound to its row |
| Gateway and worker tokens, the engine token key, the engine CA key, a bucket secret saved in the UI | Yes, in the database | Shared by every coordinator. Token copies sit in `<home>/secrets` (mode 0600) for a gateway or worker on the same machine |
| The database (SQLite or Postgres) | No | It holds [kept request inputs and answers](policies.md#request-logs): put SQLite on an encrypted volume, or use Postgres with storage encryption |
| Base model files on the coordinator's disk (`<home>/models`, folder storage) | No | Public weights. Imported private weights are not encrypted either |

The coordinator never writes decrypted copies. Queries, previews, diffs and the gateway's prompt context read the
encrypted files a chunk at a time, at a small CPU cost ([Performance](#performance)).

A source file or document over 1 MiB, uploaded through the UI or `/api`, waits in the system temp folder (`TMPDIR`)
until the coordinator encrypts it. Only minibrain's account can open that file, and it leaves the folder's listing
as soon as it is made. Put the temp folder on an encrypted volume or tmpfs too.

## Workers, engines and gateways

Training, evaluation and serving read plain files, and those machines hold no master key. The coordinator decrypts what
a worker or engine pulls, and the machine keeps plain working copies in `<home>/worker`, `<home>/worker/models`,
`<home>/engines`, `<home>/gateway` and `<home>/models`.

:::caution
Put those folders on an encrypted volume or tmpfs. They are caches and can be wiped at any time.
:::

- A worker's outputs are encrypted the moment the coordinator stores them.
- Run the channel to the coordinator over HTTPS ([TLS](network.md#tls)). Prompts between gateways and engines on other
  machines travel over TLS ([Engine TLS](network.md#engine-tls)).

### Base weights from a bucket

With S3 storage, machines download base model files from the bucket, not through the coordinator:

1. The machine asks the coordinator for a base model over its authenticated channel.
2. The coordinator answers, not cacheable, with each file's path, size and SHA-256, a presigned link and the file's
   data key, unwrapped with the master key. A presigned link is a URL the coordinator signs with the bucket's keys:
   it opens that one object, for 15 minutes, on the configured endpoint only.
3. The machine downloads the object, decrypts it chunk by chunk, and checks size and SHA-256 before moving it into its
   working copy. A changed byte, chunk or header fails.

The machine never holds the bucket's keys or the master key. A data key opens one file, stays in memory and is never
written to disk; a verify job gets its links and keys on standard input.

## How a file is encrypted

- AES-256-GCM over 1 MiB chunks, each with its own nonce and tag, under a data key for this file only, so a nonce
  never repeats under a key.
- Reordering, dropping, duplicating or appending chunks, truncating the file, or changing its header fails
  authentication.
- A 4 KiB header holds the wrapped data key in two slots, so a rotation replaces it with no moment where a crash leaves
  the file unreadable.
- The wrapped key is bound to its file: a header copied onto another file does not open it.
- Files without the header are read as plaintext, so files from before encryption stay readable.

Content hashes stay over the plaintext: an artifact's ID is the SHA-256 of its plain bytes. Identical files are stored
once, and model cards and AI-BOMs keep hashes you can check against your own copies. The hash reveals only what the
content-addressed file name already did.

## What a read checks

Every read of an encrypted file authenticates each chunk it reads, as above. On top of that, a file's SHA-256 is
checked against its ID, encrypted or not, so a file swapped for another or stripped of its encryption fails with an
error that names the artifact:

- The first read of a file in a coordinator, worker or engine process hashes it as the bytes stream: the error comes
  in place of the file's last bytes, and nothing is cached or sent whole before the check passes. A read that starts
  further on, as DuckDB does at the end of a dataset version's Parquet file, hashes the bytes before it first.
- Once a file passes, the process remembers it by what shows it has not changed since: in a folder, the file's inode,
  size, and modification and change times; in a bucket, the object's ETag, version ID, last-modified time and size,
  which every ranged read must still match. Later reads skip the hash while those stay the same. Any change, a new
  object or a write in place, means the next read hashes the file again, and a read of a folder file that skipped the
  hash fails if the file changes under it.
- Up to 4,096 files are remembered, in memory only: after a restart, the first read hashes again.
- Encrypted files are hashed too: their encryption refuses changed, reordered, dropped or added chunks, cut files,
  changed headers and other files' headers, but not new bytes encrypted with the file's own data key, and a machine
  that downloads base weights from a bucket is given those keys.
- The chat template of a GGUF base model in a bucket is read from the file's header. An unencrypted GGUF is hashed
  whole before its header is used. An encrypted one is checked only by its encryption, so that reading a template
  does not download the whole model.
- A request that reads a file that fails the check answers 409, with `detail` naming what the file holds (a dataset
  version, a source, a version's weights) and the first 12 characters of its ID, `artifact` with the whole ID, and
  `repair` with the API path that repairs it when there is one. The server log has the full reason.
- Storing the same content again replaces a damaged copy instead of keeping it, so saving the same rows or uploading
  the same file again repairs it. A dataset version also repairs from its sources
  ([Dataset versions](../build/data.md#dataset-versions)).

## FIPS-approved algorithms

Each algorithm minibrain's code chooses is one FIPS 140-3 approves, run by OpenSSL or the `cryptography` library.
minibrain implements no cryptography itself:

| Use | Algorithm |
|---|---|
| Files and secrets at rest | AES-256-GCM |
| Content hashes, model files, audit chain | SHA-256 |
| CSRF tokens, engine call tokens | HMAC-SHA256 |
| Local passwords | PBKDF2-HMAC-SHA256 |
| Engine certificates | ECDSA P-256 with SHA-256 |
| TLS to engines, S3, Iceberg, OIDC providers, Vault and the SIEM | OpenSSL, through Python's `ssl` and DuckDB's httpfs. Between minibrain's own processes it settles on AES-256-GCM |

- minibrain's code uses no MD5, SHA-1, BLAKE2, ChaCha20, scrypt, bcrypt or argon2. `scripts/check_crypto.py` fails any
  change that adds them.
- OpenSSL agrees the TLS cipher suite with the other side. A server that prefers ChaCha20-Poly1305, which FIPS
  140-3 does not approve, can get it from OpenSSL's default list. With OpenSSL's FIPS provider in force, it is not
  offered.
- Near-duplicate detection uses MinHash, a non-cryptographic hash for matching rows only.
- Delta Lake tables are read only from server folders because DuckDB's Delta reader brings its own TLS
  ([TLS in DuckDB extensions](network.md#tls-in-duckdb-extensions)).
- minibrain is ready for a validated OpenSSL. A FIPS mode with validated modules is not part of this release.

## Turn it off or on later

:::caution
Set the master key to Off (`MINIBRAIN_POLICY_ENCRYPTION=off`) only for several coordinators that do not share a key
file yet. New files are then written unencrypted; connection secrets and other sealed settings still use the local key
file.
:::

When encryption is turned on again, new files are encrypted and older ones stay readable. To encrypt the older ones
without downtime, run `minibrain keys encrypt-existing` or click **Encrypt existing files**
([Rotate, check and encrypt older files](key-providers.md#rotate-check-and-encrypt-older-files)).

## Performance

Apple M1 Pro, `cryptography` 50.0.2 on OpenSSL 4.0.3, a 1 GiB file of random bytes on the local SSD, best of two runs:

| Operation | Plaintext | Encrypted |
|---|---|---|
| Store: read, SHA-256, write | 1,009 MB/s | 712 MB/s |
| Read, first in a process: read, SHA-256 | 2,100 MB/s | 1,600 MB/s |
| Read again, file unchanged | 16,900 MB/s | 4,700 MB/s |
| AES-256-GCM alone, in memory, 1 MiB chunks | | 4,349 MiB/s encrypt, 2,104 MiB/s decrypt |

Memory stays flat: chunks are processed one at a time, and random reads keep at most 8 decrypted chunks per open file.
The first query on a dataset version in a process hashes its whole file first: a page of an 82 MB encrypted dataset
version takes about 80 ms then, and 16 ms after.
