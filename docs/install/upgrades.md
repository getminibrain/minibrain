---
title: Upgrades
description: Install a new minibrain release on the coordinator and on every machine that joined it, keep the data, and roll back if needed.
sidebar:
  order: 11
---

An upgrade installs a new minibrain release on the coordinator and on every machine that joined it, keeps the data, and migrates
the database when the coordinator starts. The coordinator copies a SQLite database first, on its own; Postgres keeps its own backups. A
machine on another release than the coordinator is turned away until it is upgraded too. Going back means putting that copy back
and running the release you had.

An upgrade stops the coordinator for as long as the restart takes. On one machine it restarts `minibrain serve` and every
process it runs, so inference stops too. With gateways and engines on other machines,
inference keeps going from the gateways' saved configuration
([How serving works](../reference/how-serving-works.md)). Not built: rolling upgrades of the coordinator without downtime, and a
downgrade command.

:::caution
Upgrades start from 0.1.1. A database made by 0.1.0 predates the current migrations and cannot be upgraded: start
0.1.1 or later on a new home folder and database.
:::

## Check the running version

| Where | Shows |
|---|---|
| The menu under your name | **What's new**, such as `v0.1.2`, for anyone signed in |
| **Settings** › **This install** › **Software** | The `minibrain` row and the **Build** commit (admins) |
| **Infrastructure** › **Machines**, a machine's **Versions** | Each library on that machine beside the coordinator's |

From a shell: `uv tool list`, `pip show minibrain` in the virtual environment, or for Docker:

```sh
docker exec minibrain python -c "import importlib.metadata as m; print(m.version('minibrain'))"
```

## Read the release notes

Each [GitHub Release](https://github.com/getminibrain/minibrain/releases) carries notes: the install and verify
commands for that version, then every change since the previous release, breaking changes first. Read the notes of
every release between yours and the one you install; the coordinator applies the migrations in between in order. Check
`minibrain.yaml` against them: the coordinator stops on a value it rejects and names the key, and logs a key it no longer knows
as a warning ([Configuration](configuration.md)).

**What's new** in the menu under your name shows the highlights of the release you run
([See what's new](#see-whats-new)); **Full changelog** there opens the [changelog](https://getminibrain.com/docs/changelog)
on getminibrain.com. Each release lists its highlights, then what was added, changed and fixed, the breaking changes
to act on before you upgrade, and the security fixes, with a link to its GitHub release.

## The backup before migrating

When the coordinator starts on a release whose migrations the database has not had yet, it copies the database before it changes
anything, and says where in one line:

```text
minibrain: backed up the database before migrating it to v0.2.1: /home/me/.minibrain/backups/minibrain-before-upgrade-20261203-171500.db
```

- It is the SQLite database alone, copied with SQLite's online backup API as `minibrain backup` copies it: one file
  that opens on its own. Migrations change only the database; artifacts, base models, the master key and
  `minibrain.yaml` stay as they are, so the copy leaves them out.
- It goes to `backups/` in the home folder. The coordinator keeps the last three and deletes older ones; other files there are
  left alone. Each is about the size of the database. It sits on the same disk as the data: for a disk failure, copy it
  elsewhere.
- Nothing is copied when there is nothing to migrate: a new install, a restart on the same release, or a release
  without new migrations.
- Every command that opens the database does the same before migrating it: `minibrain serve`, `minibrain coordinator`
  and the `admin`, `audit`, `config`, `keys` and `extensions` commands. `minibrain restore` migrates what it restored
  without another copy, as the archive it read is one. Workers, gateways and engines never open the database.

If the copy fails, the coordinator migrates nothing and stops with the reason and what to do:

```text
minibrain: the backup before migrating the database from revision 0037 to v0.2.1 failed, so nothing was migrated: [Errno 28] No space left on device. …
```

Fix the cause, such as a full disk, and start again. To go on without it, copy the database file yourself with the coordinator
stopped, then start the coordinator once with `MINIBRAIN_UPGRADE_BACKUP=0`: it migrates without a copy and says so in its first
line. Leave the variable out again afterwards, so the next upgrade is backed up.

With Postgres (`MINIBRAIN_DATABASE_URL`), the coordinator makes no copy and never refuses to migrate. It says so and migrates:

```text
Postgres: minibrain does not back up the database before migrating; use your database's own backups
```

Back it up the way you back up the server, with snapshots or point-in-time recovery, before you start the new release.

## Upgrade the coordinator

1. Read the release notes. To shorten the stop, pull the new image or download the release first.
2. Stop the coordinator. With several coordinators on Postgres, stop all of them: migrations are not yet written for two releases to
   share one database.
3. With Postgres, back the database up with its own tools ([above](#the-backup-before-migrating)). With SQLite, the coordinator
   copies it on start. To keep a backup off the machine as well, run `minibrain backup`
   ([Back up](data-folder.md#back-up)); it never migrates the database.
4. Install the new release the way you installed the old one (below). The installer checks the signature when cosign
   is installed; otherwise [verify the release](verify-release.md) first.
5. Start the coordinator. It copies the database (SQLite), then migrates it before it listens
   ([What happens on start](#what-happens-on-start)). With several coordinators, start one, wait until `/readyz` answers,
   then start the others: they find nothing to migrate.
6. Check `curl -s http://127.0.0.1:8000/healthz`, the version beside **What's new** in the menu under your name and the
   log. A release with a new DuckDB needs that version's extensions: the image carries them; a native install runs
   `minibrain extensions install`.
7. Upgrade the machines that joined the coordinator ([below](#upgrade-machines-that-joined-the-coordinator)).

### Installer

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
curl -LsSf https://getminibrain.com/install.sh | MINIBRAIN_VERSION=<version> sh
```

It checks the wheel's SHA-256 and reinstalls minibrain over the old one. With `--docker` it only pulls the new image:
replace the container as under Docker.

### uv, uvx and pip

```sh
uv tool upgrade minibrain
uvx --refresh --python 3.12 minibrain serve
uvx --python 3.12 minibrain@<version> serve
pip install --upgrade minibrain
```

Run `pip` inside the virtual environment, and name extras again: `pip install --upgrade 'minibrain[postgres]'`.

### Docker and Compose

After stopping the coordinator; the last line is the Compose equivalent:

```sh
docker pull ghcr.io/getminibrain/minibrain:<version>-cuda
docker rm minibrain
docker run -d --name minibrain --restart unless-stopped --stop-timeout 30 --gpus all --shm-size 8g \
  -p 127.0.0.1:8000:8000 -v minibrain-data:/data ghcr.io/getminibrain/minibrain:<version>-cuda
docker compose pull && docker compose up -d
```

Keep every flag of your own `docker run` and change only the tag; the CPU image's tag is `<version>`
([Docker](docker.md#image-tags)). With Compose and a release pinned in `.env`, set `MINIBRAIN_IMAGE` to the new tag
first; a local build is `docker compose up -d --build` ([Docker Compose](compose.md)). The copy of the database lands
in the volume, under `/data/backups`.

## What happens on start

- The coordinator copies the SQLite database when it has migrations to apply
  ([The backup before migrating](#the-backup-before-migrating)), then runs every migration between the database's revision and the new release's before it listens, on SQLite and
  Postgres alike, then checks `minibrain.yaml`. `/healthz` answers once all are done. A migration that fails stops the coordinator
  with the error in its log: [roll back](#roll-back).
- An older release refuses a database a newer one migrated, with `Can't locate revision identified by '…'`.
- Workers, standalone gateways and engines never open the database, so they run no migrations.
- The coordinator extends the leases of running jobs when it starts, so jobs on other machines carry on.

While the coordinator is down:

| Part | Does |
|---|---|
| UI, `/api`, new jobs, deploys, API key changes | Wait for the coordinator |
| The gateway, worker and engines of `minibrain serve` | Keep running while its supervisor restarts the coordinator; the gateway answers from its last configuration |
| Standalone gateways (`minibrain gateway`) | Serve from the last config they saved; keep up to 10,000 request log entries and send them when the coordinator is back |
| Reference-model routes, `/v1/feedback` and retrieval for models that answer from documents, on every gateway | Need the coordinator: reference-model routes answer 502 and feedback 503; a model that must search its documents answers 503 with `Retry-After`, one that may answer without them does |
| Engines on other machines | Keep serving; an adapter they have not loaded yet waits for the coordinator |
| Workers on other machines | Keep running their jobs, retry the coordinator every 30 s at most, and send the jobs' events later |
| Jobs the coordinator runs: downloads, imports, SQL and reference models | Stop with the coordinator and are retried |
| Jobs on the worker `minibrain serve` starts | Keep running, and send their events when the coordinator is back |

## See what's new

The first time the coordinator starts on a newer release, admins get one notification: "minibrain is updated to v0.1.3: see
what's new". It comes once per release, never on a fresh install's first start nor when going back to an older
release, and clears with **✕** like any finished notification. Mute it under **Settings** › **Preferences** ›
**Notifications** › **The install** › **Updates**.

Its action, and **What's new** in the menu under your name, open a dialog with up to five highlights of the release
you run, each a card with a title, a sentence and, for most, a screenshot in your theme. Under them one line counts
the rest of the release, such as "59 added, 38 fixed, and 10 breaking changes". The highlights and their screenshots
ship inside that release, so the dialog works offline and never fetches anything. A pre-release, such as `0.3.0rc1`,
shows the changes waiting for the next stable release. **Full changelog** opens every change on getminibrain.com in a
new tab.

## Machines on another release

Every worker, standalone gateway and engine runs the coordinator's minibrain release. The release must match exactly, `0.2.1`
with `0.2.1`, ignoring a build tag such as `+cu132`; a patch release or a release candidate counts as another
release. Releases stay 0.x, and any of them may change what the coordinator and the machines say to each other.

Each machine sends its release with every call to the coordinator. The coordinator turns away one on another release, after checking its
token, when it joins and on every call after: each check-in, job heartbeat and engine announcement, and each
gateway's configuration poll. The answer names both releases and what to do:

```text
minibrain worker: the coordinator refused this machine: this worker runs minibrain 0.2.0 and the coordinator runs 0.2.1: install minibrain 0.2.1 on this machine and start the worker again (…)
```

| Part | When the coordinator refuses it |
|---|---|
| Worker | Stops with that line. A job it was running stops and is retried once its lease runs out ([Pause, cancel and retry](../guides/training.md#pause-cancel-and-retry)) |
| Standalone gateway | Keeps serving the last configuration it saved and logs `the coordinator refused this gateway: …` at each poll. It gets no new models or keys, and its request logs wait, until it is upgraded |
| Engine | Keeps serving the models it has loaded and logs `the coordinator refused this engine: …` |

A machine on 0.1.2 or older does not send its release. The coordinator still refuses such a worker from the versions it reports;
it cannot tell such a gateway or engine apart, so upgrade them right after the coordinator.

Library versions other than minibrain's are compared and flagged, not refused ([Version drift](machine-health.md#version-drift)).

## Upgrade machines that joined the coordinator

Upgrade the coordinator first, then each machine. Between the two, the coordinator refuses the machines still on the old release
([above](#machines-on-another-release)), so drain a machine before you upgrade the coordinator when it runs work you want to
finish. For each worker machine:

1. In **Infrastructure** › **Machines**, open the machine and click **Drain**. Its jobs finish and no new one starts
   there; each engine keeps serving until another machine in the pool has its model ready. A model no other machine
   can take keeps serving here and stops with the worker ([Machine health](machine-health.md)).
2. Wait for "Drained: nothing runs here and it takes no new work. Safe to remove."
3. Upgrade the coordinator if you have not, then stop `minibrain worker`, upgrade it the same way as the coordinator, and start it with the
   same command. It keeps its approval in `<home>/worker/approval.json`, or joins again with its token
   ([Add machines](machines.md)). A drained machine stays drained across the restart.
4. Click **Undrain**. Its **Versions** table shows the coordinator's release.

Restart standalone gateways one at a time behind the load balancer; each reads its saved config at start and answers
`/readyz` with it. A worker's engines restart with it; gateways fail over to replicas on other machines.

## Roll back

There is no downgrade command: migrations only run forward. To go back, put back the database the coordinator copied before it
migrated, and run the release you had. Artifacts need nothing: migrations do not touch them, and the older release
reads them as it did.

1. Stop the coordinator (every coordinator) and the machines you upgraded.
2. Install the older release: the installer with `MINIBRAIN_VERSION=<version>`,
   `uv tool install --python 3.12 'minibrain==<version>'`, `pip install 'minibrain==<version>'`, or the older image
   tag.
3. Put the copy back as the database file, keeping the upgraded one aside. Delete the upgraded database's `-wal` and
   `-shm` files with it, or SQLite would apply them to the copy:

   ```sh
   cd ~/.minibrain && mv minibrain.db minibrain-upgraded.db && rm -f minibrain.db-wal minibrain.db-shm && cp -p backups/minibrain-before-upgrade-20261203-171500.db minibrain.db
   docker run --rm -v minibrain-data:/data alpine sh -c 'cd /data && mv minibrain.db minibrain-upgraded.db && rm -f minibrain.db-wal minibrain.db-shm && cp -p backups/minibrain-before-upgrade-20261203-171500.db minibrain.db'
   ```

   The second line is for Docker; `cp -p` keeps the file's owner, the container's user. With `MINIBRAIN_DATABASE_URL`
   naming another SQLite file, put the copy there instead. With Postgres, restore the server's own backup.
4. Start the coordinator on the older release, then the machines on the same release.

What a rollback covers: the database as it was the moment before the migration. Everything written to it since is
lost: jobs, trained versions, deploys, request logs and audit events since the upgrade (a SIEM keeps the events it
received). Files written since, such as adapters of versions trained after the upgrade, stay on disk or in the bucket,
unused. Use the release you had, or a newer one that still knows that schema. minibrain's tests put the copy taken
before upgrading the previous release's database back and check that it is at that release's schema with its rows and
that no artifact moved; they do not run the older release itself.
