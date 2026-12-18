# Contributing

Bug reports, ideas and pull requests are welcome.

## Before you start

- A bug or an idea: open an issue with one of the forms.
- A security problem: follow [SECURITY.md](SECURITY.md), never a public issue.
- A larger change: open an issue first, so we can agree on the approach before you spend time on it.

## Develop

Needs [uv](https://docs.astral.sh/uv/), Node with pnpm, and [mise](https://mise.jdx.dev).

```sh
mise run setup    # install Python and web dependencies
mise run dev      # API and worker on :8000, UI with hot reload on :5173
mise run check    # tests, ruff, pyright, biome, tsc
mise run build    # wheel with the built UI inside
mise run e2e      # the core journey in a browser, with fake serving and jobs
```

Inside the repo, with mise activated in your shell, `minibrain <command>` runs the repo's version against the dev
install in `.minibrain/` (for example `minibrain backup` or `minibrain admin reset-password`); `mise exec -- minibrain
<command>` does the same without activation.

`mise run setup-link` prints a fresh link to create the first admin; `mise run api-types` regenerates the TypeScript
client after API changes.

## Pull requests

- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org): `type(scope): summary`, with
  `feat`, `fix`, `refactor`, `style`, `docs`, `test`, `chore`, `build` or `ci`.
- `mise run check` passes. CI also checks dependency licences and known vulnerabilities, and builds the wheel with
  the third-party notices.
- Tests that attack minibrain (SQL escapes, path tricks, forged tokens: anything a pen test would try) go in
  `tests/security/`. They run with the rest of the suite on every pull request.
- A change people will notice updates the pages under `docs/` that describe it and adds a line to `CHANGELOG.md`, in
  the same pull request.
- A new dependency needs a licence the policy allows ([Supply chain](docs/operate/supply-chain.md#dependency-licences)).
  `THIRD_PARTY_NOTICES.md` is written at build time and not committed: a local `uv build` writes it after the UI
  build, which needs PyPI and about three minutes; to build an image locally, write it first with
  `uv run --no-project python -m scripts.third_party_notices`.

## Contributor licence agreement

Before we can merge your first pull request, you sign the [contributor licence agreement](CLA.md). The CLA check
comments on your pull request; reply with exactly:

> I have read the CLA Document and I hereby sign the CLA

You sign once, and it covers your later pull requests. You keep the copyright in your contributions; the agreement
lets the minibrain maintainers distribute them with minibrain, and passes to a company they form to carry on the
project.
