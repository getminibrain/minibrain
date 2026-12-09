---
title: Where data lives
description: The home folder minibrain writes to, what each part holds, and how to back it up and restore it.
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
| `cache/`, `staging/`, `work/` | Unpacked artifacts, DuckDB databases built from uploads, job scratch space | No: rebuilt on use |
| `gateway/`, `engines/`, `worker/` | Copies kept by the gateway, the engines and the worker | No: fetched again |
| `duckdb/extensions/`, `pii/` | Installed DuckDB extensions and names models | No: installed again |
| `huggingface/` | The Hugging Face cache, in Docker; native installs use `~/.cache/huggingface` | No |

## Keep metadata in Postgres

Metadata is in SQLite by default. For Postgres, install the `postgres` extra (the Docker image has it) and set:

```sh
export MINIBRAIN_DATABASE_URL=postgresql+psycopg://user:password@host/db
```

SQLite is enough for one coordinator: only the coordinator writes to the database, and gateways and engines serve
without it. Postgres is for more than one coordinator
([More than one coordinator](production.md#more-than-one-coordinator)). minibrain is tested on SQLite and Postgres only.

## Keep artifacts in a bucket

With local storage, base models and artifacts stay in the home folder. For S3-compatible storage, set the bucket under
**Settings** › **Storage**, or in the `storage:` section of `minibrain.yaml` ([Configuration](configuration.md)). Keep
versioning on in the bucket, so a restore can find objects deleted after a backup.

## Keep the master key apart

`keys/` holds the local master key that encrypts artifacts at rest. Back it up, but store it apart from the data: a
copy of the data with its key is readable by anyone who holds both. With Vault, an HSM or a cloud KMS, the key stays
there ([Key providers](../security/key-providers.md)).

## See what uses space

**Infrastructure** › **Storage** shows where the space goes, to every role; deleting is for admins.

<img class="dark:sl-hidden" src="../assets/screenshots/storage-light.webp" alt="Infrastructure › Storage: the coordinator's disks, what minibrain keeps on them by kind, and the disks of the other machines">
<img class="light:sl-hidden" src="../assets/screenshots/storage-dark.webp" alt="Infrastructure › Storage: the coordinator's disks, what minibrain keeps on them by kind, and the disks of the other machines">

| Section | Shows |
|---|---|
| **Disks on the coordinator** | Each disk minibrain uses, what minibrain keeps on it and what is left |
| **What's using it** | Files and records by what they belong to: base models, dataset versions, adapters and exports, job logs and checkpoints, uploads, the database. Open a group for its biggest items |
| **Free up space** | What can go without breaking a model, dataset or source, each with why, and **Delete logs** for jobs that finished over 7 days ago |
| **Disks on other machines** | Each worker's and engine's disks as last reported, with copies it can fetch again |
| **Locations** | Where the database, base models, dataset versions and artifacts live, folder or bucket, with a copy button |

Each item is deleted on its own page, which refuses anything in use. **Settings** › **Storage** › **Job logs** ›
**Keep job logs for** deletes the logs and checkpoints of finished jobs after that many days, 30 by default; 0 keeps
them.

## Back up

`minibrain backup` writes one archive of what a restore needs, while the coordinator runs. Run it on the coordinator's
machine as the coordinator's user:

```sh
minibrain backup
minibrain backup --output /backups/minibrain-$(date +%F).tar
docker exec minibrain minibrain backup --output - > minibrain-backup.tar
```

The first writes `minibrain-backup-<time>.tar` in the current folder; `--output -` writes to standard output. It ends
with a summary: the release, the schema revision, how many files, what it left out, and where the master key is:

```text
The master key is not in the archive: it is /data/keys/master.key, and a restore needs it.
```

| Option | Does |
|---|---|
| `--output FILE` | The archive; `-` for standard output. A name ending in `.gz` or `.tgz` compresses it, which mostly shrinks the database |
| `--with-master-key` | Puts the local master key in the archive. Anyone who holds the archive can then read everything |
| `--with-base-models` | Copies downloaded base models; without it, **Download missing** on **Models** downloads them again after a restore |

The database copy is one consistent snapshot, and artifact files never change once written, so the coordinator keeps
running and serving. What happens after the snapshot is in the next backup.

### What the archive holds

| In the archive | Holds |
|---|---|
| `manifest.json` | First: the release, the schema revision, SQLite or Postgres, the bucket and where the master key lives |
| `database/minibrain.db` or `database/minibrain.dump` | SQLite through its online backup, or Postgres through `pg_dump --format=custom` |
| `home/artifacts/` | Uploads, dataset versions, adapters and job logs in the folder, still encrypted |
| `home/keys/` | The local master key, only with `--with-master-key` |
| `home/models/` | Base models on the coordinator's disk, only with `--with-base-models` |
| `home/secrets/` | Token files the database does not hold yet |
| `config/minibrain.yaml` | The settings file |
| `SHA256SUMS` | Last: the SHA-256 of every other file, as `sha256sum -c` reads it |

- Nothing in it is decrypted: artifacts, tokens and connection secrets stay encrypted. The database itself is not
  encrypted, as on disk ([What is encrypted](../security/encryption.md#what-is-encrypted)).
- Not in it: the folders minibrain rebuilds ([above](#what-is-inside)), `backups/`, base models in a folder outside
  the home folder (the summary names them), and everything in a bucket.

### Postgres

With Postgres, `minibrain backup` runs `pg_dump` and `minibrain restore` runs `pg_restore`. Install the PostgreSQL
client tools at the server's major version or later: `postgresql-client` on Debian and Ubuntu, `libpq` on Homebrew.
Without them, both commands name what to install and stop.

The Docker image has no client tools. Run `minibrain backup` from a native install of the same release on the Docker
host, with `MINIBRAIN_HOME` set to the volume's folder (`docker volume inspect minibrain-data`) and the same
`MINIBRAIN_DATABASE_URL`.

## Restore

`minibrain restore` checks an archive and restores it into an empty home folder and database:

```sh
minibrain restore minibrain-backup-20261127-220000.tar
docker run --rm -i -v minibrain-restored:/data ghcr.io/getminibrain/minibrain:cuda restore - < minibrain-backup.tar
```

1. Stop the coordinator, or install the backup's release or a later one on a new machine, without starting it: a home
   folder or database that holds data is refused.
2. With a backup made without the master key, put the key at `<home>/keys/master.key`, or set
   `MINIBRAIN_MASTER_KEY_FILE`.
3. Run `minibrain restore` with the `MINIBRAIN_HOME`, `MINIBRAIN_DATABASE_URL` and `MINIBRAIN_CONFIG` the coordinator
   will use.
4. Start the coordinator. It migrates a backup from an older release forward. `minibrain keys status` checks every
   file.

The restore prints what it restored, what the backup did not hold and the audit chain check, then
`Start the coordinator with minibrain serve`. Machines that joined keep working: their approvals and tokens are in the
backup. Everything after the backup is gone; a SIEM keeps the audit events it received.

- It checks before it writes: the archive against `SHA256SUMS`, the schema version (newer than this release is
  refused, and so is SQLite into Postgres or the other way round) and every stored secret against the master key.
  Only then does it move the files in.
- A failed step names itself and changes nothing: `minibrain restore: checking the master key failed: …; nothing was
  changed`. Fix the cause and run the same command again.
- A broken audit chain or a secret the key cannot open exits with code 1.
- `--force` restores over existing data: it moves the parts it replaces into `<home>/.before-restore-<time>`, and with
  Postgres it drops every table first. Delete that folder once the coordinator runs.

Rolling back an upgrade: [Upgrades](upgrades.md#roll-back).
