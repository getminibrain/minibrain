---
title: Upgrades
description: Install a new minibrain release on the coordinator and every machine that joined it, keep the data, and roll back.
sidebar:
  order: 11
---

An upgrade installs a new release on the coordinator, then on every machine that joined it. The coordinator migrates
the database when it starts, after it copies a SQLite database on its own. Going back means putting that copy back and
running the release you had.

- The coordinator stops for as long as the restart takes. On one machine, `minibrain serve` restarts every process,
  so inference stops too. Gateways on other machines keep answering from their saved configuration.
- A machine on another release than the coordinator is turned away until it is upgraded too.
- There is no rolling upgrade of the coordinator and no downgrade command.

:::caution
Upgrades start from 0.1.1. A database made by 0.1.0 cannot be upgraded: start 0.1.1 or later on a new home folder and
database.
:::

## Upgrade the coordinator

1. [Read the release notes](#read-the-release-notes) of every release between yours and the new one.
2. Stop the coordinator. With several coordinators on Postgres, stop all of them: two releases cannot share one
   database.
3. With Postgres, back the database up with its own tools. With SQLite the coordinator copies it on start
   ([below](#the-backup-before-migrating)). For a backup off the machine too: [Back up](data-folder.md#back-up).
4. Install the new release the way you installed the old one (below).
5. Start the coordinator. With several, start one, wait until `/readyz` answers, then start the others.
6. Check `curl -s http://127.0.0.1:8000/healthz`, the log, and the version beside **What's new** in the menu under
   your name. On a native install, run `minibrain extensions install` when the release has a new DuckDB.
7. [Upgrade the machines](#upgrade-machines-that-joined-the-coordinator).

| Installed with | Upgrade |
|---|---|
| The installer | `curl -LsSf https://getminibrain.com/install.sh \| sh`, with `MINIBRAIN_VERSION=<version>` before `sh` to pin one. It checks the wheel's SHA-256 and reinstalls |
| `uv tool` | `uv tool upgrade minibrain` |
| `uvx` | `uvx --refresh --python 3.12 minibrain serve`, or `uvx --python 3.12 minibrain@<version> serve` |
| pip | `pip install --upgrade minibrain` in the virtual environment, naming extras again: `'minibrain[postgres]'` |
| Docker | Pull the new tag, `docker rm minibrain`, and `docker run` again with the same flags and the new tag ([Image tags](docker.md#image-tags)) |
| Compose | Set `MINIBRAIN_IMAGE` to the new tag if `.env` pins one, then `docker compose pull && docker compose up -d` |
| Helm | [Upgrade](kubernetes.md#upgrade) |

To check a release before you install it: [Verify a release](verify-release.md).

## Check the running version

<img class="dark:sl-hidden" src="../assets/screenshots/this-install-light.webp" alt="Settings › This install: the minibrain version, its build, the library versions, and where the home folder and database are">
<img class="light:sl-hidden" src="../assets/screenshots/this-install-dark.webp" alt="Settings › This install: the minibrain version, its build, the library versions, and where the home folder and database are">

| Where | Shows |
|---|---|
| The menu under your name | **What's new**, with the version, for anyone signed in |
| **Settings** › **This install** › **Software** | The **minibrain** version and the **Build** commit (Admin) |
| A machine's sheet, **Versions** | Each library on that machine beside the coordinator's |

From a shell: `uv tool list`, `pip show minibrain`, or in Docker
`docker exec minibrain python -c "import importlib.metadata as m; print(m.version('minibrain'))"`.

## Read the release notes

Each [GitHub Release](https://github.com/getminibrain/minibrain/releases) carries the install and verify commands
for that version, then every change since the previous release, breaking changes first. The
[changelog](https://getminibrain.com/docs/changelog) lists the same per release: highlights, then what was added,
changed and fixed, the breaking changes to act on, and security fixes.

Check `minibrain.yaml` against them: the coordinator stops on a value it rejects, naming the key, and logs a key it no
longer knows as a warning ([Configuration](configuration.md)).

## The backup before migrating

When the coordinator starts on a release with migrations the database has not had, it copies a SQLite database first:

```text
minibrain: backed up the database before migrating it to v0.2.1: /home/me/.minibrain/backups/minibrain-before-upgrade-20261203-171500.db
```

- The copy is the database alone, taken with SQLite's online backup: one file that opens on its own. Migrations change
  only the database, so artifacts, base models, the master key and `minibrain.yaml` need no copy.
- It goes to `backups/` in the home folder, which keeps the last three. It is on the same disk as the data: for a
  disk failure, copy it elsewhere.
- Nothing is copied when there is nothing to migrate. Every command that opens the database does the same; workers,
  gateways and engines never open it.

If the copy fails, nothing is migrated and the coordinator stops with the reason:

```text
minibrain: the backup before migrating the database from revision 0037 to v0.2.1 failed, so nothing was migrated: [Errno 28] No space left on device. …
```

Fix the cause and start again. Or copy the database file yourself with the coordinator stopped, and start once with
`MINIBRAIN_UPGRADE_BACKUP=0`; leave it out afterwards.

With Postgres the coordinator makes no copy and migrates, saying
`Postgres: minibrain does not back up the database before migrating; use your database's own backups`. Take a
snapshot or rely on point-in-time recovery before you start the new release.

## What happens on start

- The coordinator copies a SQLite database, runs every migration between its revision and the new release's, then
  checks `minibrain.yaml`, before it listens. `/healthz` answers once all are done.
- A migration that fails stops the coordinator with the error in its log: [roll back](#roll-back).
- An older release refuses a database a newer one migrated: `Can't locate revision identified by '…'`.
- The coordinator extends the leases of running jobs when it starts, so jobs on other machines carry on.

While the coordinator is down:

| Part | Does |
|---|---|
| UI, `/api`, new jobs, deploys, API key changes | Wait for the coordinator |
| The gateway, worker and engines of `minibrain serve` | Keep running while it restarts the coordinator; the gateway answers from its last configuration |
| Standalone gateways | Serve from their saved configuration, and keep up to 10,000 request log entries to send later |
| Reference-model routes, `/v1/feedback`, document search | Need the coordinator: routes answer 502 and feedback 503; a model that must search its documents answers 503 with `Retry-After` |
| Engines on other machines | Keep serving; an adapter not loaded yet waits |
| Workers on other machines | Keep running their jobs, retry every 30 seconds at most, and send the jobs' events later |
| Downloads, imports, SQL and reference-model jobs | Stop with the coordinator and are retried |

## See what's new

The first start on a newer release sends admins one notification: "minibrain is updated to v0.2.1: see what's new".
It comes once per release, not on a fresh install or a downgrade. Mute it under **Settings** › **Preferences** ›
**Notifications** › **The install** › **Updates**.

<img class="dark:sl-hidden" src="../assets/screenshots/whats-new-light.webp" alt="The What's new dialog: highlight cards, each with a screenshot and a short description">
<img class="light:sl-hidden" src="../assets/screenshots/whats-new-dark.webp" alt="The What's new dialog: highlight cards, each with a screenshot and a short description">

The notification, and **What's new** in the menu under your name, open up to five highlights of the release you run,
most with a screenshot, and one line that counts the rest, such as "59 added, 38 fixed, and 10 breaking changes". They
ship inside the release, so the dialog works offline. A pre-release shows the changes waiting for the next stable
release. **Full changelog** opens every change on getminibrain.com.

## Machines on another release

Every worker, standalone gateway and engine runs the coordinator's exact release, `0.2.1` with `0.2.1`, ignoring a
build tag such as `+cu132`. A patch release or a release candidate counts as another release.

Each machine sends its release with every call. The coordinator turns away one on another release when it joins and
on every call after, naming both releases:

```text
minibrain worker: the coordinator refused this machine: this worker runs minibrain 0.2.0 and the coordinator runs 0.2.1: install minibrain 0.2.1 on this machine and start the worker again (…)
```

| Part | When refused |
|---|---|
| Worker | Stops with that line. A job it ran is retried once its lease runs out |
| Standalone gateway | Serves its saved configuration and logs `the coordinator refused this gateway: …` at each poll. It gets no new models or keys until upgraded |
| Engine | Serves the models it has loaded and logs `the coordinator refused this engine: …` |

Machines on 0.1.2 or older do not send their release: the coordinator still refuses such a worker, but cannot tell
such a gateway or engine apart, so upgrade them right after the coordinator. Other libraries are compared and flagged,
not refused ([Version drift](machine-health.md#version-drift)).

## Upgrade machines that joined the coordinator

Upgrade the coordinator first, then each machine. Between the two, the coordinator refuses machines on the old
release, so drain a machine first when it runs work you want to finish. For each worker machine:

1. Open the machine's sheet in **Infrastructure** › **Machines** and click **Drain**.
2. Wait for "Drained: nothing runs here and it takes no new work. Safe to remove."
3. Stop `minibrain worker`, upgrade it the same way as the coordinator, and start it with the same command. It keeps
   its approval in `worker/approval.json`, or joins again with its token. A drained machine stays drained.
4. Click **Undrain**. Its **Versions** show the coordinator's release.

Restart standalone gateways one at a time behind the load balancer; each answers `/readyz` from its saved
configuration. A worker's engines restart with it, and gateways fail over to replicas on other machines.

## Roll back

Migrations only run forward. To go back, put back the copy the coordinator took before it migrated, and run the
release you had. Artifacts need nothing: migrations do not touch them.

1. Stop every coordinator and the machines you upgraded.
2. Install the older release: `MINIBRAIN_VERSION=<version>` with the installer,
   `uv tool install --python 3.12 'minibrain==<version>'`, `pip install 'minibrain==<version>'`, or the older image
   tag.
3. Put the copy back as the database, keeping the upgraded one aside, and delete its `-wal` and `-shm` files, or
   SQLite applies them to the copy:

   ```sh
   cd ~/.minibrain && mv minibrain.db minibrain-upgraded.db && rm -f minibrain.db-wal minibrain.db-shm && cp -p backups/minibrain-before-upgrade-20261203-171500.db minibrain.db
   docker run --rm -v minibrain-data:/data alpine sh -c 'cd /data && mv minibrain.db minibrain-upgraded.db && rm -f minibrain.db-wal minibrain.db-shm && cp -p backups/minibrain-before-upgrade-20261203-171500.db minibrain.db'
   ```

   The second line is for Docker; `cp -p` keeps the container user as the owner. With Postgres, restore the server's
   own backup.
4. Start the coordinator on the older release, then the machines on the same release.

Everything written to the database since the migration is lost: jobs, trained versions, deploys, request logs and
audit events (a SIEM keeps the events it received). Files written since, such as new adapters, stay on disk or in the
bucket, unused.
