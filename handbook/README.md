# Handbook

Internal files for people and agents working on minibrain. None of it is published: getminibrain.com builds its docs
from `docs/` and `CHANGELOG.md` only, and `scripts/check_product.py` fails on any page in `docs/` outside the published
groups.

Each fact lives in one place:

| Question | Where |
|---|---|
| What exists? | [`product.md`](product.md) |
| How does it work for users? | [`../docs/`](../docs/), the website |
| Why is it that way? | [`decisions.md`](decisions.md) |
| What did we measure? | [`findings.md`](findings.md) |
| What is not built yet? | [`../ROADMAP.md`](../ROADMAP.md) |

## Files

| File | Holds | Read it |
|---|---|---|
| [`decisions.md`](decisions.md) | Every settled decision, one line each with its date and reason, grouped by area | Before changing anything: read the area you touch. Add a line in the same commit as any new decision |
| [`product.md`](product.md) | The feature inventory: each feature's status (shipped, partial, planned), users, value, where it lives, its docs page and its tests. `scripts/check_product.py` checks it against the routes, commands, config, docs and tests | Search it for the area you touch. Update it in the same commit as any user-facing change |
| [`findings.md`](findings.md) | Measured results that shaped the design: prompting against LoRA, the training memory planner on Apple silicon | Before changing training, the planner or how scores are judged. Add a section when a measurement changes a design |
| [`security.md`](security.md) | What must hold for security (the invariants), which tests and checks prove each, and how to add a route, a secret, an outbound call, SQL or a file path safely | Before adding any of those, or changing a test in `tests/security/` |
| [`releasing.md`](releasing.md) | How to cut a release, what a tag produces, PyPI, the website rebuild, signing and provenance | Before tagging a release or changing `release.yml` |
| [`writing/`](writing/) | Per docs section (API, build, install, operations, security): internals too deep for the user pages, and the rules for writing them. [`writing/guides.md`](writing/guides.md) has the docs and test coverage rules | Before writing or changing the matching section of `docs/` |
| [`../ROADMAP.md`](../ROADMAP.md) | Where minibrain is heading, at a high level, and the principles; the detailed plan is private | Only when planning something not built yet |
