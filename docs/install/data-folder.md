---
title: Where data lives
description: The home folder minibrain writes to, what each part holds, and how to back it up and restore it.
sidebar:
  order: 10
---

minibrain keeps everything it writes in one home folder: the database, keys, base models, datasets, adapters and
logs. Know where it is before you back up, move or upgrade an install.

## The home folder

| Install | Folder |
|---|---|
| Native | `~/.minibrain`, or the folder `MINIBRAIN_HOME` names |
| Docker and Compose | `/data` in the container: the `minibrain-data` volume |

In Docker, a bind mount in place of the volume must be writable by uid 1000, the container's user:
`sudo chown -R 1000:1000 /srv/minibrain-data`.

## What is inside

| Path | Holds | Back up |
|---|---|---|
| `minibrain.db` | Metadata in SQLite, unless `MINIBRAIN_DATABASE_URL` points at Postgres. It also holds the tokens and the bucket's secret key, encrypted under the master key | Yes |
| `keys/` | The local master key for encryption at rest | Yes, apart from the data |
| `secrets/` | Copies of the gateway and worker tokens and the engine token key, for a gateway or worker on the same machine. The database holds them, encrypted; the coordinator writes the copies on start. Keep it private | Only what the database does not hold yet |
| `models/` | Downloaded and imported base models when storage is local; with a bucket, working copies | Yes, when storage is local |
| `artifacts/` | Uploads, dataset versions, adapters and logs, encrypted, when storage is local | Yes |
| `minibrain.yaml` | Optional settings that provision the install ([Configuration](configuration.md)) | Yes |
| `backups/` | Copies of the SQLite database the coordinator takes before it migrates it, the last three ([Upgrades](upgrades.md#the-backup-before-migrating)) | Copy one elsewhere for a disk failure |
| `cache/`, `staging/`, `work/` | Unpacked artifacts, DuckDB databases built from uploads, job scratch space | No: rebuilt on use |
| `gateway/`, `engines/`, `worker/` | Copies kept by the gateway, the engines and the worker | No: fetched again |
| `duckdb/extensions/` | Installed DuckDB extensions | No: installed again |
| `huggingface/` | The Hugging Face cache, in Docker. Native installs use `~/.cache/huggingface` | No |

## Keep metadata in Postgres

By default the metadata is in SQLite, `minibrain.db` in the home folder. To keep it in Postgres instead, install the
`postgres` extra (the Docker image has it) and set:

```sh
export MINIBRAIN_DATABASE_URL=postgresql+psycopg://user:password@host/db
```

`minibrain backup` dumps it with `pg_dump` ([Postgres](#postgres)).

SQLite is enough for one coordinator: only the coordinator writes to the database, and the gateways and engines serve without it. Use
Postgres to run more than one coordinator ([More than one coordinator](production.md#more-than-one-coordinator)). minibrain is tested on
SQLite and Postgres only.

## Keep artifacts in a bucket

With local storage, base models and artifacts stay under the home folder. To keep them in S3-compatible storage
instead, set the bucket under **Settings** › **Storage**, or in the `storage:` section of `minibrain.yaml`
([Configuration](configuration.md)). Keep versioning on in the bucket, so a restore can find objects deleted after a
backup.

## Keep the master key apart

`keys/` holds the local master key that encrypts artifacts at rest. Back it up, but store it apart from the data: a
copy of the data with its key is readable to anyone who holds both. With Vault, an HSM or a cloud KMS, the key stays
there instead ([Key providers](../security/key-providers.md)).

## See what uses space

**Infrastructure › Storage** shows where the space goes, to every role; deleting is for admins.

- **Disks on the coordinator**: each disk minibrain uses, what minibrain keeps on it and what is left.
- **What's using it**: minibrain's files and records by what they belong to, such as base models, dataset versions,
  adapters and exports, job logs and checkpoints, uploads and the database. Open a group for its biggest items and
  what uses each.
- **Free up space**: what could go without breaking any model, dataset or source, each with why: a base model no
  model is built on, that judges and checks nothing and is not deployed; dataset versions no model version trained on
  and that are not the dataset's latest; uploads no dataset or index reads, leaving out demo data, which deletes from **Data** like any source
  ([Demo data](../guides/data.md#demo-data)); and the logs and checkpoints of jobs that finished
  over 7 days ago. Each item is deleted on its own page, which refuses anything in use. **Delete logs** removes those
  job logs at once; the jobs' results, versions and history stay, and a retry starts from the beginning.
- **Disks on other machines**: each worker's and engine's disks as it last reported them, with its cache of model
  copies and downloads, which it can fetch again.

**Settings › Storage › Job logs** › **Keep job logs for** removes the logs and training checkpoints of finished jobs
after that many days, 30 by default; 0 keeps them. Queued and running jobs keep theirs, and models, adapters and
datasets are never touched.

**Infrastructure › Storage › Locations** lists where each kind of file and record lives: the database (an SQLite file
or Postgres), base model files, dataset versions, and uploads, adapters and results, each in a folder or an S3 bucket,
with a button that copies its full path.

## Back up

`minibrain backup` writes one archive of what a restore needs, while the coordinator keeps running. Run it on the coordinator's machine as
the user the coordinator runs as:

```sh
minibrain backup
minibrain backup --output /backups/minibrain-$(date +%F).tar
docker exec minibrain minibrain backup --output - > minibrain-backup.tar
docker compose exec -T minibrain minibrain backup --output - > minibrain-backup.tar
```

The first writes `minibrain-backup-<time>.tar` in the current folder. `--output -` writes the archive to standard
output and the summary to standard error. A name ending in `.gz` or `.tgz` compresses it; encrypted files do not
compress, so that mostly shrinks the database. The summary names the release, the schema revision, how many files it
holds and what it left out.

The master key stays out of the archive unless you pass `--with-master-key`. The summary ends with one line saying
so and where the key is, such as `The master key is not in the archive: it is /data/keys/master.key, and a restore
needs it.`: keep a copy of that file apart from the archive.

Both commands start with one line naming the release and the home folder they work on, on standard error. In a
terminal they show a progress bar with the share done, the size and the speed while the archive is written or read;
piped or run from cron they print no progress, only that line and the summary.

### What the archive holds

| In the archive | Holds |
|---|---|
| `manifest.json` | The first file: the minibrain release, the database's schema revision, SQLite or Postgres, the storage bucket and where the master key lives |
| `database/minibrain.db` | A copy of SQLite, taken with its online backup API |
| `database/minibrain.dump` | With Postgres instead: `pg_dump --format=custom` |
| `home/keys/` | The local master key, only with `--with-master-key` |
| `home/artifacts/` | Uploads, dataset versions, adapters and job logs in the folder, still encrypted |
| `home/models/` | Base model files on the coordinator's disk, only with `--with-base-models` |
| `home/secrets/` | Only token files the database does not hold yet: the coordinator moves them into the database when it starts |
| `config/minibrain.yaml` | The settings file, from `MINIBRAIN_CONFIG` or the home folder |
| `SHA256SUMS` | The last file: the SHA-256 of every other file, in the format `sha256sum -c` reads |

It holds no decrypted data: artifacts stay encrypted, and the tokens, connection secrets and the bucket's secret key
stay encrypted in the database. The database itself is not encrypted, as on disk
([What is encrypted](../security/encryption.md#what-is-encrypted)). The master key stays out by default: keep a copy
of it apart (a password manager, Vault or KMS) and put it back before the coordinator starts, or the stored connection secrets
and provider keys cannot be read. `--with-master-key` puts it in the archive; then anyone who holds the archive can
read everything, so store it as carefully as the key itself. With Vault, an HSM or KMS the key stays there, and the archive
holds only older local key versions, if any.

Not in it: the folders minibrain rebuilds ([above](#what-is-inside)); the database copies the coordinator keeps in `backups/`; base models, unless `--with-base-models` (after a
restore, **Download missing** on **Models** downloads them all again: each keeps its source, revision and SHA-256); base models an admin pointed at a folder
outside the home folder, which the summary names; and everything in a bucket. The manifest records the bucket: keep
versioning on there, so objects deleted after the backup can still be found.

### While the coordinator runs

The coordinator can keep running during a backup. The database copy is one consistent snapshot: SQLite's online backup, or one
Postgres snapshot that `pg_dump` and the manifest both read. Artifact and model files never change once written; the
backup links each one before and after the snapshot, so a file deleted while it runs stays in the archive. Anything
after the snapshot, such as new uploads, finished jobs and audit events, is in the next backup.

### Postgres

With Postgres, `minibrain backup` runs `pg_dump` and `minibrain restore` runs `pg_restore`. Install the PostgreSQL
client tools at the server's major version or later: `postgresql-client` on Debian and Ubuntu
(`postgresql-client-17` from apt.postgresql.org for a server newer than the distribution's), `libpq` on Homebrew.
Without them, both commands name what to install and stop. The Docker image does not include them: with Postgres,
run `minibrain backup` from a native install of the same release on the Docker host, with `MINIBRAIN_HOME` set to the
volume's folder (`docker volume inspect minibrain-data`) and the same `MINIBRAIN_DATABASE_URL`.

## Restore

`minibrain restore` checks an archive and restores it into an empty home folder and database:

```sh
minibrain restore minibrain-backup-20261127-220000.tar
docker run --rm -i -v minibrain-restored:/data ghcr.io/getminibrain/minibrain:cuda restore - < minibrain-backup.tar
```

1. Stop the coordinator, or install the release on a new machine. Do not start it first: a home folder or database that already
   holds data is refused.
2. Run `minibrain restore` with the same `MINIBRAIN_HOME`, `MINIBRAIN_DATABASE_URL` and `MINIBRAIN_CONFIG` the coordinator will
   use. It refuses a backup whose schema is newer than this release, a backup of SQLite into Postgres or the other
   way round, and any archive whose files do not match `SHA256SUMS`; then nothing is changed.
3. It checks everything before it writes anything: the archive, the schema version and the master key. It
   unpacks into a staging folder in the home folder and, with SQLite, opens every stored secret of the staged copy
   with the master key. Only when every check passes does it move the files in.
   - A backup made without the master key needs the key first: put it in `<home>/keys/master.key` (or set
     `MINIBRAIN_MASTER_KEY_FILE`) before you run `minibrain restore`. Without it, the restore stops at once and says
     where the key goes and where it was on the install that made the backup.
   - When a step fails, it removes the staging folder and names the step: `minibrain restore: checking the master key
     failed: …; nothing was changed`. A failure while moving the files in puts back everything it moved. Run the same
     command again once the cause is fixed; it needs no `--force`.
   - Then it prints what it restored and what the backup did not hold, and the audit chain check. A broken chain exits
     with code 1.
4. Start the coordinator. It migrates a backup from an older release forward. Run `minibrain keys status` to check every file.

`--force` restores over existing data: it moves the home folder's parts and the SQLite file it replaces into
`<home>/.before-restore-<time>`, and with Postgres it drops every table in the database first. Delete that folder once
The coordinator runs. Machines that joined the coordinator keep working: their approvals, pool tokens and the gateway token are in the
backup. Everything after the backup is gone; a SIEM keeps the audit events it received.

Rolling back an upgrade: [Upgrades](upgrades.md#roll-back).
