---
title: Backup and restore
description: Back up a running install to one archive with minibrain backup, and restore it into an empty one.
sidebar:
  order: 17
---

`minibrain backup` writes one archive of what a restore needs: the database, the artifacts in the home folder and the
settings file. `minibrain restore` puts it into an empty install.

## Back up

Run `minibrain backup` on the coordinator's machine as the coordinator's user. The coordinator keeps serving while it
runs:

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
  encrypted, as on disk ([What is encrypted](../operate/encryption.md#what-is-encrypted)).
- Not in it: the folders minibrain rebuilds ([What is inside](data-folder.md#what-is-inside)), `backups/`, base models
  in a folder outside the home folder (the summary names them), and everything in a bucket.

### Postgres

With Postgres, `minibrain backup` runs `pg_dump` and `minibrain restore` runs `pg_restore`. Install the PostgreSQL
client tools at the server's major version or later: `postgresql-client` on Debian and Ubuntu, `libpq` on Homebrew.
Without them, both commands name what to install and stop.

The Docker image has no client tools. Run `minibrain backup` from a native install of the same release on the Docker
host, with `MINIBRAIN_HOME` set to the volume's folder (`docker volume inspect minibrain-data`) and the same
`MINIBRAIN_DATABASE_URL`.

## Restore

:::caution
Restore only archives you made. An archive holds the whole install, including who its Admins are and which identity
provider, proxy and master key it trusts, so whoever hands you one controls the install you restore it into. With
Postgres the dump runs as SQL in your database, with the rights of the account in `MINIBRAIN_DATABASE_URL`.
:::

`minibrain restore` checks an archive and restores it into an empty home folder and database:

```sh
minibrain restore minibrain-backup-20261127-220000.tar
docker run --rm -i -v minibrain-restored:/data ghcr.io/getminibrain/minibrain:cuda restore - < minibrain-backup.tar
```

1. Stop the coordinator, or install the backup's release or a later one on a new machine, without starting it: a home
   folder or database that holds data is refused, and so is a SQLite database a running minibrain has open.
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
- It places only files a backup holds: artifacts under their IDs, the master key file, minibrain's own secret files
  and, under `models/`, the files a model import keeps (`.safetensors`, `.gguf`, the tokenizer and config files). Any
  other file stops the restore before it writes.
- When it places the archive's `minibrain.yaml`, it prints the settings in it that decide who and what the install
  trusts: the master key provider and its library, sign-in, roles and proxy settings, and the Network policy, with any
  secret in them shown as `[redacted]`. Read them before you start the coordinator.
- A failed step names itself and changes nothing: `minibrain restore: checking the master key failed: …; nothing was
  changed`. Fix the cause and run the same command again.
- A broken audit chain or a secret the key cannot open exits with code 1.

:::caution
`--force` restores over existing data: it moves the parts it replaces into `<home>/.before-restore-<time>`, and with
Postgres it copies the database with `pg_dump`, drops every table and restores the archive's, putting the copy back if
that restore fails. Delete that folder once the coordinator runs.
:::

Rolling back an upgrade: [Upgrades](upgrades.md#roll-back).
