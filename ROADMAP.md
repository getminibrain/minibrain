# minibrain roadmap

Where minibrain is heading, at a high level. Plans change as people use it: an item here is a direction, not a promise
or a date. What exists today is in the [docs](https://getminibrain.com/docs) and the [changelog](CHANGELOG.md).

minibrain is a private platform for building models of any size on your own data: point it at a data source, build
examples, train, evaluate against the base and serve an OpenAI-compatible API, with many models per install, on your
own servers, in your VPC or in the cloud.

## Principles

- Easy first: one product, one command, on your own servers or cloud, nothing to assemble. Every feature keeps the
  path from data to a live model straightforward.
- Any size: a small base where latency and cost matter, a large one where breadth matters; one task or a general
  assistant for a domain.
- A model learns behaviour (task, format, house style, labels) and stable domain knowledge; exact, changing or citable
  facts come from its index, built from the same sources.
- Train only when it pays off: every model starts prompt-only, and the evaluation shows whether a trained version
  beats it on score, latency or cost.
- Gated on scores: a version goes live only when it passes its rule, a version that was live can always come back, and
  training or scoring never changes what is live.
- Private: on your hardware or cloud, connected by default, air-gapped as an option. Nothing leaves the install unless
  someone points it somewhere; anonymous usage counts are the one default, with one switch to turn them off.
- You own the result: weights, data, evaluations and the decision when anything changes.
- Standards: Hugging Face transformers, PEFT and TRL; the OpenAI API.

## The core journey

1. **Install** on one server and sign in as the admin.
2. **Add data**: upload a file or connect a database; it becomes a dataset with held-out rows set aside.
3. **Add a model**: a base, a dataset (or none yet) and what the task needs.
4. **Baseline**: version 0 is scored as soon as there are rows to score it on.
5. **Train**: one click; the new version is scored on the same rows.
6. **Deploy** the version that passes its rule.
7. **Connect**: create an API key; apps call `/v1` with the model's name.
8. **Run**: requests, latency, errors and cost per version; every change in the audit log.
9. **Improve**: reviewed feedback and new data lead to the next version.
10. **Own it**: weights, data, scores and logs stay with you; export at any time.

## v1: what is left

### Models and training

- General instruction data mixed into training, so a tuned model keeps its general abilities.
- Models larger than one GPU on one machine, for serving and training.
- Several copies of a busy model on one machine.

### Before release

- Runs on real GPU servers as a release gate, with tested reference hardware and sizing guidance.
- A simplification pass, page-by-page reviews, a security review and a documentation pass.
- Signed releases, and more end-to-end tests of what a person walks through.

## Large datasets

Training on data that does not fit in memory or on one GPU: streaming training data, several GPUs and then several
machines, continued pretraining on a domain corpus, checkpoints for long runs, and an estimate of time and cost before a
run starts.

## v2

- Teacher models: a larger local or API model that labels, generates and checks training data, and that smaller models
  learn from.
- Labelling at scale: review similar rows together, with label guides.
- Air-gapped installs and offline updates, carried across by disk and verified offline.
- More data: API connectors for common business tools, and retraining when new data arrives.
- Retrieval: documents with their access rights from common document stores, better ranking, and models trained to
  answer from their index.
- Training: several machines, hyperparameter search, saved recipes, vision-language models.
- Cloud pools: connect your own GPU cloud account; minibrain starts a machine there when a job needs one and stops it
  after, under a spend cap. Compute, billing and data stay in your account; minibrain never rents or resells GPUs.
- Improve: automatic retraining when enough feedback arrives, and review only where the model is unsure.
- Agents: evaluate and train multi-turn tool use.
- Models and serving: more import and export formats, batch jobs, dedicated instances for busy models, AMD GPUs.
- Infrastructure: separate services, Kubernetes and Slurm launchers, upgrades without downtime.
- Security and compliance: a FIPS mode, hardened images, more sign-in options, compliance mappings, teams.
- Operations: notifications by email and webhook, global search, guided setup.

## v3

- Managed compute: GPUs run by us, opt-in per install and never the default, for teams without hardware. The interface
  says plainly when data and weights leave your network.

## Later

Ideas not yet placed in a release, such as reading lakehouse tables without copying them, GPU machines that need no
open ports, engines that survive a worker restart, rules that train and deploy on their own, and a chat app for
everyone in an organisation.
