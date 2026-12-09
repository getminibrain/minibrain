---
title: Accounts and sign-in
description: How people sign in with a password, single sign-on or a trusted proxy, how sessions work, and what each role may do.
sidebar:
  order: 1
---

Everyone who opens the UI or calls `/api` signs in, on `localhost` too: accounts cannot be turned off. Apps call `/v1`
with API keys only, and workers and engines use their own machine credentials ([How machines join](network.md#how-machines-join)).
Audit events name the person who acted.

The one exception is a key an admin gives MCP access: agents use it on `/mcp` and the few `/api` routes MCP tools call
as that admin, with the key's role (Viewer or Builder) or the admin's own when it is lower, and never beyond the key's
own models and documents. Audit events name the person and the key ([MCP server](../api/mcp.md#security-model)). A
Builder key on all models can also upload a data file to `POST /api/sources`, so a script can send rows on a schedule
([Send rows from a script](../guides/data.md#send-rows-from-a-script)).

The first account is the admin made at install: see [First admin](../install/first-admin.md).

## Ways to sign in

| Source | People sign in with | Set up in |
|---|---|---|
| Password | Their email and a password they choose | Settings › Accounts, or `minibrain admin create` |
| Single sign-on | OpenID Connect: Entra, Okta, ADFS, Keycloak and others | `auth.oidc` in `minibrain.yaml` |
| Reverse proxy | The user, email and groups headers of a proxy you trust | `auth.proxy` in `minibrain.yaml` |

Several can be on at once. **Settings › Sign-in › Sign-in sources** shows what is configured; it is set on the
server, so it cannot be changed there. Single sign-on and proxy accounts have no password in minibrain.

The sign-in page shows the install's name under the logo and in the browser tab when an admin sets one: **Install
name** under **Settings › This install › Sign-in page** (policy `install_name`, at most 60 characters), so people can tell
production from staging before they sign in. Anyone who can reach the page sees it. **Forgot password?** beside the
Password label tells the person to ask an admin. The admin sends a new password link from **Settings › Accounts**
([below](#invite-people)); the only admin runs `minibrain admin reset-password` on the server. The foot of the page
links to these docs.

### Single sign-on only

With `auth.oidc` set and no account that has a password, the sign-in page shows only **Sign in with** the provider:
no email, password or Forgot password?. **Settings › Sign-in › Sign-in sources** shows Passwords as Hidden. The
form comes back once any account has a password, such as someone invited from **Settings › Accounts** who has set
theirs. A proxy alone does not hide it.

If single sign-on stops letting admins in, such as when the provider is down or the admin group was renamed, get in
from the server: `minibrain admin create --email ops@example.com` adds a local admin, the form shows again, and that
admin signs in with the password. `minibrain admin reset-password` sets a new one for that account later
([Recover access](../install/first-admin.md#recover-access)).

## Invite people

1. Open **Settings › Accounts** and choose **Invite person**, at the top right.
2. Enter their email, name and role.
3. Send them the link shown. It sets their password, works once and expires after 24 hours. It is not shown again.

**Settings › Accounts** lists every account by name in a table across the page, 50 at a time with more as you scroll,
so an install where thousands sign in through single sign-on stays quick.

- **Search by name or email** finds anyone. **Any role** and **Any status** (Active, Invited, No role, Off) keep only
  those, each with its count, and "12 of 840 people" beside them says how many are shown. A role set by the identity
  provider's groups or by `auth.admins` counts as that role.
- **Person**, **Signs in with** and **Last sign-in** sort the whole list.
- **Access groups** shows the first two of a person's groups and "+N" for the rest on hover: outlined when given here,
  grey when they come from the identity provider.
- Click a row to edit the person: their name, their role (four cards: Viewer, Builder, Admin, No role) and their access
  groups, with the groups already in use one click away.
- Hovering a row shows its actions as icons: **Edit**, **New password link** for someone who lost their password, and
  **Turn off and sign out** or **Turn on**.
- Tick rows to act on many at once: **Change role**, **Turn off** and **Turn on**. Accounts that cannot change, such as
  your own, the last admin or a role set in `minibrain.yaml`, stay as they were and the message names them.

Turning someone off signs them out everywhere at once and deletes the API keys they created; turning the account on
again does not restore the keys. You cannot turn off your own account or the last admin.

API: `GET /api/accounts` with `q`, `role` and `status` (each can repeat), `sort` (`name`, `source`, `last`, `created`),
`order`, `limit` (up to 200) and `cursor`; it returns `people`, `next_cursor`, `total` (matching), `all`, `roles` and
`statuses` (counts) and `groups` (every access group given). `POST /api/accounts/bulk` with `ids` (up to 500) and
`role` or `disabled` changes many and returns `changed`, `unchanged` and `refused`, each with why.

On the server, `minibrain admin create --email you@example.com` adds an admin and `minibrain admin reset-password
--email you@example.com` sets a new password, clears lockouts and ends the account's sessions. Both ask for the
password, or read it with `--password-stdin`, and record `command line` as the actor in the audit log.

## Passwords

- 12 to 1,024 characters, and not only spaces.
- Stored as PBKDF2-HMAC-SHA256 with 600,000 iterations and a random 16-byte salt.
- One client address gets 30 sign-in attempts in 5 minutes, then 429 until the oldest ages out. Failed single
  sign-ons count toward the same limit.
- 10 wrong passwords for one account from one address lock that account for 15 minutes, from that address only, so
  guessing from one place cannot lock the admin out everywhere. A password reset clears the account's lockouts.
- The client address is the connecting peer, or the address a [trusted proxy](#sign-in-through-a-reverse-proxy)
  forwards.

## Sessions

- Signing in sets a random 256-bit token in an HttpOnly, SameSite=Lax cookie. The database keeps only its SHA-256.
- Two policies under Settings › Sign-in › Roles and sessions end sessions: **Sign-in idle timeout**, 480 minutes by
  default (0 turns it off), and **Session lifetime**, 168 hours by default and at most 2,160.
- Signing out, a new password or turning an account off ends its sessions at once.
- The cookie is marked Secure when the request is HTTPS, a trusted proxy says it was (`X-Forwarded-Proto`), or the
  browser's origin is HTTPS. Plain HTTP on `localhost`, `127.0.0.1` or `::1` gets no Secure flag, since Safari drops
  Secure cookies there. Plain HTTP on any other address does get it, so the browser keeps no session: the sign-in page
  says to use TLS or localhost.
- Every state-changing `/api` call from a signed-in person carries `X-CSRF-Token`, an HMAC-SHA256 of the session (or
  proxy identity) under a per-install key. The UI adds it.

## Your account

The user menu, at the bottom of the sidebar, shows who is signed in: name, role and email. Its **Settings** opens
**Settings › Profile**, first in the Settings sidebar under **Your account**. Admins see the install's settings below
it, under **Install**, **Access**, **Models and data** and **Security**; Builders also see **Connections** and
**Reference models**, read-only.

The **Your account** pages are open to everyone signed in, with no role needed. **Profile** changes your name and your
password (password accounts only), and shows your sessions and ends any other one. **Preferences** picks the theme and,
once you have a role, what the bell shows under **Notifications**, in three groups: **Building** (training, evaluation
and review), **Running** (deploys, live models and API keys) and **The install** (platform health, downloads and
updates). You see only the groups that hold kinds open to your role. A password change needs the current password,
counts wrong ones toward the same lockout as sign-in, follows the same rules, and ends every other session of the
account while keeping this one.

- **Theme** picks **Light**, **Dark** or **System**, which follows your device. The choice is kept in this browser;
  the sign-in page has the same switch.
- **Search settings**, at the top of the Settings sidebar, finds a setting by its name or a word for it, such as
  "retention", "keys" or "storage", and opens it. Press `/`, or Cmd-K or Ctrl-K, to jump to it. It lists only the
  settings your role can open.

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

- Register `https://<your minibrain address>/api/auth/oidc/callback` as the redirect URI, or set `redirect_url` to
  the one you registered.
- The client secret comes from `MINIBRAIN_OIDC_CLIENT_SECRET` or the file `client_secret_file` names; minibrain
  refuses a secret written into `minibrain.yaml`. Leave both out for a public client.
- `label` names the button (Sign in with Keycloak). `scopes` defaults to `openid`, `email` and `profile`.
  `groups_claim` names the ID token claim that lists the person's groups, such as `roles` for [Entra app
  roles](#microsoft-entra-id). `ca_bundle` trusts an internal CA.
- The email is taken only when the provider marks it verified (`email_verified`). Without that, the person signs in
  with no email, and `auth.admins` emails do not match them.
- `trust_email: true` takes the provider's `email` claim without `email_verified`, for providers that may not send it,
  such as Microsoft Entra ID. It is off by default. Turn it on only when the provider sets emails itself and people
  cannot change their own: anyone who can make their email an `auth.admins` address would become an admin. **Settings
  › Sign-in › Sign-in sources** says which applies, and the first start after the value changes records
  `auth.trust_email` in the [audit log](audit.md), with the value before and after.
- `issuer` must equal the `issuer` in the provider's `/.well-known/openid-configuration`, character for character
  apart from a trailing slash. If not, sign-in says the settings do not match and the server log shows both values.
- A wrong client secret shows the same message, and the log says the provider refused the client. A wrong client ID
  or an unregistered redirect URI stops at the provider's own error page.
- Signing out ends the minibrain session only. The provider's own session stays, so the next **Sign in with** goes
  straight through without a password; on shared computers, sign out at the provider too.

minibrain uses the authorisation code flow with PKCE (S256). State, nonce and verifier sit in a signed, HttpOnly
cookie for 10 minutes. The ID token's issuer, audience, expiry, nonce and signature are checked against the provider's
published keys, with RSA, RSA-PSS or ECDSA signatures only, and the issuer must match the provider's discovery
document. The coordinator calls the provider directly; the network policy does not apply to it, since an admin configured it.

### Keycloak

1. In the realm, create a client: OpenID Connect, client ID `minibrain`, **Client authentication** on,
   **Standard flow** on, and the callback above as a valid redirect URI. Copy the secret from **Credentials** into
   `MINIBRAIN_OIDC_CLIENT_SECRET`.
2. In the client's **Client scopes** tab, open **minibrain-dedicated › Add mapper › By configuration › Group
   Membership**: token claim name `groups`, **Add to ID token** on, and **Full group path off**. With the full path on, the claim says
   `/minibrain-admins`, which matches no `auth.roles` entry, so people sign in with no role.
3. Set `issuer` to `https://<keycloak>/realms/<realm>`. Run Keycloak with `KC_HOSTNAME` set to its public address,
   so the issuer is the same whichever address minibrain uses to reach it.

A group change in Keycloak takes effect the next time the person signs in to minibrain. When it changes their role,
the audit log records `account.provider_role` with the role before and after ([Sign-in
events](audit.md#sign-in-events)).

### Microsoft Entra ID

Map roles from Entra **app roles** rather than groups. Entra's groups claim lists group object IDs, not names, and
leaves the claim out for someone in more than 200 groups, so they would sign in with no role. App roles come by name,
in the `roles` claim, and only the ones given for minibrain.

1. Under **App registrations › New registration**, choose **Accounts in this organizational directory only**, and add
   the callback above as a **Web** redirect URI.
2. Under **Certificates & secrets**, add a client secret and put it in `MINIBRAIN_OIDC_CLIENT_SECRET`.
3. Under **App roles**, create one role per minibrain role you use, with **Allowed member types** set to Users/Groups
   and a **Value** such as `minibrain.admin`, `minibrain.builder` and `minibrain.viewer`.
4. Under **Token configuration › Add optional claim**, add `email` to the ID token.
5. In **Enterprise applications**, open the app and, under **Users and groups**, give people or groups one of the app
   roles. Giving roles to groups needs Entra ID P1 or P2.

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

- `groups_claim: roles` maps the app roles, through `auth.roles`, as it would map groups. They show as the person's
  groups in Settings › Accounts.
- Use your tenant's issuer, never `common` or `organizations`, so only your tenant's people sign in.
- Entra may not send `email_verified`, so emails are left out unless `trust_email` is on. In a single tenant the email
  comes from your directory; turn it on only if people there cannot set their own.
- Entra's `sub` differs per app, so list admins in `auth.admins` by email, not user name.

An app role given or taken away in Entra takes effect the next time the person signs in to minibrain.

### SAML providers

minibrain speaks OpenID Connect only. To sign in people from a SAML provider, broker it through Keycloak (or another
provider that turns SAML into OIDC); minibrain then sees an ordinary OIDC sign-in. In Keycloak:

1. Add the SAML provider under **Identity providers**. Turn **Trust email** on: without it, Keycloak marks brokered
   emails unverified and minibrain drops them. Set **Sync mode** to Force.
2. Have the SAML provider send the person's groups as an attribute, such as `groups`, and add mappers on the identity
   provider: **Attribute Importer** for `email`, `firstName` and `lastName`, and one **Advanced Attribute to Group**
   per group you map (attribute `groups` equal to `minibrain-admins`, group `/minibrain-admins`).
3. The Group Membership mapper above then puts those Keycloak groups in the token. Groups do not cross the broker
   without step 2.

## Sign in through a reverse proxy

```yaml title="minibrain.yaml"
auth:
  proxy:
    addresses: [10.0.0.10/32]
```

- minibrain reads `X-Forwarded-User`, `X-Forwarded-Email`, `X-Forwarded-Groups` (comma-separated) and
  `X-Forwarded-Preferred-Username` (the name shown). Rename them with `user_header`, `email_header`,
  `groups_header` and `name_header` under `auth.proxy`.
- These headers count only from the addresses or networks in `auth.proxy.addresses`, which cannot be empty. The same
  headers from anywhere else are ignored.
- List the address minibrain sees the proxy connect from; the server's access log shows it. Anything else that
  connects from a listed address can set the headers too, so run minibrain where only the proxy can reach it.
- `X-Forwarded-For` and `X-Forwarded-Proto` also count only from those addresses.
- People sign out at the proxy, such as oauth2-proxy's `/oauth2/sign_out`; minibrain shows no Sign out for them.

With oauth2-proxy, `--pass-user-headers` (on by default) sends all four headers: the user is the provider's `sub`, and
its `keycloak-oidc` provider adds the person's Keycloak roles to the groups as `role:<name>`, which `auth.roles` can map
too.
oauth2-proxy itself refuses people whose email is not verified.

## Roles

| Role | May |
|---|---|
| Viewer | See models, scores and deployments; versions, jobs and model details without data rows |
| Builder | Also work with data, train, evaluate, deploy, and manage API keys |
| Admin | Also run security, accounts, infrastructure and settings |
| No role | Sign in, and see Ask an admin for access until an admin gives them a role |

The server checks the role on every `/api` route, not only the UI. Every build calls each route as every role below
the one it needs, with no session, with no role and with API keys that have no access to it (a key for `/v1` only, an
expired, revoked or made-up key, and a key whose owner was turned off or holds a lower role), and fails unless each
call is refused with 401 or 403. A key for some models is also called on every route of another model and must be
refused there. A person's role comes from the first of these that applies:

1. `auth.admins`: emails or user names that are always Admin. A user name is the proxy's user header, or the
   `sub` claim for single sign-on.
2. `auth.roles`: identity provider groups mapped to roles, or app roles with `groups_claim: roles`. Someone in
   several groups gets the highest; group names match regardless of case.
3. The role an admin gives in Settings › Accounts (**Edit name and role**).
4. For single sign-on and proxy people: **Role for new people** under Settings › Sign-in, or
   `auth.default_role` in `minibrain.yaml`. No role by default.

Roles from `auth.admins` and `auth.roles` are locked in Settings › Accounts. The last admin cannot be given another
role.

## Access groups

Access groups decide which documents in a model's index a person reads
([Who sees which documents](../guides/answer.md#who-sees-which-documents)). In Settings › Accounts, open a person's
row menu, click **Edit name, role and groups**, type the groups, such as `hr`, under **Groups** and click **Save**.
With single sign-on or a proxy, the groups the identity provider sends count as access groups too. Admins read every
document whatever their groups. Removing a group also removes it from the keys the person created, and the audit log
records both.
