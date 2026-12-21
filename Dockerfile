ARG VARIANT=cuda
ARG PYTHON_VERSION=3.12.16
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490
ARG NODE_IMAGE=node:24.21.0-trixie-slim@sha256:173f125896c3b47ddf056734c7ea789d04595a6a08769a8f78e0df642781fb66
ARG PYTHON_IMAGE=python:3.12.16-slim-trixie@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
ARG CUDA_IMAGE=nvidia/cuda:13.2.1-base-ubuntu24.04@sha256:7be56e69d8ae7c3648b8fca009fa35980ecd9c6eefaafbff3ee8c224e0043eb5
ARG CUDA_DEVEL_IMAGE=nvidia/cuda:13.2.1-devel-ubuntu24.04@sha256:44a9504c6dfb50b1241464241b02a93871928f373de6f5a644cf5fe9f080aa63

FROM ${UV_IMAGE} AS uv

FROM ${NODE_IMAGE} AS web
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 CI=true
WORKDIR /src/web
COPY web/package.json web/pnpm-lock.yaml ./
RUN corepack enable && corepack install
RUN --mount=type=cache,id=minibrain-pnpm,target=/pnpm/store pnpm install --frozen-lockfile --store-dir /pnpm/store
COPY web/ ./
RUN pnpm build

FROM ${PYTHON_IMAGE} AS python
COPY --from=uv /uv /uvx /usr/local/bin/
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy

FROM python AS lock
WORKDIR /src
COPY pyproject.toml uv.lock ./
RUN mkdir /lock \
    && export_lock() { uv export --frozen --no-dev --no-emit-project --extra postgres --extra qlora --no-header --no-annotate "$@"; } \
    && export_lock --no-hashes -o /lock/all.txt \
    && export_lock --no-hashes --prune torch -o /lock/without-torch.txt \
    && grep -vxFf /lock/without-torch.txt /lock/all.txt > /lock/torch.txt \
    && export_lock --prune torch -o /lock/requirements.txt \
    && uv export --frozen --only-group dev --no-emit-project --no-header --no-annotate --no-hashes -o /lock/build.txt \
    && rm /lock/all.txt /lock/without-torch.txt

FROM web AS notices
COPY --from=uv /uv /uvx /usr/local/bin/
WORKDIR /src
COPY pyproject.toml uv.lock THIRD_PARTY_NOTICES.m[d] ./
COPY scripts/check_licences.py scripts/third_party_notices.py scripts/third_party_notices_head.md scripts/
COPY deploy/image/cuda-kernels.txt deploy/image/
RUN --mount=type=cache,id=minibrain-pnpm,target=/pnpm/store \
    if [ ! -f THIRD_PARTY_NOTICES.md ]; then \
        apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/* \
        && (cd web && pnpm install --frozen-lockfile --store-dir /pnpm/store) \
        && npm_config_store_dir=/pnpm/store uv run --no-project --python 3.12 python -m scripts.third_party_notices; \
    fi

FROM python AS wheel-build
WORKDIR /src
COPY --from=lock /lock/build.txt /lock/build.txt
COPY CHANGELOG.md LICENSE README.md hatch_build.py pyproject.toml ./
COPY --from=notices /src/THIRD_PARTY_NOTICES.md ./
COPY demo_data/ demo_data/
COPY docs/assets/screenshots/ docs/assets/screenshots/
COPY minibrain/ minibrain/
COPY --from=web /src/web/dist/ web/dist/
ARG COMMIT=""
RUN --mount=type=cache,id=minibrain-uv,target=/root/.cache/uv \
    MINIBRAIN_BUILD_COMMIT="${COMMIT}" uv build --wheel --out-dir /dist --build-constraint /lock/build.txt

FROM scratch AS wheel
COPY --from=wheel-build /dist/ /

FROM python AS extensions
ENV VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:${PATH}
RUN --mount=type=cache,id=minibrain-uv,target=/root/.cache/uv \
    --mount=type=bind,from=lock,source=/lock/requirements.txt,target=/lock/requirements.txt \
    uv venv /opt/venv && uv pip install --require-hashes --no-deps --requirement /lock/requirements.txt
RUN --mount=type=bind,from=wheel,target=/dist uv pip install --no-deps /dist/minibrain-*.whl
ARG INCLUDE_MYSQL=false
RUN set -- httpfs postgres_scanner iceberg avro delta \
    && if [ "${INCLUDE_MYSQL}" = "true" ]; then set -- "$@" mysql_scanner; fi \
    && MINIBRAIN_HOME=/tmp/minibrain minibrain extensions download --to /extensions "$@"

FROM ${CUDA_DEVEL_IMAGE} AS kernels-cuda
ARG PYTHON_VERSION
COPY --from=uv /uv /uvx /usr/local/bin/
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy \
    VIRTUAL_ENV=/opt/kernels PATH=/opt/kernels/bin:${PATH}
RUN uv python install "${PYTHON_VERSION}" && uv venv --seed --python "${PYTHON_VERSION}" /opt/kernels
ARG TORCH_BACKEND=cu132
RUN --mount=type=cache,id=minibrain-uv,target=/root/.cache/uv \
    --mount=type=bind,from=lock,source=/lock/torch.txt,target=/lock/torch.txt \
    UV_TORCH_BACKEND=${TORCH_BACKEND} uv pip install --constraint /lock/torch.txt torch \
    && uv pip install setuptools==84.2.1 packaging==26.3 ninja==1.13.0 wheel==0.47.0
COPY deploy/image/cuda-kernels.txt /kernels/requirements.txt
RUN CAUSAL_CONV1D_FORCE_BUILD=TRUE MAX_JOBS=4 python -m pip wheel --no-deps --no-build-isolation --require-hashes \
    --requirement /kernels/requirements.txt --wheel-dir /kernels/wheels

FROM scratch AS kernel-wheels-cuda
COPY --from=kernels-cuda /kernels/wheels/ /

FROM scratch AS kernel-wheels-cpu

FROM kernel-wheels-${VARIANT} AS kernel-wheels

FROM ${CUDA_IMAGE} AS base-cuda
ARG PYTHON_VERSION
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates gcc libc6-dev tini \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /uvx /usr/local/bin/
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy
RUN uv python install "${PYTHON_VERSION}" && uv venv --python "${PYTHON_VERSION}" /opt/minibrain
ARG TORCH_BACKEND=cu132
ENV UV_TORCH_BACKEND=${TORCH_BACKEND}

FROM python AS base-cpu
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends tini \
    && rm -rf /var/lib/apt/lists/*
RUN uv venv --python /usr/local/bin/python3 /opt/minibrain
ARG TORCH_BACKEND=cpu
ENV UV_TORCH_BACKEND=${TORCH_BACKEND}

FROM base-${VARIANT} AS runtime
ENV VIRTUAL_ENV=/opt/minibrain PATH=/opt/minibrain/bin:${PATH} UV_COMPILE_BYTECODE=1
RUN if id ubuntu >/dev/null 2>&1; then userdel --remove ubuntu; fi \
    && useradd --uid 1000 --user-group --create-home --shell /usr/sbin/nologin minibrain \
    && install -d -o minibrain -g minibrain /data
RUN --mount=type=cache,id=minibrain-uv,target=/root/.cache/uv \
    --mount=type=bind,from=lock,source=/lock/torch.txt,target=/lock/torch.txt \
    uv pip install --constraint /lock/torch.txt torch
RUN --mount=type=cache,id=minibrain-uv,target=/root/.cache/uv \
    --mount=type=bind,from=lock,source=/lock/requirements.txt,target=/lock/requirements.txt \
    uv pip install --require-hashes --no-deps --requirement /lock/requirements.txt
RUN --mount=type=bind,from=kernel-wheels,target=/kernels \
    if [ -n "$(ls -A /kernels)" ]; then uv pip install --no-deps /kernels/*.whl; fi
COPY --from=extensions /extensions /opt/duckdb-extensions
RUN --mount=type=bind,from=wheel,target=/dist \
    uv pip install --no-deps /dist/minibrain-*.whl
ARG OS_UPDATES=""
RUN echo "operating system updates as of ${OS_UPDATES}" \
    && apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
ENV MINIBRAIN_HOME=/data \
    MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY=/opt/duckdb-extensions \
    HF_HOME=/data/huggingface \
    HF_HUB_DISABLE_TELEMETRY=1 \
    PYTHONUNBUFFERED=1
USER minibrain
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request as r; r.build_opener(r.ProxyHandler({})).open('http://127.0.0.1:8000/healthz', timeout=4)"]
ENTRYPOINT ["tini", "--", "minibrain"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
ARG COMMIT=""
LABEL org.opencontainers.image.title="minibrain" \
      org.opencontainers.image.description="Private AI platform: train, evaluate and serve models of any size on your own data and hardware" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.source="https://github.com/getminibrain/minibrain" \
      org.opencontainers.image.revision="${COMMIT}"
