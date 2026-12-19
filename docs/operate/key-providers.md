---
title: Key providers
description: Keep the master key in a local file, HashiCorp Vault, a PKCS#11 HSM or AWS KMS, and rotate it.
sidebar:
  order: 6
---

The master key wraps the data key of every file minibrain encrypts ([Encryption at rest](encryption.md)). Pick where it
lives under **Settings › Encryption › Master key**, or with `policy.encryption` in `minibrain.yaml`.

| Provider | `encryption` | Master key | Rotation |
|---|---|---|---|
| Local key file (default) | `local` | `<home>/keys/master.key`, or the file `MINIBRAIN_MASTER_KEY_FILE` names | `minibrain keys rotate` adds a key to the file. A mounted file is never written: add a line yourself |
| HashiCorp Vault Transit | `vault` | An `aes256-gcm96` Transit key | Transit's key rotate, then re-wrap |
| PKCS#11 HSM | `hsm` | Non-extractable AES-256 key objects under one label, each version's number as `CKA_ID` | A new key object, then re-wrap |
| AWS KMS | `kms` | A symmetric KMS key | KMS rotates key material itself. A new key ARN moves every data key |

Saving a provider wraps and unwraps a test key first (**Test key** runs the same test) and refuses the change if either
fails. Files wrapped under the old provider stay readable while its settings stay in place. Vault and KMS are called
whatever the network policy says: an Admin chose them.

While the provider cannot be reached, minibrain writes nothing unencrypted: an upload fails, saving a connection
answers 503 with the reason, and files wrapped by that provider do not open until it answers again.

## Local key file

One base64 256-bit key per line. The last line is the current key; the others stay readable. The coordinator makes the
file on first start in `<home>/keys` (folder mode 0700, file mode 0600). It wraps files and connection secrets alike.

:::caution
Back the key up apart from the data. A backup that holds both protects nothing, and data whose key is lost cannot be
read. `minibrain backup` leaves the key out unless you pass `--with-master-key`
([Where data lives](../install/backup.md#what-the-archive-holds)).
:::

With more than one coordinator, every one needs the same key file. Mount it from your secret store:

```sh
openssl rand -base64 32 > /run/secrets/minibrain-master.key
export MINIBRAIN_MASTER_KEY_FILE=/run/secrets/minibrain-master.key
```

A coordinator that finds the install encrypting under a local key it does not have refuses to make its own, and says so.

## HashiCorp Vault Transit

```sh title="Prepare Vault"
vault secrets enable transit
vault write -f transit/keys/minibrain type=aes256-gcm96
vault policy write minibrain - <<'HCL'
path "transit/encrypt/minibrain"     { capabilities = ["update"] }
path "transit/decrypt/minibrain"     { capabilities = ["update"] }
path "transit/keys/minibrain"        { capabilities = ["read"] }
path "transit/keys/minibrain/rotate" { capabilities = ["update"] }
HCL
vault auth enable approle
vault write auth/approle/role/minibrain token_policies=minibrain token_ttl=1h
```

```yaml title="minibrain.yaml"
policy:
  encryption: vault
  vault_address: https://vault.internal:8200
  vault_auth: approle
  vault_role_id: 7f1c…
  vault_ca_bundle: /etc/minibrain/vault-ca.pem
```

| Key | Default | Does |
|---|---|---|
| `vault_auth` | `token` | `token` reads `MINIBRAIN_VAULT_TOKEN` or the file `MINIBRAIN_VAULT_TOKEN_FILE` names. `approle` signs in with `vault_role_id` and the secret ID from `MINIBRAIN_VAULT_SECRET_ID` or `MINIBRAIN_VAULT_SECRET_ID_FILE` |
| `vault_mount` | `transit` | Where Transit is mounted |
| `vault_key` | `minibrain` | The Transit key |
| `vault_auth_mount` | `approle` | Where AppRole is mounted |
| `vault_namespace` | empty | Vault Enterprise namespace |
| `vault_ca_bundle` | system CAs | PEM file of the CAs that sign Vault's certificate |

- Calls go over HTTPS, TLS 1.2 or later. A plain `http://` address is refused unless Vault runs on the same machine.
- After a change of `vault_mount` or `vault_key`, data keys wrapped under the old key still open with it, and
  **Rotate master key** re-wraps them under the new one; keep `decrypt` on the old key in the Vault policy until then.
- Drop the `rotate` path from the Vault policy if Vault's own administrators rotate the key. minibrain re-wraps to
  the newest version.
- Tested against Vault 1.20.4 in dev mode with AppRole.

## PKCS#11 HSM

Install the `hsm` extra (`pip install 'minibrain[hsm]'`) and your vendor's PKCS#11 module on the server. The Docker
image does not include the extra.

```yaml title="minibrain.yaml"
policy:
  encryption: hsm
  hsm_library: /usr/lib/softhsm/libsofthsm2.so
  hsm_token: minibrain
  hsm_key: minibrain-master
```

- The server loads `hsm_library` as code, so it is set only in `minibrain.yaml` or `MINIBRAIN_POLICY_HSM_LIBRARY`. The
  UI shows it read-only and the API refuses a change (409): an Admin account cannot point the server at a library of
  its choosing. `hsm_token` and `hsm_key` stay editable.
- The library must be an absolute path to a regular file, outside minibrain's home folder and the folder that holds
  `minibrain.yaml`, and neither it nor its folder may be writable by group or others. Otherwise the server refuses to
  load it and names the reason.
- The user PIN comes from `MINIBRAIN_HSM_PIN` or the file `MINIBRAIN_HSM_PIN_FILE` names.
- With no key under that label, minibrain generates one on first use: AES-256, sensitive, not extractable, with
  `CKA_ID` 1. Create it yourself if your HSM policy reserves key generation for its officers.
- Data keys are wrapped inside the HSM with AES-GCM. Tested against SoftHSM 2.7.0.

## AWS KMS

```yaml title="minibrain.yaml"
policy:
  encryption: kms
  kms_key: arn:aws:kms:us-gov-west-1:111122223333:key/1234abcd-…
  kms_fips: true
```

- Credentials come from the server's AWS environment: variables, profile, web identity on EKS, or the instance role.
  Nothing calls AWS unless KMS is the provider.
- The IAM policy needs `kms:Encrypt`, `kms:Decrypt` and `kms:DescribeKey` on the key.
- `kms_fips: true` calls `kms-fips.<region>.amazonaws.com`. `kms_region` defaults to the key ARN's region;
  `kms_endpoint` takes an `https://` VPC endpoint.
- With S3 storage on AWS, SSE-KMS on the bucket adds a second layer that logs every read in CloudTrail. It decrypts for
  anyone with the bucket credentials; minibrain's layer keeps objects unreadable without the master key.

## Rotate, check and encrypt older files

Needs: the Admin role, or a shell on the coordinator.

| Action | Command | Button | Does |
|---|---|---|---|
| Check | `minibrain keys status` | **Check now** | Reads every header and counts files under the current key, older keys, unencrypted and unreadable |
| Rotate | `minibrain keys rotate` | **Rotate master key** | Makes a new master key version, then re-wraps every data key under it |
| Encrypt older files | `minibrain keys encrypt-existing` | **Encrypt existing files** | Encrypts files written before encryption at rest, in place |

- One pass runs at a time, from the command line or from Settings: starting another meanwhile says which one runs.
- Re-wrapping rewrites only each file's header, never its contents. Every stored secret is re-sealed in the same pass:
  connection secrets, source headers, reference model keys, Playground chats and secret settings. A bucket object is
  rewritten inside the bucket: only its first 5 MiB leave the coordinator.
- Older local key versions stay until a pass finds nothing uses them and the new key is at least 1 hour old; the
  leader then drops them from the file. `--retire-now` skips the wait when no server runs. Vault, HSM and KMS keep
  their versions: retire them there.
- Encrypting an older file writes an encrypted copy beside it, reads it back, checks its SHA-256 against the file's ID,
  then swaps the two atomically. A file whose content does not match its ID is left alone and reported. The same pass
  deletes leftover plaintext staging files.
- In the UI each runs as one background pass on the leader, with progress. Audit actions: `encryption.check`,
  `encryption.rotate`, `encryption.rewrap`, `encryption.encrypt_existing`, `encryption.retire`, `encryption.key`,
  `encryption.test`.

:::caution
Rotation retires a key version for new use. It does not make copies taken before the rotation unreadable to someone
who also holds the old key.
:::
