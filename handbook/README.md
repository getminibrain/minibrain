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
| [`releasing.md`](releasing.md) | How to cut a release, what a tag produces, PyPI, the website rebuild, signing and provenance | Before tagging a release or changing `release.yml` |
| [`v1-checklist.md`](v1-checklist.md) | Hands-on checks for each v1 feature, marked when they need a GPU, a cluster or a paid account | When testing v1 by hand, such as on a rented GPU day |
| [`writing/`](writing/) | Per docs section (API, guides, install, operations, security): internals too deep for the user pages, and the rules for writing them. [`writing/guides.md`](writing/guides.md) has the docs and test coverage rules | Before writing or changing the matching section of `docs/` |
| [`../ROADMAP.md`](../ROADMAP.md) | What is not built yet (the rest of v1, v2, v3) and the principles | Only when planning something not built yet |
