---
title: Where data lives
description: The home folder minibrain writes to, what each part holds, and how to keep parts of it elsewhere.
sidebar:
  order: 10
---

minibrain keeps everything it writes in one home folder: the database, keys, base models, datasets, adapters and
logs. Know where it is before you back up, move or upgrade an install.

| Install | Home folder |
|---|---|
| Native | `~/.minibrain`, or the folder `MINIBRAIN_HOME` names |
| Docker and Compose | `/data` in the container: the `minibrain-data` volume. A bind mount must be writable by uid 1000 |

## What is inside

| Path | Holds | Back up |
|---|---|---|
| `minibrain.db` | Metadata in SQLite, unless `MINIBRAIN_DATABASE_URL` names Postgres. Holds the tokens and the bucket's secret key, encrypted under the master key | Yes |
| `keys/` | The local master key for encryption at rest | Yes, apart from the data |
| `secrets/` | Copies of the gateway and worker tokens for processes on the same machine, written by the coordinator from the database | No: `minibrain backup` takes what the database lacks |
| `models/` | Base models, when storage is local; with a bucket, working copies | When storage is local |
| `artifacts/` | Uploads, dataset versions, adapters and logs, encrypted, when storage is local | Yes |
| `minibrain.yaml` | Optional settings ([Configuration](configuration.md)) | Yes |
| `backups/` | The last three copies of the SQLite database, taken before migrations ([Upgrades](upgrades.md#the-backup-before-migrating)) | Copy one elsewhere |
| `cache/`, `staging/`, `work/`, `gateway/`, `engines/`, `worker/`, `duckdb/extensions/`, `pii/` | Scratch space, working copies, installed DuckDB extensions and names models | No: rebuilt, fetched or installed again |
| `huggingface/` | The Hugging Face cache, in Docker; native installs use `~/.cache/huggingface` | No |

## Keep metadata in Postgres

Metadata is in SQLite by default. For Postgres, install the `postgres` extra (the Docker image has it) and set:

```sh
export MINIBRAIN_DATABASE_URL=postgresql+psycopg://user:password@host/db
```

SQLite is enough for one coordinator. Postgres is for more than one coordinator
([More than one coordinator](production.md#more-than-one-coordinator)). minibrain is tested on SQLite and Postgres only.

## Keep artifacts in a bucket

With local storage, base models and artifacts stay in the home folder. For S3-compatible storage, set the bucket under
**Settings › Storage**, or in the `storage:` section of `minibrain.yaml` ([Configuration](configuration.md)). Keep
versioning on in the bucket, so a restore can find objects deleted after a backup. Use a bucket or prefix that only
minibrain's access key can write to: a file changed by anyone else fails its SHA-256 check and stops whatever reads it.

The endpoint may be on this machine or your network, such as MinIO, but never a link-local address such as a cloud
metadata service (169.254.169.254).

## Keep the master key apart

`keys/` holds the local master key that encrypts artifacts at rest. Back it up, but store it apart from the data: a
copy of the data with its key is readable by anyone who holds both. With Vault, an HSM or a cloud KMS, the key stays
there ([Key providers](../operate/key-providers.md)).

## See what uses space

**Infrastructure › Storage** shows where the space goes. Every role can read it; only Admins delete.

<img class="docs-shot dark:sl-hidden" data-path="/infrastructure/storage" src="../assets/screenshots/storage-light.webp" alt="Infrastructure › Storage: the coordinator's disk and what minibrain keeps on it by kind, the disks of the other machines, What's using it and Free up space">
<img class="docs-shot light:sl-hidden" data-path="/infrastructure/storage" src="../assets/screenshots/storage-dark.webp" alt="Infrastructure › Storage: the coordinator's disk and what minibrain keeps on it by kind, the disks of the other machines, What's using it and Free up space">

On that page, **Free up space** lists what can go without breaking a model, dataset or source, each with why, and
has **Delete logs** for jobs that finished over 7 days ago.
**Settings › Storage › Job logs › Keep job logs for** deletes the logs and checkpoints of finished jobs after that
many days, 30 by default; 0 keeps them.

## Back up and restore

`minibrain backup` writes one archive of what a restore needs, and `minibrain restore` puts it into an empty install:
[Backup and restore](backup.md).
