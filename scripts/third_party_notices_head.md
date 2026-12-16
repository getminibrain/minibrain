# Third-party notices

minibrain is licensed under the Apache License 2.0. This file names the third-party software and data that the wheel,
the Docker image and the web UI carry or install, with their licences: the DuckDB extensions the Docker image carries
and the general ability set and general instruction mix the wheel carries, then every Python and web dependency with
its licence text. Each build writes it from the lockfiles of the commit it builds. The wheel carries it as `minibrain/THIRD_PARTY_NOTICES.md`, the
Docker image has it inside the installed wheel, and each GitHub release has it attached. CI checks the dependency
licences against the project's policy ([supply chain](https://getminibrain.com/docs/operate/supply-chain)).

## DuckDB extensions

The image downloads these from extensions.duckdb.org for its DuckDB version (v2.0.0) and platform, unchanged and
signed by DuckDB (`Dockerfile`, `extensions` stage). The wheel carries none.

| Extension | Source | Licence |
|---|---|---|
| httpfs | [duckdb/duckdb-httpfs](https://github.com/duckdb/duckdb-httpfs) | MIT |
| postgres_scanner | [duckdb/duckdb-postgres](https://github.com/duckdb/duckdb-postgres) | MIT |
| iceberg | [duckdb/duckdb-iceberg](https://github.com/duckdb/duckdb-iceberg) | MIT |
| avro | [duckdb/duckdb-avro](https://github.com/duckdb/duckdb-avro) | MIT |
| delta | [duckdb/duckdb-delta](https://github.com/duckdb/duckdb-delta) at `9dcfb65` | MIT |
| mysql_scanner, only with `INCLUDE_MYSQL=true` | [duckdb/duckdb-mysql](https://github.com/duckdb/duckdb-mysql) | MIT; links the MySQL client library (GPLv2 with the Universal FOSS Exception) |

Each is Copyright 2018-2025 Stichting DuckDB Foundation (avro: 2018-2024), under the MIT License:

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## delta-kernel-rs

The delta extension links [delta-io/delta-kernel-rs](https://github.com/delta-io/delta-kernel-rs) v0.28.0, under the
[Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0). Its NOTICE:

> The Delta Kernel Rust project
> Copyright 2023-2024 The Delta Kernel Rust Authors
> Licensed under The Apache-2.0 Licence

The kernel's NOTICE lists the crates it includes (arrow-rs, bytes, chrono and others). Among them, the ones that do
network I/O and cryptography, found in the v2.0.0 binaries:

| Crate | Version | Licence |
|---|---|---|
| object_store | 0.13.2 | MIT OR Apache-2.0 |
| reqwest | 0.12.28, 0.13.2 | MIT OR Apache-2.0 |
| hyper-rustls | 0.27.7 | Apache-2.0 OR ISC OR MIT |
| rustls | 0.23.37 | Apache-2.0 OR ISC OR MIT |
| rustls-platform-verifier | 0.6.2 | MIT OR Apache-2.0 |
| ring | 0.17.14 | Apache-2.0 AND ISC |
| aws-lc-rs | 1.16.2 | ISC AND (Apache-2.0 OR ISC) |

minibrain keeps that code off the network: Delta tables are read from folders on the server only
([network and ports](https://getminibrain.com/docs/operate/network)).

## General ability set

`minibrain/tasks/general/` holds 200 rows from each of three public benchmarks, unchanged apart from the selection
(`scripts/build_general_suite.py`: rows ordered by the SHA-256 of their key or question, the first 200 kept; IFEval rows
that need language detection or more than 300 words are left out, and MMLU rows are taken in turn from each subject).
Every version is scored on them offline for its general ability.

| File | Benchmark | Source | Licence |
|---|---|---|---|
| `instructions.jsonl` | IFEval, instruction following | [google/IFEval](https://huggingface.co/datasets/google/IFEval), `ifeval_input_data.jsonl` | Apache-2.0 |
| `maths.jsonl` | GSM8K, maths word problems | [openai/gsm8k](https://huggingface.co/datasets/openai/gsm8k), `main` test split | MIT |
| `knowledge.jsonl` | MMLU, general knowledge | [cais/mmlu](https://huggingface.co/datasets/cais/mmlu), `all` test split | MIT |

IFEval is by Jeffrey Zhou, Tianjian Lu, Swaroop Mishra, Siddhartha Brahma, Sujoy Basu, Yi Luan, Denny Zhou and Le Hou
(Google), released under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0); its checks are
reimplemented in `minibrain/tasks/instruction_checks.py`, with sentences counted by punctuation rather than NLTK.

GSM8K is Copyright (c) 2021 OpenAI, and MMLU is Copyright (c) 2020 Dan Hendrycks, each under the MIT License:

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## General instruction mix

`minibrain/tasks/general_mix/general-chat-1.jsonl` holds 2,798 single-turn English chats from
[OpenAssistant/oasst2](https://huggingface.co/datasets/OpenAssistant/oasst2) at commit
`179dd21fc55192153d94adb0e0ce8f69e222bf75` (`2023-11-05_oasst2_ready.trees.jsonl.gz`): each a reviewed question and
its top-ranked answer, unchanged apart from the selection (`scripts/build_general_mix.py`). SFT and full fine-tuning
runs mix a share of them into their training rows. The file's SHA-256 is
`e3fa561232b1017e55a17d44b99c7d78dcfb5fa30769cbb334e2accfcb001984`.

The OpenAssistant Conversations dataset is by the OpenAssistant contributors and LAION, released under the
[Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) (Köpf et al., "OpenAssistant Conversations:
Democratizing Large Language Model Alignment", 2023).
