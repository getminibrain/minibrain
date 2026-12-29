---
title: First admin
description: Create the first admin account with the setup link, from the environment or through single sign-on, and recover access.
sidebar:
  order: 9
---

Everyone signs in to minibrain, on loopback too, so a new install starts by creating its first admin. The setup link
is the default; automated deploys and single sign-on have their own ways.

<div class="docs-cards not-content">
<a class="docs-card" data-icon="link" href="#use-the-setup-link"><strong>Setup link</strong><span>The default, native and Docker.</span></a>
<a class="docs-card" data-icon="variable" href="#create-the-admin-from-the-environment"><strong>Environment</strong><span>Automated deploys: an email and a password file.</span></a>
<a class="docs-card" data-icon="shield-lock" href="#use-single-sign-on-only"><strong>Single sign-on</strong><span>OIDC or proxy headers with a group mapped to the Admin role; no local admin account.</span></a>
<a class="docs-card" data-icon="lifebuoy" href="#recover-access"><strong>Command line</strong><span>Recovery: a new password, or another admin.</span></a>
</div>

## Use the setup link

On the first start with no admin, minibrain prints a one-time setup link once it listens:

```text
  minibrain has no admin account yet. Create it with this one-time setup link:

    http://127.0.0.1:8000/setup#token=…
```

1. Open the link. The page says **Welcome**.

<img class="docs-shot dark:sl-hidden" data-path="/setup" src="../assets/screenshots/setup-light.webp" alt="The setup card under the minibrain logo: Welcome, Create the admin account to get started, with Email, Password of at least 12 characters, Password again and the Create admin account button marked">
<img class="docs-shot light:sl-hidden" data-path="/setup" src="../assets/screenshots/setup-dark.webp" alt="The setup card under the minibrain logo: Welcome, Create the admin account to get started, with Email, Password of at least 12 characters, Password again and the Create admin account button marked">

2. Enter an email, and a password of at least 12 characters twice. A [common password](../operate/accounts.md#passwords) is refused.
3. Click **Create admin account**.

You are signed in as the first Admin.

| Install | Find the link | Print a new one |
|---|---|---|
| Native | The terminal that runs `minibrain serve` | `minibrain admin setup-link` |
| Docker | `docker logs minibrain \| grep setup` | `docker exec minibrain minibrain admin setup-link` |
| Compose | `docker compose logs minibrain \| grep setup` | `docker compose exec minibrain minibrain admin setup-link` |
| Compose, split layout | `docker compose logs coordinator \| grep setup` | `docker compose exec coordinator minibrain admin setup-link` |

- A new link voids the one before. The link works once and survives restarts until used; creating the admin any other
  way voids it. Later starts print a reminder instead, since minibrain keeps only a hash of the token.
- On a desktop terminal, minibrain also opens the link in the browser; not in Docker, CI, over SSH or with
  `--no-browser`.
- The link names the address minibrain listens on, `127.0.0.1:8000` unless `--host` or `--port` change it. For
  another address, keep the path and the token, or print a link with it:
  `minibrain admin setup-link --url https://minibrain.example.com`. The page asks for the token when the link lacks
  it.

## Create the admin from the environment

Automated deploys create the admin on the first start from two variables:

| Variable | Holds |
|---|---|
| `MINIBRAIN_ADMIN_EMAIL` | The admin's email |
| `MINIBRAIN_ADMIN_PASSWORD_FILE` | A file with the password, such as a Docker or Kubernetes secret. A trailing newline is dropped |

With `docker run`, mount the file read-only, readable by uid 1000, the container's user:

```sh
docker run -d --name minibrain -p 127.0.0.1:8000:8000 -v minibrain-data:/data \
  -e MINIBRAIN_ADMIN_EMAIL=admin@example.com \
  -e MINIBRAIN_ADMIN_PASSWORD_FILE=/run/secrets/admin_password \
  -v "$PWD/admin_password.txt:/run/secrets/admin_password:ro" \
  ghcr.io/getminibrain/minibrain
```

The log reads `Created the admin account admin@example.com from MINIBRAIN_ADMIN_EMAIL.`

With Compose, add this to `compose.yaml`, with the password in `admin_password.txt` beside it; in the split layout
the service is `coordinator`:

```yaml
services:
  minibrain:
    environment:
      MINIBRAIN_ADMIN_EMAIL: admin@example.com
      MINIBRAIN_ADMIN_PASSWORD_FILE: /run/secrets/minibrain_admin_password
    secrets:
      - minibrain_admin_password

secrets:
  minibrain_admin_password:
    file: ./admin_password.txt
```

On Kubernetes, the chart's `admin.email` and `admin.existingSecret` do the same ([Kubernetes](kubernetes.md#install)).

- Both are read on the first start only, and ignored once an admin exists.
- A missing or unreadable file, a password under 12 characters or on the common-password list, or a malformed email stops the start with the reason.
- `MINIBRAIN_ADMIN_PASSWORD`, with the password itself, also works but logs a warning: environment variables show in
  `docker inspect` and process listings.

## Use single sign-on only

With `auth.oidc` or `auth.proxy` in `minibrain.yaml`, no local admin account is needed when one of these names the
Admins: `auth.roles` maps a group to `admin`, `auth.admins` lists people by email or user name, or
`auth.default_role` is `admin`. minibrain then issues no setup link, and whoever signs in as one of them is an Admin.
Each start until then says how:

```text
  minibrain has no admin account yet, and needs no setup link: sign in with
  Keycloak as someone in minibrain-admins (auth.roles) or listed in
  auth.admins, and you are an admin.

    http://127.0.0.1:8000

  No way in through single sign-on? minibrain admin create adds a local admin.
```

- With single sign-on but no Admin named, the setup link is issued as usual. People who sign in without the Admin
  role do not use it up.
- `minibrain admin create` still adds a local admin account, such as a break-glass account.

Setting it up: [Accounts and sign-in](../operate/accounts.md) and [Configuration](configuration.md).

## Recover access

On the server, or with `docker exec -it minibrain` in front in Docker:

```sh
minibrain admin reset-password --email admin@example.com
minibrain admin create --email ops@example.com
```

| Command | Does |
|---|---|
| `admin reset-password` | Sets a new password for a local account, clears its lockout and ends its sessions |
| `admin create` | Adds another Admin with a password; `--name` sets the display name. On an install with single sign-on only, this brings back the password form for that account ([Single sign-on only](../operate/accounts.md#single-sign-on-only)) |

Both ask for the password twice, or read it from standard input with `--password-stdin`, and record `command line`
as the actor in the [audit log](../operate/audit.md).
