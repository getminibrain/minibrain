# Security: what must hold and how it is tested

For people and agents changing minibrain. The user-facing account is
[`docs/operate/security.md`](../docs/operate/security.md); report a vulnerability as [`SECURITY.md`](../SECURITY.md)
says, never in an issue.

## Who is trusted with what

minibrain runs on the customer's machines, one organisation per install. An Admin is trusted with the install. A
Builder may read every dataset, run SQL over sources, train, deploy and spend GPU time, but never gets a shell, a file
on a host, a secret or Admin rights. A Viewer reads. A `/v1` key calls the models it covers and nothing else; a key
with a role acts as its creator, never above that role. A joined machine is trusted with the jobs and engines placed
on it and nothing more. The coordinator host and its operating system account are trusted. Everything else (a stranger
on the network, a hostile file or model repository, an app's end user, a web page the Admin visits, another local
account) is not.

## Invariants

Each row is a property every change keeps. The tests named are the attack suite: they fail when the property breaks.

| | Invariant | Tested by |
|---|---|---|
| I1 | Every route on every port answers only the credential it names; an unclassified route fails a test | `tests/security/test_route_matrix.py`, `test_localhost_reach.py`, `test_body_gate.py`, the security gate's route sweep |
| I2 | No credential acts above its role, outside its models or access groups, or on another person's objects | `test_route_matrix.py`, `test_roles_raise.py`, `test_document_access.py`, `test_kept_content_reach.py`, `test_key_creator_roles.py`, `tests/test_access.py` |
| I3 | No string a user controls reaches a shell, an interpreter, a template engine, the metadata database or a file path unescaped | `test_server_paths.py`, `test_artifact_names.py`, `test_base_model_folders.py`, `test_static_paths.py`, `test_chat_template_rendering.py`, `test_front_door_paths.py` |
| I4 | No address a user controls is fetched unless the Network policy allows it, and never link-local (cloud metadata), unspecified, multicast or reserved | `test_address_forms.py`, `test_outbound_policy.py`, `test_provider_reach.py`, `test_https_source_pinning.py`, `test_storage_reach.py`, `test_outbound_proxy.py` |
| I5 | SQL a person or a model wrote cannot read or write files, load extensions, see secrets or settings, or change the database it queries | `test_sql_entry_points.py`, `test_sql_guard.py`, `test_dataset_sql_attacks.py`, `test_sql_catalog_views.py`, `test_sql_nesting.py`, `test_sql_sandbox_paths.py`, `test_database_source_queries.py` |
| I6 | Loading an untrusted model, dataset, document, backup or YAML file runs no code and writes nothing outside its folder | `test_model_files_kept.py`, `test_backup_archives.py`, `test_document_extraction_xml.py`, `test_document_reader_process.py`, `test_folder_source_swaps.py`, `test_import_folder_swaps.py`, `test_model_downloads.py` |
| I7 | A secret appears nowhere once set: not in logs, answers, errors, audit events, exports or usage statistics; secrets are stored sealed or hashed and compared in constant time | `test_route_secrets.py`, `test_diagnostics_secrets.py`, `test_sealed_values_binding.py`, `tests/test_secret_leaks.py`, the security gate's canary search |
| I8 | Sessions and sign-in resist guessing, fixation, cross-site requests and header spoofing, and end when the docs say | `test_session_tokens.py`, `test_cross_site_requests.py`, `test_idle_sessions.py`, `test_password_check_bounds.py`, `test_trusted_proxies.py`, `test_oidc_attacks.py`, `test_one_time_links.py` |
| I9 | Cryptography goes through `cryptography` or OpenSSL with sound constructions | `scripts/check_crypto.py`, `test_sealed_values_binding.py`, `tests/test_encryption.py` |
| I10 | Every security-relevant action is audited with its actor, and tampering is detected as far as the docs claim | `tests/test_audit_chain.py`, `test_sign_in_audit.py`, `test_static_paths.py` |
| I11 | Machine credentials do only their job, and a removed machine's credentials die | `test_machine_tokens.py`, `test_machine_reach.py`, `test_artifact_uploads.py`, `test_removed_machine_certificates.py`, `test_engine_identity.py` |
| I12 | With the Offline policy nothing leaves; with Allowlist only listed hosts, for every client | `test_outbound_policy.py` (every HTTP client comes from the factory or is listed with a reason) |
| I13 | The UI runs no content as code, cannot be framed, and loads nothing from another origin | `test_browser_headers.py`, `web/e2e/every-page.spec.ts`, `web/e2e/hostile-content.spec.ts`, the security gate's ZAP baseline |
| I14 | No single request, upload, query or key exhausts memory, disk, GPU slots or time without a bound | `test_body_gate.py`, `test_upload_limits.py`, `test_dataset_save_caps.py`, `test_stream_bounds.py`, `test_response_format_cost.py`, `test_stop_texts.py` |
| I15 | What users install is what CI built, pinned and signed, with no known-vulnerable dependency or stray file | CI jobs Known vulnerabilities, Security scans and Wheel and sdist; `release.yml` signing and scans |
| I16 | Files, sockets and ports on a host are closed to other local accounts | `tests/test_home_permissions.py`, `test_backup_file_modes.py`, `test_engine_server_keys.py` |
| I17 | Usage statistics send exactly what the docs list | `tests/test_usage_statistics.py` |
| I18 | Text in a prompt or a training row is never read as a control token: only the chat template writes them, on every engine | `test_control_tokens.py`, `tests/test_template_parity.py` |

Paths without a folder are in `tests/security/`.

## The checks and when they run

| Check | Runs |
|---|---|
| `tests/security/` with the rest of the tests | Every push (CI job Python) |
| Security scans: zizmor on the workflows, `trivy config` on the Dockerfile, Compose files and Helm chart | Every push |
| Known vulnerabilities (`scripts/audit_dependencies.py`), Dependency licences, Wheel and sdist contents | Every push |
| The `security` release gate ([`scripts/gates/security.sh`](../scripts/gates/security.sh)) | Nightly, and before every release |

The `security` gate installs the built wheel in a fresh virtualenv and, in a throwaway home with `MINIBRAIN_OFFLINE=1`
and `MINIBRAIN_TELEMETRY=0`:

1. Runs `tests/security` against the installed wheel, not the checkout.
2. Starts `minibrain serve` and calls every route of `minibrain openapi` as a stranger, a `/v1` key, a Viewer key and
   Viewer and Builder sessions: no answer is a server error, a stranger gets in only to `GET /api/auth/session`, and a
   `/v1` key gets nothing under `/api`. Admin-only writes are refused to everyone else.
3. Checks the security headers on a page, an `/api` answer and a `/v1` answer, and the session cookie's flags.
4. Sets canary secrets (a connection password, a provider key, a storage secret, a wrong password), makes each fail,
   and searches the serve log and every file in the home for them.
5. Runs schemathesis over the schema as an Admin session and as a Viewer key: no server error.
6. Runs the OWASP ZAP baseline against the UI ([`zap-rules.tsv`](../scripts/gates/zap-rules.tsv) lists the rules
   that fail it); in CI only when Docker is not running locally.

## Adding something safely

- **A route.** Give it a guard dependency (`viewer`, `builder`, `admin`, a machine credential). The route matrix fails
  until the route is classified; a route keys may call goes in `KEY_ROUTES` (`minibrain/api/key_reach.py`). A route
  that takes a body from anyone joins the body gate's public list, capped at 64 KiB. Check object ownership for every
  id in the path and the body.
- **A secret.** Seal it with the master key bound to its row (`connections/vault.py`, `shared_secrets.py`), never return
  it, add it to `known_secrets.py` so diagnostics scrub it, and add it to the canary flow in `tests/test_secret_leaks.py`.
- **An outbound call.** Use `outbound_client` (Network policy at every hop) or, for an address a person typed,
  `pinned_http` (resolve once, refuse off-limits addresses, connect to the checked address). Any other HTTP client
  fails `test_outbound_policy.py` until it is listed with a reason. Refuse a literal off-limits address when it is
  saved (`written_off_limits`).
- **SQL.** Run it only through the sandbox (`minibrain/data/sources.py`): one SELECT, no table functions, files,
  settings or catalogue views. Add the route to `test_sql_entry_points.py`.
- **A file path.** Resolve it, then check it is inside the allowed roots; open folder files without following links;
  name artifacts by id only (`is_artifact_id`).
- **A child process.** Start it with `child_env.only_runtime` or `without_credentials`, never the whole environment.
- **A prompt.** Render it through `chat_text` (`minibrain/serve/rendering.py`), which breaks the model's control tokens
  in every message and tool. An engine or trainer that renders the template itself gets `Controls.value` of the
  messages and tools (`minibrain/serve/controls.py`), read from the same tokenizer files it loads.
- **A finding.** Report it privately. A fix lands with the test that failed before it, and the commit says what now
  holds, not how the old behaviour was abused.
