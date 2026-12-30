# Releasing

A release is a `v*` tag. Pushing one runs [`.github/workflows/release.yml`](../.github/workflows/release.yml): it
checks the tag against `pyproject.toml`, builds the wheel and the Docker images while CI runs, and once CI passes
publishes the images to GHCR, the files to GitHub Releases and the wheel and sdist to [PyPI](#pypi). Every file,
image and upload is signed keyless through Sigstore and carries SLSA build provenance
([Signing and provenance](#signing-and-provenance)). The checklist below is the whole job; the sections after it say
how each part works.

## Cut a release

`X.Y.Z` is the version. A new minor version, and 1.0.0, ships first as a pre-release (`X.Y.0rc1`) that is tested by
hand on its published files; the stable version follows once it passes. A fix on a stable line can go straight to
`X.Y.Z`. Versions are PEP 440: `0.3.0rc1`, `0.3.0b1`, never `0.3.0-rc1`.

1. **Write the changelog.** Everything since the last stable release is under `## Unreleased` in
   [`CHANGELOG.md`](../CHANGELOG.md), in these sections, each only when it has entries:

   | Section | Holds |
   |---|---|
   | `### Highlights` | Two to five items, the one that matters most first: `- **Title.** One sentence.`, then, after a blank line, an optional screenshot (below) |
   | `### Added` | New things people can do |
   | `### Changed` | Things that work or look different |
   | `### Fixed` | Bugs fixed |
   | `### Breaking changes` | What an upgrade asks people, scripts or API clients to change, and what to do instead |
   | `### Security` | Hardening and vulnerability fixes |

   Start from the draft, which groups the Conventional Commits since the last stable tag, each hash linked to GitHub:
   `feat` under Added, `fix` under Fixed, `perf` under Changed, `!` or a `BREAKING CHANGE:` footer under Breaking
   changes, and a `feat` or `fix` scoped `security`, `auth`, `sign-in`, `access`, `keys`, `secrets`, `audit`,
   `encryption` or `tls` under Security. Internal scopes (`e2e`, `handbook`, `dev`, `roadmap`, `product`, `ci`, `test`)
   are left out.

   ```sh
   uv run python scripts/release_notes.py draft
   ```

   Rewrite each entry as a user would read it: a short bold name and one to three plain sentences on what changed for
   them, never the commit subject, grouped by area along the core journey. Then check it:

   ```sh
   uv run python scripts/release_notes.py check --version X.Y.Z
   ```

   It fails a stable version when commits since the last stable tag bring a `feat`, a `fix` or a breaking change and
   the entry has no Added, Fixed or Breaking changes; when a heading is not one of the six; when Highlights has fewer
   than two or more than five items; and when a screenshot or its other-theme twin is missing. A pre-release passes:
   its entry can stay short. A highlight's screenshot is an existing pair from `docs/assets/screenshots/`:

   ```html
     <picture>
       <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/index-dark.webp">
       <img src="docs/assets/screenshots/index-light.webp" alt="What the screenshot shows" width="720">
     </picture>
   ```

   What's new shows the highlights as cards, each with its screenshot in the reader's theme, then counts the other
   sections; the site's [/docs/changelog](https://getminibrain.com/docs/changelog) shows the whole entry. Both read
   the same text, on the pre-release too.

2. **Set the version.** On an up-to-date `main` with nothing uncommitted:

   ```sh
   git pull --ff-only
   uv run python -m scripts.release bump X.Y.Z
   ```

   It writes the version everywhere it is pinned: `pyproject.toml` and `uv.lock`, `deploy/helm/minibrain/Chart.yaml`
   (`version` in SemVer form, `0.3.0-rc1` for `0.3.0rc1`, and `appVersion`), `image.tag` in `values-airgapped.yaml`,
   the default `MINIBRAIN_IMAGE` in `deploy/compose/compose.yaml` and `.env.example`, and `info.version` in
   `web/openapi.json`. For a stable version it first runs the changelog check of step 1 and stops on any problem, then
   turns `## Unreleased` into `## [X.Y.Z](https://github.com/getminibrain/minibrain/releases/tag/vX.Y.Z) - <today>`,
   which links the GitHub release, and points the example commands in the install docs at the new version. The upgrade test starts from the newest stable
   release whose schema is older than this one's, so it stays where it is after a release that added no migration. It prints the highlights What's new will show and ends with the check CI runs. A
   pre-release leaves the changelog as it is.

3. **Test and commit.** Regenerate the docs screenshots, run the tests the bump touches, then read `git diff`; a
   screenshot that changed should show only what changed in the UI:

   ```sh
   mise run screenshots
   uv run pytest -q -n 2 tests/test_release.py tests/test_release_highlights.py tests/test_whats_new.py tests/test_upgrades.py
   git add docs/assets/screenshots
   git commit -am "chore(release): vX.Y.Z"
   git push origin main
   ```

   When the upgrade test moved and fails, write its rows the way that release did (see step 9).

4. **Dry run.** Wait for CI on that commit, then run the release on it without publishing anything (about 15 minutes):

   ```sh
   gh workflow run release.yml --ref main
   gh run watch "$(gh run list --workflow release.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
   ```

   Read the run summary: the notes, the image SBOM sizes and the throwaway signing ([Dry run](#dry-run)).

5. **Tag the same commit:**

   ```sh
   git tag -a vX.Y.Z -m "minibrain X.Y.Z"
   git push origin vX.Y.Z
   ```

   Watch it as in step 4. The tests do not run again when CI already passed on the commit.

6. **Approve PyPI.** The PyPI job waits for a reviewer: the run's page › **Review deployments** › `pypi` ›
   **Approve and deploy**. An unapproved upload times out after 30 days and never reaches PyPI.

7. **Verify it as a user would.** With cosign, gh and uv installed:

   ```sh
   scripts/verify_release.sh X.Y.Z
   ```

   It runs the commands of [Verify a release](../docs/install/verify-release.md): the signed `SHA256SUMS` and each
   file's bundle and provenance, both images with their SBOM attestations, and the wheel and sdist on PyPI with their
   attestations and the release's checksums.

8. **Check the website.** The Website job rebuilds getminibrain.com through its deploy hook: the docs version menu
   lists the release, and [/docs/changelog](https://getminibrain.com/docs/changelog) shows a stable release's entry.
   Without the `SITE_DEPLOY_HOOK` secret it only warns: rebuild by hand in Cloudflare (Workers & Pages ›
   `getminibrain-com` › Deployments). When the release adds, moves or removes a docs page, push the matching
   `src/data/docs-nav.mjs` change to getminibrain.com right after the release is published: the site builds `/docs`
   from the latest release and fails while its navigation and that release's pages differ.

9. **After a pre-release:** run the release smoke on the published release, then test by hand on the published files
   (the GPU box, Compose, the Helm chart). Fix on `main`, keep the changelog under `## Unreleased`, and go back to
   step 1 for `rc2` or the stable version.

   ```sh
   uv tool install --python 3.12 'minibrain==X.Y.ZrcN'
   uv run --no-project --with httpx python scripts/release_smoke.py
   ```

   It starts `minibrain serve` on a throwaway home with usage statistics off, creates the admin from the setup link,
   downloads the demo base, scores version 0 of a demo model, trains a LoRA and scores it, deploys it, answers
   `/v1`, backs up, restores into a second home and signs in there, and checks that serve stops within 15 seconds.
   Each step prints its time. `--command "uv run --project . minibrain"` runs the working tree instead, `--no-train`
   deploys version 0 (on a Mac the base's general-ability run holds the GPU for hours first), and `--keep` keeps the homes and logs. On 5 Dec it passed on an M1 Pro with `--no-train` in 80 s.

   **After a stable release:**

   - Start the upgrade test from it, so every later commit is tested against the release installs now run. Do it in
     the first commit that adds a migration after the release: until then nothing upgrades and the test fails
     (`assert None == 'NNNN'`). If no migration comes, the test stays where it
     is, and `bump` moves it once there is one.

     ```sh
     uv run python -m scripts.release upgrade-from X.Y.Z
     uv run pytest -q tests/test_upgrades.py
     git commit -am "test: upgrade from vX.Y.Z"
     ```

     It sets `PREVIOUS` in `tests/test_upgrades.py` to the release and its newest migration. The test builds that
     schema from the migration history, fills it with rows the release wrote and upgrades to head. A row whose column
     is gone fails with the table and column named: write it the way that release did.
   - Publish the release's catalogue at getminibrain.com/catalog/v2.json: empty `CATALOG_COMMIT` in getminibrain.com's
     `scripts/docs.mjs` if a commit is set there, and check it live ([Publish a catalogue](#publish-a-catalogue)).

### When something fails

- A tag that does not match `pyproject.toml`, a tag on a commit that is not on `main` or a `release/x.y` branch, or a
  pinned version, changelog or upgrade test that disagrees with it, fails the first job before anything is built. Delete the tag, fix and tag again:
  `git push origin :refs/tags/vX.Y.Z && git tag -d vX.Y.Z`.
- A tag whose Sign and attest job fails has pushed and tagged its images but has no GitHub Release. Fix the cause,
  delete the tag and push it again: the image tags move to the new digests.
- A test process that crashes natively (`Fatal Python error: Segmentation fault` in the Tests step) leaves a core
  file in the Python job. The failed job then runs gdb on it and uploads the native backtrace of every thread as
  the artifact `crash-backtraces-python-<version>` on the run's summary page, kept 7 days; the core is not uploaded.
- A version can be released once: GitHub refuses a second release for the same tag, and PyPI never takes the same
  version twice. After a published mistake, release the next patch or `rc`.

### First release: make the image public

GHCR creates the `minibrain` package on the first push as private, whatever the repository's visibility, so
`docker pull` needs a login until it is public. GitHub → the `getminibrain` organisation → Packages → `minibrain` →
Package settings → Danger zone → Change visibility → Public. A public package cannot be made private again. The
images' `org.opencontainers.image.source` label links the package to this repository. On 2026-12-04 the package was
still private: an anonymous pull of `ghcr.io/getminibrain/minibrain` was refused, so step 7 fails on the images until
this is done.

## Release gates

Most tests use fake engines and jobs, so the installs customers use are checked by nine gates, one script each in
[`scripts/gates/`](../scripts/gates). Each follows the published install and security docs, asserts real outcomes
(HTTP statuses, a `/v1` answer, a pod Ready, a signed-in role), writes its full output to
`.gates/logs/<gate>.log`, prints one line (`PASS <gate>` or `FAIL <gate>: <reason>`), exits non-zero on failure and
removes what it created, even when it fails.

| Gate | Checks |
|---|---|
| `smoke` | The wheel in a fresh virtualenv, as [Python and uv](../docs/install/python.md) says: `scripts/release_smoke.py --no-train` (admin from the setup link, demo base, scoring, deploy, `/v1`, backup and restore, stop in 15 s) |
| `installer` | `install.sh` in an `ubuntu:24.04` container, from a local release folder (`MINIBRAIN_RELEASE_BASE`) with a `SHA256SUMS`: checks the wheel, installs it with uv, then the smoke against the installed `minibrain` |
| `docker` | The CPU image run as [Docker](../docs/install/docker.md) says: healthy, `/healthz`, `/readyz`, 401 without a key, admin from the setup link in `docker logs`, the smoke inside the container, `docker stop` exits 0 within 30 s, data survives a restart |
| `compose` | `compose.yaml` (one container), then `deploy/compose/compose.yaml` with Postgres: healthy services, tables in Postgres, the worker's join approved and online in `gpu`, `/v1/models` through the gateway with a key, and through a coordinator restart. The GPU reservation is dropped by an override file |
| `helm` | The chart on a kind cluster: coordinator and two gateways Ready, setup link by `kubectl exec`, worker approved and online, `/v1/models` through the gateway Service, coordinator pod replaced |
| `two-machines` | A coordinator and a worker in separate containers: join approval, the demo model scored, deployed on the worker's pool, `/v1` answering, the engine on the worker over TLS (not trusted by system CAs, no plain HTTP) |
| `sso` | Keycloak as the OIDC provider and a Playwright sign-in ([`web/gates/sso.spec.ts`](../web/gates/sso.spec.ts)): groups map to Admin, Builder and no role; a wrong password signs nobody in |
| `hsm` | SoftHSM2 as the PKCS#11 provider: switch, test, rotate, `keys encrypt-existing`, restart, every file reads back |
| `security` | The wheel against the attack suite and over HTTP: `tests/security` with the installed package, every route of `minibrain openapi` as a stranger, keys and sessions (no 5xx, no way in), headers and cookie flags, canary secrets searched in the log and the home, schemathesis as an Admin and a Viewer key, the OWASP ZAP baseline ([`handbook/security.md`](security.md)) |

Run them from a checkout (Docker, uv and pnpm for most; `kind`, `kubectl` and `helm` for `helm`; `softhsm2-util`
for `hsm`; `jq` and `curl` everywhere). The runner runs them one at a time, all by default, and builds the wheel and
the image once:

```sh
scripts/gates/run.sh
scripts/gates/run.sh smoke hsm
```

Heavy gates (the model download and CPU scoring) take 5 to 10 minutes each. Environment: `GATES_KEEP=1` leaves
containers and files in place for a look, `GATES_WHEEL_PREBUILT=1` reuses `.gates/wheel` instead of building, and
`GATES_IMAGE` names the image (`minibrain-gate:cpu`). The Hugging Face cache is `.gates/cache/hf`.

[`gates.yml`](../.github/workflows/gates.yml) runs each gate as its own job on `ubuntu-24.04`: nightly on `main`, by
**Run workflow**, and as the **Gates** job of `release.yml`. Caches: uv, pnpm, Hugging Face downloads, Docker layers
(a local buildx cache) and Playwright. A failed job uploads its logs as the artifact `gate-logs-<gate>`. A release
publishes only when the gates passed: the **Gates passed** job needs either the Gates job to succeed or a successful
`gates.yml` run on the same commit (the nightly run counts), and the image tags, GitHub Release and PyPI jobs need it.
A dry run runs the gates too.

Stays manual: GPUs (CUDA image, kernels, the LoRA training smoke, `--gpus`), Microsoft Entra, Okta, AWS KMS, Vault,
Windows, `install.sh --docker` against the published image, and cosign verification of a published release
([Verify a release](../docs/install/verify-release.md)). The gates run on CPU: the smoke's stop limit is 30 s in
containers, where the general-ability job competes for the CPU.

On a rented GPU box, `scripts/gpu_day.py` runs the repeatable GPU checks against a running `minibrain serve` and appends
one JSON line each to `~/gpu-day/results.jsonl`: `plan` (Discover's serve and train fit), `serve` (a base on N GPUs per
copy, replicas, a burst of `/v1` calls, the tensor-parallel flags, experts in RAM, GPUs freed after undeploy) and
`train` (v0 scoring, the planner's choice against the GPUs the job holds, measured against planned peak memory per GPU,
pause and resume, cancel, general ability, a deployed version answering `slug@N`), and `undeploy` (waits for the model's
GPUs to free). Run it from a checkout as `uv run --no-project --with httpx python -m scripts.gpu_day --help`.

## Pre-release and stable

| Where | Pre-release (`0.3.0rc1`) | Stable (`0.3.0`) |
|---|---|---|
| Changelog | Stays under `## Unreleased`; What's new and the release notes show that section | `## [0.3.0](…/releases/tag/v0.3.0) - <date>`; the notes count from the previous stable tag, so they cover the pre-releases too |
| GitHub Releases | Marked as a pre-release: **Latest**, and `releases/latest` that `install.sh` and the site use, stay on the last stable release | Marked **Latest** |
| GHCR | Only `0.3.0rc1` and `0.3.0rc1-cuda` | `0.3.0` and `0.3.0-cuda`; `latest` and `cuda` move to it |
| PyPI | Uploaded, but `pip install minibrain` and `uv tool install minibrain` skip it unless asked for (`minibrain==0.3.0rc1`, `--pre`, `--prerelease allow`); the project page stays on the last stable release | Installed by default and shown on the project page |
| getminibrain.com | `/docs` stays on the latest stable release; the version menu lists the newest pre-release while it is newer than that release | The menu lists it as the latest release, with the newest release of each of the last three minor lines; the pre-release drops off |
| Upgrade test | Starts from the last stable release | Moves to this release once it is out (step 9) |

The site's docs and changelog come from the latest stable release and its version menu from the GitHub Releases API
when the site builds (`scripts/docs.mjs` in the getminibrain.com repository), so a release shows there after the Website job's
rebuild.

## One version everywhere

`scripts/release.py` is the one place that knows where the version is pinned. `pyproject.toml` is the source; the
others follow it:

| Place | Holds |
|---|---|
| `pyproject.toml`, `uv.lock` | `X.Y.Z` (CI's `uv sync --locked` fails if only one changes) |
| `deploy/helm/minibrain/Chart.yaml` | `version: X.Y.Z` in SemVer form, `appVersion: "X.Y.Z"` |
| `deploy/helm/minibrain/values-airgapped.yaml` | `image.tag: X.Y.Z-cuda` |
| `deploy/compose/compose.yaml`, `deploy/compose/.env.example` | `ghcr.io/getminibrain/minibrain:X.Y.Z-cuda` |
| `web/openapi.json` | `info.version`, which `pnpm gen:api` writes from the installed package |
| `CHANGELOG.md` | `## [X.Y.Z](…/releases/tag/vX.Y.Z) - <date>` for a stable version; a pre-release reads `## Unreleased` |
| `tests/test_upgrades.py` | `PREVIOUS`: the newest stable release with an older schema than this version, or this one once it is out and a migration follows, with its newest migration. The check compares schemas at the release tags, so CI's shallow checkout leaves this one to the release's first job |

`uv run python -m scripts.release check` fails, naming each file, when one disagrees. CI runs it in the Python job
(**One version everywhere it is pinned**) and the release's first job runs it again. The image tags, the release
notes and the GitHub Release take the version from `pyproject.toml` in the workflow, and What's new reads the
changelog the wheel carries. `tests/test_release.py` runs the bump and the check on a small copy of these files.

## What a tag push produces

GitHub Release `v0.1.0`, with notes and these files:

| File | Holds |
|---|---|
| `minibrain-0.1.0-py3-none-any.whl` | The wheel, with the built web UI in `minibrain/web`, the commit in `minibrain/build.json`, the changelog **What's new** reads in `minibrain/CHANGELOG.md` with the screenshots its entries show in `minibrain/docs/assets/screenshots/`, and the [third-party notices](#third-party-notices) in `minibrain/THIRD_PARTY_NOTICES.md` |
| `minibrain-0.1.0.tar.gz` | The sdist, with the built UI in `web/dist` and `THIRD_PARTY_NOTICES.md`, so a wheel built from it needs no Node and no network |
| `THIRD_PARTY_NOTICES.md` | The [third-party notices](#third-party-notices), the same file the wheel carries |
| `minibrain-python.cdx.json` | CycloneDX 1.5 SBOM of the Python dependencies, from `uv.lock` ([Supply chain](../docs/operate/supply-chain.md#software-bills-of-materials)) |
| `minibrain-web.cdx.json` | CycloneDX 1.6 SBOM of the web dependencies, from `web/pnpm-lock.yaml` |
| `minibrain-image-{cpu,cuda}-{amd64,arm64}.cdx.json` | CycloneDX 1.6 SBOM of each of the four images, from syft against the built image, operating system packages included |
| `minibrain-image-{cpu,cuda}-{amd64,arm64}.vulns.json` | Grype's report of known vulnerabilities in each image ([Vulnerability checks](#vulnerability-checks)) |
| `install.sh` | The installer, as it is at the tag ([Installer](../docs/install/installer.md)) |
| `SHA256SUMS` | The SHA-256 of every file above, for `sha256sum --check` |
| `<file>.sigstore.json` | One Sigstore bundle per file above, `SHA256SUMS` included: signature, certificate and transparency log proof, for `cosign verify-blob` online or offline |
| `minibrain-provenance.sigstore.json` | SLSA build provenance for every file above, from `actions/attest` |

Images in `ghcr.io/getminibrain/minibrain`, each a multi-arch index for linux/amd64 and linux/arm64:

| Tag | Image |
|---|---|
| `0.1.0` and `latest` | CPU (`VARIANT=cpu`) |
| `0.1.0-cuda` and `cuda` | NVIDIA CUDA 13.2 (`VARIANT=cuda`) |

A pre-release gets only its version tags (`0.2.0rc1`, `0.2.0rc1-cuda`), and the GitHub Release is marked as a
pre-release; `latest` and `cuda` stay on the last stable release. Each index and each per-architecture image is signed
and carries SBOM attestations; each index carries SLSA provenance.

The notes come from [`scripts/release_notes.py`](../scripts/release_notes.py): the version's `CHANGELOG.md` entry
under What's new, with a link to [getminibrain.com/docs/changelog](https://getminibrain.com/docs/changelog), which the site
builds from `main`'s copy of the same file (a pre-release shows `## Unreleased` and links `CHANGELOG.md` at its tag).
The entry's screenshot paths are rewritten to `raw.githubusercontent.com` at the tag, so they show on the GitHub
Release; then install and verify lines for the version, PyPI included, then
every commit since the previous `v*` tag (all commits for the first release) grouped by Conventional Commit type.
A stable release skips pre-release tags, so `0.2.0` lists everything since `0.1.2` and not only the fixes since
`0.2.0rc1`; a pre-release counts from the tag just before it.
Breaking changes (`type!:` or a `BREAKING CHANGE:` footer) come first; subjects that are not Conventional Commits go
under Other changes; a compare link closes them. GitHub takes at most 125,000 characters: past 120,000 the commit
list gives way to its count and the compare link (0.2.0's notes measured 102,000 on 2026-12-04). Preview them with
`uv run python scripts/release_notes.py --version X.Y.Z` (`notes`, the default command; `draft` and `check` are in
step 1).

## The jobs

| Job | Does | Token permissions |
|---|---|---|
| Version | Reads `version` from `pyproject.toml`; on a tag push, fails unless the tag is `v<version>`. A version with `a`, `b`, `rc` or `.dev` is a pre-release. Runs `scripts.release check` ([One version everywhere](#one-version-everywhere)), so a stable version without its changelog entry stops here, then for a stable version runs `release_notes.py check` on the full history (step 1). Looks for a successful CI run of this commit (`push` event) | `contents: read`, `actions: read` |
| Gates | [`gates.yml`](../.github/workflows/gates.yml) ([Release gates](#release-gates)); skipped when a gates run already passed on this commit | `contents: read` |
| Gates passed | Fails the release unless Gates succeeded or was skipped for that reason. Image tags, GitHub Release and PyPI wait for it | none |
| Package | [`ci.yml`](../.github/workflows/ci.yml) with `part: package`: the third-party notices, then the wheel, the sdist and the SBOMs. Fails when the notices cannot be written | `contents: read` |
| CI | [`ci.yml`](../.github/workflows/ci.yml) with `part: checks`: Python checks on 3.12 and 3.13 and the web checks. `skip-tests` when the commit already passed CI; the lint, types and web build still run | `contents: read` |
| Image (4) | `cpu` and `cuda`, each on an amd64 (`ubuntu-24.04`) and an arm64 (`ubuntu-24.04-arm`) runner, started by Package so they build while CI runs. Installs that wheel; on a tag push, pushes the image by digest, untagged. Then loads the same build (all cached) into Docker, writes its SBOM with syft and scans it with grype, and fails on a fixable high or critical finding ([Vulnerability checks](#vulnerability-checks)). A failed scan leaves the pushed digest untagged | `contents: read`, `packages: write` |
| Image tags | Waits for CI, then joins each variant's two digests into one multi-arch index and tags it. Tag push only. A run whose CI fails leaves its digests untagged | `packages: write` |
| Release assets | Checks the wheel, sdist, SBOMs, `THIRD_PARTY_NOTICES.md` and `install.sh` are there for this version, writes `SHA256SUMS` and the notes | `contents: read` |
| Sign and attest | Signs every release file and image, attests the SBOMs and the provenance, and checks every signature ([below](#signing-and-provenance)). In a dry run, signs the files with a throwaway key only | `contents: read`, `packages: write`, `id-token: write`, `attestations: write` |
| GitHub Release | `gh release create` with the assets, their bundles and the notes. Tag push only | `contents: write` |
| PyPI | Waits for a reviewer, then uploads the wheel and sdist with their attestations ([below](#pypi)) | `id-token: write` |
| Website | POSTs to getminibrain.com's deploy hook so the site lists the release ([below](#website)). Warns and does nothing when `SITE_DEPLOY_HOOK` is not set | none |

- The workflow's default token has no permissions; each job asks for what it needs. Only the image jobs and Sign and
  attest can write packages, only Sign and attest can request an OIDC token or write attestations, and only the last
  job can write to the repository.
- Every action is pinned to a full commit SHA of a release at least two weeks old, as in `ci.yml`. cosign, syft and
  grype are downloaded by version, also at least two weeks old, and checked against a pinned SHA-256 (`COSIGN_*`,
  `SYFT_*`, `GRYPE_VERSION` and the matrix's `grype-sha256` in `release.yml`). The CI job Shell scripts and workflows
  runs ShellCheck on `install.sh` and `scripts/*.sh`, then actionlint on every workflow (pinned the same way,
  `ACTIONLINT_*` in `ci.yml`), which runs ShellCheck on each step's script too.
- The CI job Security scans runs zizmor on every workflow, with the advisories of the actions they use (findings of
  medium severity or more fail; `.github/zizmor.yml` lists the accepted ones), and `trivy config` on the Dockerfile,
  `compose.yaml` and `deploy/` (high and critical fail; `.github/trivyignore.yaml` lists the accepted ones, each with
  an expiry). Both are pinned like actionlint (`ZIZMOR_*`, `TRIVY_*` in `ci.yml`); trivy uses the checks built into
  that release and downloads nothing else.
- CI does not run on tag pushes (`push: branches: ["**"]`), since the release runs it. Its concurrency group carries
  the calling workflow's name, so a push to `main` never cancels a release's CI.

### The image is built from the release wheel

The Dockerfile's `wheel` stage is a `FROM scratch` stage that holds the wheel. A plain `docker build .` fills it from
the checkout (UI build, then `uv build`). The release passes `--build-context wheel=<folder with CI's wheel>` instead,
which replaces that stage, so the UI and wheel stages never run and the image holds the exact wheel attached to the
release: same files, same `build.json` commit and build time. Everything else comes from the same commit's
`uv.lock`, as in any build.

### Runner disk and build cache

Measured on the first dry run ([run 41705098920](https://github.com/getminibrain/minibrain/actions/runs/41705098920),
2026-11-03): the standard hosted runners have a 145 GB root disk with about 86 GB (`ubuntu-24.04`) and 107 GB
(`ubuntu-24.04-arm`) free when a job starts. A CUDA build uses about 18 GB of it and a CPU build about 5 GB, so the
image jobs free no space and need no larger runners. Each one prints `df -h /` at the end, to show if that changes.

| Image | Build, amd64 | Build, arm64 |
|---|---|---|
| CPU | 3 minutes | 2.5 minutes |
| CUDA | 6 minutes | 4 minutes |

The image SBOM comes after the build in the same job: loading the image into Docker (all cached) and scanning it
with syft take about 30 seconds each for a CPU image and 1.5 minutes each for a CUDA one, and each SBOM is about
3 MB (about 4,200 components, 1,230 to 1,280 of them packages). The CUDA amd64 job ends with 62 GB free, measured on
the dry run with signing ([run 41738301352](https://github.com/getminibrain/minibrain/actions/runs/41738301352)).

A tag on a commit that already passed CI takes about 15 minutes: the CUDA images are the longest path. When the tests
run, they take about as long as the images on four parallel pytest workers (`pytest -n auto`); `@pytest.mark.serial`
tests, which measure wall-clock time, run alone afterwards. The images use no exported layer cache:

- The slow stages never run: the wheel arrives built, so the UI and wheel stages are skipped, and within a job
  BuildKit's uv cache mount serves the `extensions` and `runtime` stages from one download.
- CI's uv caches already fill the repository's 10 GB Actions cache (about 2.7 GB for each Python version and
  `uv.lock`). A layer cache for the CPU images added 1.6 GB and about a minute of export to each 2.5-minute build, and
  would be evicted by the next CI run; one for a CUDA image would be several GB per architecture.
- Caches written by a tag run can only be read by that tag, so only a dry run on `main` could warm one for the next
  tag.

### Dry run

`workflow_dispatch` runs everything except publishing: no registry login, the images are built with `push=false`,
and the Image tags and GitHub Release jobs are skipped. The checksums, image SBOMs and notes are uploaded as the run's
`release-assets` and `release-notes` artifacts, and the notes show in the run summary. It builds the version in
`pyproject.toml`, whatever it is, and checks no tag.

Sign and attest runs too, without signing anything for real: it installs cosign, fetches Sigstore's trusted root, makes
a throwaway key pair in the job and signs and checks every release file with it under a signing config with no
services, so nothing reaches Sigstore's certificate authority or transparency log. The bundles land in the run's
`release-assets-signatures` artifact. The image signatures, the SBOM attestations, the provenance and the offline
check of a saved image need the pushed images and the tag's OIDC identity, so they run only on a tag.

## Third-party notices

`THIRD_PARTY_NOTICES.md` is written at build time and never committed (`.gitignore` lists it), so it always matches
the lockfiles of the commit being built and no dependency bump has to touch it.
[`scripts/third_party_notices.py`](../scripts/third_party_notices.py) writes it: the hand-written sections in
[`scripts/third_party_notices_head.md`](../scripts/third_party_notices_head.md) (the DuckDB extensions and the general
ability set), then:

- Python: every package `uv export --no-dev --all-extras` pins, with the licence `scripts/check_licences.py` reads
  from PyPI, and the licence files in its wheel's `.dist-info` folder, read from PyPI with HTTP range requests (the
  central directory and those files only). A wheel with none falls back to its sdist (root and one folder down), then
  to a multi-line `License` field in `METADATA`.
- Web: every package `pnpm licenses list --prod` lists, with the `LICENSE`, `COPYING` and `NOTICE` files in its
  folder under `web/node_modules`.
- CUDA image: each package `deploy/image/cuda-kernels.txt` pins that `uv.lock` does not, with the licence and the
  files PyPI's JSON API gives for that version, under its own table. The licence policy check does not read that file.
- Identical texts are printed once, headed by every package and file that ships them; packages that ship no
  licence file are listed at the end.

A wheel or sdist built from a checkout writes it when it is missing: `hatch_build.py` builds the UI first, which
installs `web/node_modules`, then runs the script, so `uv tool install "minibrain @ git+…"` and a local `uv build` work
with no step before them. Before building an image from a checkout, write it yourself:

```sh
pnpm --dir web install --frozen-lockfile
uv run --no-project python -m scripts.third_party_notices
```

It needs PyPI, `uv` and `pnpm`, and takes about three minutes. CI's Wheel and sdist job, which the release runs as Package, writes it
before `uv build`, so a failed lookup fails the release before anything is built. The job checks that the wheel's copy
is the same file and that the sdist carries it, then uploads it as the `minibrain-notices` artifact: Release assets
lists it in `SHA256SUMS`, Sign and attest signs it, and GitHub Release attaches it. Inside, `hatch_build.py` force-includes it as
`minibrain/THIRD_PARTY_NOTICES.md` in the wheel and at the root of the sdist; a wheel built from that sdist reads it
from there.

- A build with no `web/node_modules` and no file stops: `hatch_build.py` raises after the UI check, naming the command
  above.
- `docker build .` from a checkout without the file writes it in the Dockerfile's `notices` stage, which starts from the
  web stage (its `web/node_modules`), adds `uv`, `uv.lock` and the three generator files and runs the command above with
  PyPI reachable; the wheel stage copies the file from there. A checkout that has the file keeps it: the stage copies it
  as `THIRD_PARTY_NOTICES.m[d]`, a wildcard that matches nothing is not an error, and the command runs only when the
  file is missing. The release never runs either stage; its images install CI's wheel, which carries the file.
- A file written earlier from older lockfiles is not detected locally: write it again after changing `uv.lock` or
  `web/pnpm-lock.yaml` before a local build you hand to anyone.
- `tests/test_third_party_notices.py` checks the generator against the small project in
  `tests/fixtures/third_party_notices` (a `uv.lock`, a kernels file and the expected output) with PyPI and the web
  listing faked, so it runs offline; it also checks the build hook's paths and its failure message.

## Vulnerability checks

[`scripts/audit_dependencies.py`](../scripts/audit_dependencies.py) fails on a known vulnerability rated high or
critical that has a fixed version, and lists the rest. It reads three reports:

| Scope | Report | Runs |
|---|---|---|
| `python` | `uv audit --frozen --no-dev` (every extra, OSV), with each finding's rating from GitHub's advisory on OSV | CI job Known vulnerabilities, every push |
| `web` | `pnpm audit --prod --json` in `web/` | CI job Known vulnerabilities, every push |
| `image` | `grype docker:<image> -o json` | Each Image job of a release or dry run, before the image is removed |

Run it locally with `uv run --no-project python scripts/audit_dependencies.py` (Python and web) or
`--image <grype.json>`. A finding with no rating counts as high; grype's Negligible counts as low. The image's base
stages run `apt-get upgrade`, so a security update published after the base image was pinned needs no new pin.

### Exceptions

An advisory that cannot be fixed yet, such as one in a base image or a package another one pins, goes in
[`scripts/audit_exceptions.toml`](../scripts/audit_exceptions.toml), one table per advisory and package:

```toml
[[exception]]
id = "CVE-2026-12345"
package = "openssl"
scope = "image"
reason = "Ubuntu has not published the fix for noble yet; minibrain does not use the affected API"
expires = 2027-01-15
```

- `id` matches the advisory or any of its aliases (GHSA, PYSEC, CVE), `package` the package name in the report, and
  `scope` is `python`, `web` or `image`. Every field is required.
- Keep `expires` within about a month. On that date the entry stops covering the finding and fails the check by
  itself: upgrade, or renew it with a new reason and date in a commit that says why.
- An entry nothing matches any more is listed as unused; remove it.

## PyPI

Publishing uses PyPI's Trusted Publishing: PyPI trusts a short-lived OIDC token from this workflow, so no API token is
stored anywhere. The `pypi` job in `release.yml` runs after the GitHub Release, so PyPI only gets versions that were
released in full. It uploads the same wheel and sdist the release attaches; `attestations: true` (the action's
default, set explicitly) signs a PEP 740 attestation for each through Sigstore with this workflow's OIDC identity, so
PyPI shows the provenance of each upload and `pypi-attestations verify pypi` checks it
([Verify a release](../docs/install/verify-release.md#verify-the-wheel-from-pypi)).

The GitHub environment `pypi` allows only `v*` tags and needs a required reviewer to approve each upload (step 6). On
2026-12-04 the v0.1.2 run's upload was still waiting for approval, so PyPI's newest stable version was 0.1.1 while
GitHub's was 0.1.2.

On pypi.org the account owner adds the trusted publisher (Your account → Publishing → Add a new pending publisher →
GitHub, signed in with two-factor authentication):

| Field | Value |
|---|---|
| PyPI Project Name | `minibrain` |
| Owner | `getminibrain` |
| Repository name | `minibrain` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

A pending publisher reserves nothing: the project is created by the first upload. The same form on test.pypi.org gives
a rehearsal target.

## Model catalogue

Installs from 0.2.2 on read a newer model catalogue from `https://getminibrain.com/catalog/v2.json` (Settings ›
Models › Model catalogue, **Check for updates** or **Check every day**); 0.2.0 and 0.2.1 read
`https://getminibrain.com/catalog.json`. The file is `minibrain/catalog/catalog.json` as `scripts/build_catalog.py`
writes it: `snapshot`, `source` and `entries`, each entry with the fields the builder writes, `license`, `license_name`
and `license_url` filled in, and `min_version`, the oldest minibrain release that runs it. An install leaves out entries
whose `min_version` is newer than the release it runs. The builder keeps an entry's `min_version` from the last build
and gives new entries the version in `pyproject.toml`; raise it by hand, or with `min_version` on the candidate, when an
entry starts needing a newer release (a new architecture, tool format or reasoning switch the catalogue claims).

### Publish a catalogue

`/catalog/v2.json` is how catalogue updates reach installs without a release. Publish there:

- after each stable release, that release's `minibrain/catalog/catalog.json`;
- between releases, `minibrain/catalog/catalog.json` from `main` once a catalogue change (a new model, a new variant, a
  fixed licence or revision) is merged and its CI is green, provided the file follows the rules below for every
  supported release from 0.2.2 on. An entry or variant that only `main` can run carries a `min_version` above the
  latest release, so released installs leave it out until they upgrade.

The getminibrain.com build (`scripts/docs.mjs` in its repository) copies the file byte for byte to `/catalog/v2.json`,
served as `application/json` over HTTPS, and to the models page. Its `CATALOG_COMMIT` names where the file comes from:

- Empty: the latest stable release, as the docs and changelog do, so a release's catalogue goes live when the Website
  job rebuilds the site.
- A minibrain commit's full SHA: `minibrain/catalog/catalog.json` at that commit, downloaded from GitHub; the docs and
  changelog still come from the release.

To publish from `main`:

1. Push the catalogue change to `main` and wait for CI to pass on its commit, or on a later `main` commit that
   holds it.
2. Set `CATALOG_COMMIT` in getminibrain.com's `scripts/docs.mjs` to that commit's full SHA and run `pnpm build`
   there: the build log reads `N catalogue models from <short SHA>`, and `public/catalog/v2.json` has the SHA-256 of
   `git show <SHA>:minibrain/catalog/catalog.json`.
3. Commit and push the site's `main`; Cloudflare Workers Builds deploys it in a few minutes.
4. Check it live: `curl -s https://getminibrain.com/catalog/v2.json | shasum -a 256` gives the same SHA-256, and
   `curl -sI https://getminibrain.com/catalog/v2.json` reads `content-type: application/json`.

Empty `CATALOG_COMMIT` again when the next stable release ships, so the site falls back to the release's file; a
commit left there keeps serving that commit's file after the release.

A missing or unreadable file only tells installs the catalogue could not be reached; they keep the one bundled with
their release. A later release that needs a form 0.2.2 cannot read gets its own file (`/catalog/v3.json`, its
default `MINIBRAIN_CATALOG_URL`), and `/catalog/v2.json` stays at a file 0.2.2 reads.

### Compatibility with older releases

From 0.2.2 on, an install skips, and names in the check's log, each model or variant it cannot read or that needs a
newer release, and updates the rest; it ignores fields it does not know. Only a file with no `snapshot` or `entries`
fails the check. So one published `/catalog/v2.json` serves every release from 0.2.2 on if it follows these rules:

- An entry or variant that an older supported release cannot run or read carries `min_version`, the oldest release
  that can. Set it on the variant when only that variant is new (a new format, file layout or runtime), so older
  releases keep the rest of the model. `requires` is for hardware (`accelerator`), not releases.
- Add fields freely; never change the type of a field older releases read, and never change the form of an existing
  variant: give it a new id. A sync removes the variants it is not given that nothing uses, so a variant an older
  release skips by its id would be removed from installs that had it.
- Never drop a variant from the published file to suit an older release: newer installs that sync it remove that
  variant too.

0.2.0 and 0.2.1 are stricter: they reject the whole file if any entry lacks a field, has a `min_version` that is not a
version, or names a file in a folder other than `tokenizer-compat`, and they ignore `min_version` on variants. The
GGUF variants whose files sit in a quant folder (`UD-Q4_K_XL/…`, `Q8_0/…`) are such entries, so a current catalogue
would fail every check on 0.2.0 and 0.2.1. Until both are unsupported, publish nothing at `/catalog.json`: those
installs keep their bundled catalogue and report the address unreachable. If they ever need an update, `/catalog.json`
takes a file built for them alone (no entry they reject), never the one at `/catalog/v2.json`.

## Website

getminibrain.com is a static site on Cloudflare Workers Builds, built from its own repository on every push. Its
`/docs` and changelog are the latest stable release's `docs/` and `CHANGELOG.md` (`DOCS_REF`, `release` by default),
and its docs version menu is read from the GitHub Releases API at build time. So a release shows there only after the site rebuilds, and the Website job asks for
that on every published release, pre-releases included (the menu lists the newest one).

One repository secret, `SITE_DEPLOY_HOOK`, holds the deploy hook URL: in Cloudflare, Workers & Pages ›
`getminibrain-com` › Settings › Builds › Deploy Hooks › create one on `main`. Anyone with the URL can start a build,
so keep it a secret and replace it if it leaks.

## Signing and provenance

Signing is keyless: no private key is stored anywhere. The Sign and attest job asks GitHub for an OIDC token
(`id-token: write`), Sigstore's certificate authority (Fulcio) turns it into a certificate valid for ten minutes that
names the workflow run, and every signature goes into Sigstore's public transparency log (Rekor). The certificate's
identity is the workflow file at the tag, which is what a verifier checks:

| Field | Value |
|---|---|
| Identity (certificate SAN) | `https://github.com/getminibrain/minibrain/.github/workflows/release.yml@refs/tags/v<version>` |
| OIDC issuer | `https://token.actions.githubusercontent.com` |

| Subject | Made with | Stored |
|---|---|---|
| Every release file, `SHA256SUMS` and `install.sh` included | `cosign sign-blob --bundle` | `<file>.sigstore.json` on the release |
| Both image indexes and the four per-architecture images | `cosign sign --recursive` on each index | Next to the image in GHCR, as an OCI referrer |
| SBOMs on the images: the Python and web SBOMs on both indexes, each image SBOM on its own image | `cosign attest --type cyclonedx` | GHCR |
| SLSA build provenance of the release files | `actions/attest` | GitHub's attestations API and `minibrain-provenance.sigstore.json` on the release |
| SLSA build provenance of both image indexes | `actions/attest` with `push-to-registry` | GitHub's attestations API and GHCR |
| The wheel and sdist on PyPI | `pypa/gh-action-pypi-publish` with `attestations: true` (PEP 740) | PyPI, next to each file |

- `scripts/sign_release.sh` does the cosign part and then checks each signature as a customer would: the identity
  above, the issuer and Sigstore's trusted root, with no network lookup for the transparency log (the bundles carry
  its inclusion proof). Last, it saves the CPU image with its signatures (`cosign save`) and checks the saved copy
  (`cosign verify --local-image`), as an air-gapped host does.
- `actions/attest` is the action `actions/attest-build-provenance` wraps since its v4. `create-storage-record: false`:
  storage records need an organization-owned repository.
- `trusted_root.json` is not attached to the release. A copy downloaded from the same place as the files proves
  nothing; a verifier gets it from Sigstore's TUF repository with cosign, whose TUF root is built in. The commands,
  online and offline: [Verify a release](../docs/install/verify-release.md).
- Update bundles (the roadmap's signed offline bundles for minibrain and base models) will reuse the blob signing:
  one more file per bundle with its `.sigstore.json`.
