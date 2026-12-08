# Contributing

Bug reports, ideas and pull requests are welcome.

## Before you start

- A bug or an idea: open an issue with one of the forms.
- A security problem: follow [SECURITY.md](SECURITY.md), never a public issue.
- A larger change: open an issue first, so we can agree on the approach before you spend time on it.

## Develop

[README › Develop](README.md#develop) has the setup. In short:

```sh
mise run setup    # install Python and web dependencies
mise run dev      # API and worker on :8000, UI with hot reload on :5173
mise run check    # tests, ruff, pyright, biome, tsc
```

## Pull requests

- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org): `type(scope): summary`, with
  `feat`, `fix`, `refactor`, `style`, `docs`, `test`, `chore`, `build` or `ci`.
- `mise run check` passes. CI also checks dependency licences and known vulnerabilities, and builds the wheel with
  the third-party notices.
- Tests that attack minibrain (SQL escapes, path tricks, forged tokens: anything a pen test would try) go in
  `tests/security/`. They run with the rest of the suite on every pull request.
- A change people will notice updates the pages under `docs/` that describe it and adds a line to `CHANGELOG.md`, in
  the same pull request.
- A new dependency needs a licence the policy allows ([Supply chain](docs/security/supply-chain.md#dependency-licences)).
  `THIRD_PARTY_NOTICES.md` is written at build time and not committed; to build a wheel or image locally, write it
  first with `uv run --no-project python -m scripts.third_party_notices`.

## Contributor licence agreement

Before we can merge your first pull request, you sign the [contributor licence agreement](CLA.md). The CLA check
comments on your pull request; reply with exactly:

> I have read the CLA Document and I hereby sign the CLA

You sign once, and it covers your later pull requests. You keep the copyright in your contributions; the agreement
lets the minibrain maintainers distribute them with minibrain, and passes to a company they form to carry on the
project.
