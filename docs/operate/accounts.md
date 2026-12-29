---
title: Accounts and sign-in
description: Sign people in with a password, single sign-on or a trusted proxy, give them roles, and how sessions work.
sidebar:
  order: 2
---

Everyone who opens the UI or calls `/api` signs in, on `localhost` too; accounts cannot be turned off. Apps call `/v1`
with API keys, and workers and engines use machine credentials ([How machines join](network.md#how-machines-join)).
The first account is the admin made at install ([First admin](../install/first-admin.md)).

:::note[At a glance]
- Invite people under **Settings › Accounts**. Single sign-on and proxies are set in `minibrain.yaml`.
- A session ends after 480 idle minutes or 168 hours by default.
:::

## Ways to sign in

| Source | People sign in with | Set up in |
|---|---|---|
| Password | Their email and a password they choose | **Settings › Accounts**, or `minibrain admin create` |
| Single sign-on | OpenID Connect: Entra ID, Okta, ADFS, Keycloak and others | `auth.oidc` in `minibrain.yaml` |
| Reverse proxy | The user, email and groups headers of a proxy you trust | `auth.proxy` in `minibrain.yaml` |

- Several can be on at once. **Settings › Sign-in › Sign-in sources** shows them; they change only in the file.
- Single sign-on and proxy accounts have no password in minibrain.
- **Install name**, under **Settings › This install**, shows under the logo on the sign-in page and in its tab, at most
  60 characters, so people tell production from staging. Anyone who can reach the page sees it.
- **Forgot password?** tells the person to ask an Admin, who sends a [new password link](#manage-people).

## Invite people

Needs: the Admin role.

1. Open **Settings › Accounts** and click **Invite person**.
2. Enter their **Email**, **Name** and **Role**, and click **Invite**.
3. Copy the link and send it to them. It sets their password, works once and expires after 24 hours. It is not shown
   again.

The person shows as Invited until they set a password.

## Manage people

**Settings › Accounts** lists every account, 50 at a time as you scroll. **Search by name or email**, **Any role** and
**Any status** (Active, Invited, No role, Off) narrow it.

<img class="docs-shot dark:sl-hidden" data-path="/settings/accounts" src="../assets/screenshots/settings-accounts-light.webp" alt="Settings › Accounts: Alex Morgan, active, and four invited people with their role, access groups, sign-in method and status">
<img class="docs-shot light:sl-hidden" data-path="/settings/accounts" src="../assets/screenshots/settings-accounts-dark.webp" alt="Settings › Accounts: Alex Morgan, active, and four invited people with their role, access groups, sign-in method and status">

Hover a row for its actions:

| Action | Does |
|---|---|
| **Edit** | Name, role and access groups |
| **New password link** | A new 24-hour link for a password account |
| **Turn off and sign out** | Ends every session and deletes the keys the person created |

:::caution
**Turn on** does not bring back the keys that turning an account off deleted.
:::

Tick rows for **Change role**, **Turn off** and **Turn on** on many at once. Your own account, the last Admin and roles
set in `minibrain.yaml` stay as they were, and the message names them.

On the server:

```sh
minibrain admin create --email ops@example.com
minibrain admin reset-password --email ops@example.com
```

`create` adds an Admin with a password. `reset-password` sets a new password, clears lockouts and ends the account's
sessions. Both prompt for the password, or read it with `--password-stdin`, and are audited with `command line` as
the actor. Locked out entirely: [Recover access](../install/first-admin.md#recover-access).

## Roles

| Role | May |
|---|---|
| Viewer | See models, scores, deployments, versions and jobs, without data rows |
| Builder | Also work with data, train, evaluate, deploy and manage API keys |
| Admin | Also run accounts, security, infrastructure and settings |
| No role | Sign in and see "Ask an admin for access" |

A person's role is the first of these that applies:

1. `auth.admins`: emails or user names that are always Admin. The user name is the proxy's user header, or the `sub`
   claim for single sign-on.
2. `auth.roles`: identity provider groups mapped to roles. Several matching groups give the highest; names match
   regardless of case.
3. The role an Admin gives in **Settings › Accounts**, **No role** included: a person set to No role keeps it.
4. For single sign-on and proxy people an Admin has given no role yet: **Role for new people** under
   **Settings › Sign-in**, or `auth.default_role`. No role by default.

Roles from `auth.admins` and `auth.roles` cannot be changed in the UI. The last Admin keeps the Admin role, counting
the role each account holds now, groups and `auth.admins` included.

The server checks the role on every `/api` route. `tests/test_access.py` calls every route as each lower role, with no
session, with no role, and with keys that must not reach it (a `/v1`-only key, an expired, revoked or made-up key, a
key whose owner is off or holds a lower role, a key for other models), and fails the build unless each gets 401 or 403.

API keys reach `/api` only when they have MCP access, and then only the routes that MCP tools, `minibrain run` and file
uploads use, within the key's own models and documents. They act as the person who created them, with the key's role
or the person's, whichever is lower ([MCP security model](../api/mcp.md#security-model)).

## Access groups

Access groups decide which documents in a model's index a person reads
([Who sees which documents](../build/answer.md#who-sees-which-documents)).

- Admins type groups, such as `hr`, in a person's **Edit** dialog. Groups already in use are one click away.
- With single sign-on or a proxy, the groups the identity provider sends count too. **Access groups** in the list
  shows given groups outlined and provider groups grey.
- Admins read every document whatever their groups.
- Removing a group from a person also removes it from the keys they created. Both are audited.

## Passwords

| Rule | Value |
|---|---|
| Length | 12 to 1,024 characters, not only spaces, NFKC-normalised. No rules about mixing letters, digits or symbols, and no forced changes: a long passphrase is the strongest choice, and pasting from a password manager works everywhere |
| Common passwords | A new password is checked against a list of 10,000 common passwords that ships with minibrain, ignoring case. One on the list is refused with "This password is too common. Choose a less common one". The check runs on the server and sends nothing anywhere, so it works on air-gapped installs. The list is the most common entries of 12 characters or more from [Pwdb-Public](https://github.com/ignis-sec/Pwdb-Public) (MIT licence). Single sign-on and proxy accounts have no password in minibrain, so the check does not apply to them |
| Storage | PBKDF2-HMAC-SHA256, 600,000 iterations, random 16-byte salt. An unknown account costs the same time as a wrong password. A password kept with weaker settings is hashed again with these at its next sign-in |
| Rate limit | One client address gets 30 sign-in attempts in 5 minutes, then 429 until the oldest ages out. Failed single sign-ons count too |
| Lockout | 10 wrong passwords for one account from one address within 15 minutes lock that account from that address for 15 minutes. Guessing from one place cannot lock an Admin out everywhere. A new password clears the lockouts |
| Many places | After 30 wrong passwords for one account within 15 minutes, from any addresses, each further try for it waits: 1 second after the last wrong one, doubling every 5 more, at most 60 seconds. Earlier tries answer 429 with `Retry-After`. It slows guessing from many addresses and never locks the account |
| Load | Each coordinator checks at most 4 passwords at once; another sign-in at that moment answers 429 with `Retry-After: 1`. A password check holds no lock on the database |
| Client address | The connecting peer, or what a proxy listed in `server.trusted_proxies` or `auth.proxy.addresses` forwards ([Client addresses behind a proxy](#client-addresses-behind-a-proxy)) |

## Sessions

| Part | How it works |
|---|---|
| Token | Signing in sets a random 256-bit token in an HttpOnly, SameSite=Lax cookie. The database keeps only its SHA-256 |
| Timeouts | **Sign-in idle timeout**: 480 minutes by default; 0 turns it off. **Session lifetime**: 168 hours by default, 1 to 2,160. Both are under **Settings › Sign-in › Roles and sessions** |
| What counts as use | What a person does, a click, a key or a scroll, and what the UI loads within a minute of it. What the UI loads on its own after that, such as a list refreshing or the bell, does not, so a page left open still reaches the idle timeout. A minute before it, the UI asks **Still there?** with **Stay signed in**; at the end it shows the sign-in page with the reason |
| End | Signing out, a new password and turning an account off end its sessions at once |
| Secure flag | Set when the request is HTTPS, a listed proxy says it was (`X-Forwarded-Proto`), or the page's origin is HTTPS. Plain HTTP on `localhost`, `127.0.0.1` or `::1` gets no Secure flag. Plain HTTP on any other address does, so the browser keeps no session and the sign-in page says to use TLS or localhost |
| CSRF | Every state-changing `/api` call carries `X-CSRF-Token`, an HMAC-SHA256 of the session under a per-install key. The UI adds it |

## Your account

**Settings › Profile** and **Settings › Preferences**, under **Your account**, are open to everyone signed in, with no
role needed.

- **Profile**: your name, your password (password accounts only) and your sessions, each with a sign-out. A password
  change needs the current one, counts wrong ones toward the sign-in lockout, and ends every other session.
- **Preferences**: **Light**, **Dark** or **System** theme for this browser, and, once you have a role, what the bell
  shows under **Notifications**.
- **Search settings**, at the top of the Settings sidebar, finds a setting by name or a word for it. Press `/`, Cmd-K or
  Ctrl-K. It lists only what your role opens.

## Single sign-on with OIDC

```yaml title="minibrain.yaml"
auth:
  oidc:
    issuer: https://keycloak.corp/realms/corp
    client_id: minibrain
    client_secret_file: /run/secrets/oidc
    label: Keycloak
    groups_claim: groups
  roles:
    minibrain-admins: admin
    ml-team: builder
```

1. Register `https://<minibrain address>/api/auth/oidc/callback` as the redirect URI at the provider, or set
   `redirect_url` to the one you registered.
2. Put the client secret in `MINIBRAIN_OIDC_CLIENT_SECRET` or the file `client_secret_file` names. A `client_secret`
   in `minibrain.yaml` is refused. Leave both out for a public client.
3. Restart minibrain. The sign-in page shows **Sign in with Keycloak**.

| Key | Default | Does |
|---|---|---|
| `issuer` | | Must equal the provider's discovery `issuer`, apart from a trailing slash. `https://`, or `http://` on a loopback address only: any other plain-HTTP issuer stops the start, and a provider whose discovery names a plain-HTTP endpoint is refused |
| `client_id` | | The client registered at the provider |
| `label` | `single sign-on` | The button text: **Sign in with** `label` |
| `scopes` | `openid`, `email`, `profile` | Must include `openid` |
| `groups_claim` | `groups` | The ID token claim that lists groups, such as `roles` for [Entra app roles](#microsoft-entra-id) |
| `redirect_url` | the callback above | The redirect URI registered at the provider |
| `ca_bundle` | system CAs | A PEM file, for a provider behind an internal CA |
| `trust_email` | `false` | Take `email` without `email_verified` |

- The email is taken only when the provider marks it verified at that sign-in. Without it the person signs in with no
  email, an email kept from an earlier sign-in included, and `auth.admins` emails do not match them.
- A group change at the provider takes effect at the person's next sign-in; a role change is audited as
  `account.provider_role` ([Sign-in events](audit.md#sign-in-events)).
- Signing out ends the minibrain session only. On shared computers, sign out at the provider too.
- A wrong `issuer` or client secret shows "The identity provider's settings do not match this install"; the server
  log says which. A wrong client ID or redirect URI stops at the provider's own error page.

:::caution
`trust_email: true` is for providers that do not send `email_verified`, such as Entra ID. Turn it on only when people
cannot set their own email: anyone who can set theirs to an `auth.admins` address becomes an Admin. The first start
after it changes records `auth.trust_email` in the [audit log](audit.md).
:::

minibrain uses the authorisation code flow with PKCE (S256). State, nonce and verifier sit in a signed, HttpOnly
cookie for 10 minutes. The ID token's issuer, audience, expiry, nonce and signature are checked against the provider's
published keys; only RSA, RSA-PSS and ECDSA signatures are accepted. A token for several audiences must name
minibrain's client in `azp`, and an `azp` naming another client is refused. The coordinator calls the provider directly,
outside the [network policy](network.md#what-leaves-your-network).

### Single sign-on only

With `auth.oidc` set and no account that has a password, the sign-in page shows only **Sign in with**, and
**Settings › Sign-in › Sign-in sources** shows Passwords as Hidden. The password form comes back once any account has
a password. A proxy alone does not hide it.

When single sign-on stops letting Admins in, run `minibrain admin create --email ops@example.com` on the server. The
form comes back and that Admin signs in with the password.

### Keycloak

1. In the realm, create a client: OpenID Connect, client ID `minibrain`, **Client authentication** on, **Standard
   flow** on, the callback as a valid redirect URI. Copy the secret from **Credentials**.
2. In the client's **Client scopes**, open **minibrain-dedicated › Add mapper › By configuration › Group
   Membership**: token claim name `groups`, **Add to ID token** on, **Full group path** off. With the full path on,
   the claim says `/minibrain-admins` and matches no `auth.roles` entry.
3. Set `issuer` to `https://<keycloak>/realms/<realm>`. Run Keycloak with `KC_HOSTNAME` set to its public address, so
   the issuer is the same whatever address minibrain reaches it at.

### Microsoft Entra ID

Map roles from Entra app roles, not groups. Entra's groups claim lists object IDs, not names, and is left out for
someone in more than 200 groups. App roles come by name in the `roles` claim.

1. **App registrations › New registration**: **Accounts in this organizational directory only**, with the callback as
   a **Web** redirect URI.
2. **Certificates & secrets**: add a client secret.
3. **App roles**: one per minibrain role, **Allowed member types** Users/Groups, **Value** such as `minibrain.admin`.
4. **Token configuration › Add optional claim**: `email` in the ID token.
5. **Enterprise applications** › the app › **Users and groups**: give people or groups an app role. Groups need Entra
   ID P1 or P2.

```yaml title="minibrain.yaml"
auth:
  oidc:
    issuer: https://login.microsoftonline.com/<tenant ID>/v2.0
    client_id: <application (client) ID>
    client_secret_file: /run/secrets/oidc
    label: Microsoft
    groups_claim: roles
    trust_email: true
  roles:
    minibrain.admin: admin
    minibrain.builder: builder
    minibrain.viewer: viewer
```

- Use your tenant's issuer, never `common` or `organizations`, so only your tenant signs in.
- `trust_email: true` is safe in a single tenant where people cannot set their own email.
- Entra's `sub` differs per app: list `auth.admins` by email.

### SAML providers

minibrain speaks OpenID Connect only. Broker a SAML provider through Keycloak, which turns it into OIDC:

1. Add the SAML provider under **Identity providers**, with **Trust email** on and **Sync mode** Force. Without
   **Trust email**, brokered emails arrive unverified and minibrain drops them.
2. Have the SAML provider send groups as an attribute, such as `groups`. Add mappers: **Attribute Importer** for
   `email`, `firstName` and `lastName`, and one **Advanced Attribute to Group** per group you map.
3. The Group Membership mapper from [Keycloak](#keycloak) puts those groups in the token.

## Client addresses behind a proxy

Behind a TLS proxy, load balancer or ingress, minibrain sees the proxy as the client of every request. The sign-in
limits then count everyone together: one stranger's wrong passwords lock an account for everybody. List the addresses
the proxy connects from, and minibrain takes each person's address from its `X-Forwarded-For` and the scheme from its
`X-Forwarded-Proto`:

```yaml title="minibrain.yaml"
server:
  trusted_proxies: [10.0.0.9/32]
```

- `MINIBRAIN_TRUSTED_PROXIES`, comma-separated, does the same and wins over the file. An entry that is not an address
  or network stops the start with the reason.
- Identity headers from these addresses are ignored: only `auth.proxy.addresses` signs people in.
- The proxy appends the address that reached it to `X-Forwarded-For`, as nginx, Caddy, Traefik, HAProxy and cloud load
  balancers do. minibrain reads the header from the right, past every listed proxy, so a value a client sends is not
  taken as its address. For `X-Forwarded-Proto` it takes the last value, the one the nearest proxy added.
- `minibrain serve` passes on the address that connected: a proxy on the same machine connects from `127.0.0.1`, and
  listing `127.0.0.1/32` lets any process on that machine name an address too.
- The address shows in your sessions and in the audit log, and the scheme decides the session cookie's Secure flag,
  also behind a proxy that rewrites `Host` to `localhost`.

## Sign in through a reverse proxy

```yaml title="minibrain.yaml"
auth:
  proxy:
    addresses: [10.0.0.10/32]
```

- minibrain reads `X-Forwarded-User`, `X-Forwarded-Email`, `X-Forwarded-Groups` (comma-separated) and
  `X-Forwarded-Preferred-Username` (the name shown). `user_header`, `email_header`, `groups_header` and `name_header`
  rename them.
- The headers count only from the addresses or networks in `addresses`, which cannot be empty, and are ignored from
  anywhere else. So do `X-Forwarded-For` and `X-Forwarded-Proto`, which also count from `server.trusted_proxies`.
- A proxy listed here removes the identity headers a client sends before it adds its own, as oauth2-proxy does. A
  proxy that only adds TLS goes in `server.trusted_proxies` instead: listed here, it would pass a client's own
  `X-Forwarded-User` on, and that client would sign in as anyone.
- List the address minibrain sees the proxy connect from; the access log shows it.
- People sign out at the proxy, such as oauth2-proxy's `/oauth2/sign_out`; minibrain shows no **Sign out** for them.

:::caution
Anything else that connects from a listed address can set the headers too, so run minibrain where only the proxy
reaches it. A proxy on the same machine, listed as `127.0.0.1`, also needs [`server.hosts`](#names-minibrain-answers-to):
without it, a web page open in a browser on that machine can reach minibrain under a name of its own and sign in as
anyone.
:::

oauth2-proxy sends all four headers with `--pass-user-headers` (on by default). Its `keycloak-oidc` provider adds
Keycloak roles to the groups as `role:<name>`, which `auth.roles` maps too.

## Names minibrain answers to

`server.hosts` lists the host names people and tools use to reach minibrain. A request for any other name gets `421
Misdirected Request`, so a web page that points a name of its own at minibrain's address (DNS rebinding) reaches
nothing:

```yaml title="minibrain.yaml"
server:
  hosts: [minibrain.example.com, "*.minibrain.example.com"]
```

- `MINIBRAIN_SERVER_HOSTS`, comma-separated, does the same and wins over the file. An entry with a scheme, a port or a
  path stops the start with the reason.
- The port in the request is ignored. `*.minibrain.example.com` covers every name under `minibrain.example.com`, not
  that name itself.
- `localhost`, `127.0.0.1`, `::1` and an address written as numbers always pass, so health checks, Prometheus and the
  CLI on the machine keep working. A rebinding page always reaches minibrain under its own name, never as an address.
- Workers and gateways reach `/internal` under any name: those calls carry machine credentials.
- The coordinator and every gateway read the list; give each the same one. List the name in
  `auth.oidc.redirect_url` too, or single sign-on returns to a refused name; `minibrain config check` warns.
- Empty, the default, every name passes. `minibrain check` and `minibrain config check` warn when `auth.proxy` trusts
  an address on the machine and the list is empty.
