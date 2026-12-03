
## Python packages

`scripts/third_party_notices.py` writes the rest of this file from `uv.lock` and `web/pnpm-lock.yaml` when
minibrain is built: every Python package the wheel can install, with every extra and no dev tools, and every
production dependency of the web UI. The tables give each package's version and licence; the licence texts follow, as
each package ships them, with the copyright lines they carry. A text shipped by several packages is printed once.

| Package | Version | Licence |
|---|---|---|
| idna | 3.10 | BSD-3-Clause |
| six | 1.17.0 | MIT |

## Web packages

| Package | Version | Licence |
|---|---|---|
| left-pad | 1.3.0 | MIT |
| once | 1.4.0 | ISC |

## CUDA image packages

The CUDA image also installs these, pinned in `deploy/image/cuda-kernels.txt`.

| Package | Version | Licence |
|---|---|---|
| causal-conv1d | 1.7.0 | BSD |

## Licence texts

### causal-conv1d 1.7.0 (AUTHORS)

~~~text
Tri Dao
~~~

### idna 3.10 (LICENSE.md)

~~~text
BSD 3-Clause License

Copyright (c) 2013-2024, Kim Davies and contributors.
~~~

### left-pad 1.3.0 (LICENSE), six 1.17.0 (LICENSE)

~~~text
MIT License

Copyright (c) 2024 Someone

Permission is hereby granted
~~~

### Packages that ship no licence file

Their licence is the one the tables name:

- once 1.4.0 (no licence file)
