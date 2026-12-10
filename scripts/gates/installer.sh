#!/usr/bin/env bash
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
gate_start installer
need docker uv

ensure_wheel
wheel=$(wheel_file)
version=$(basename "$wheel" | cut -d- -f2)

release=$GATE_WORK/release
mkdir -p "$release" "$GATES_CACHE/uv"
hf=$(hf_cache_dir)
cp "$wheel" "$release/"
cp "$GATES_ROOT/install.sh" "$release/install.sh"
printf '%s  %s\n' "$(sha256_file "$wheel")" "$(basename "$wheel")" >"$release/SHA256SUMS"

name=mbgate-installer
cleanup "docker rm -f $name"
docker rm -f "$name" || true
docker run -d --name "$name" \
    -v "$release:/release:ro" -v "$GATES_ROOT/scripts/release_smoke.py:/smoke/release_smoke.py:ro" \
    -v "$hf:/cache/hf" -v "$GATES_CACHE/uv:/cache/uv" \
    -e MINIBRAIN_TELEMETRY=0 -e HF_HOME=/cache/hf -e UV_CACHE_DIR=/cache/uv -e UV_LINK_MODE=copy \
    ubuntu:24.04 sleep infinity

docker exec "$name" sh -c 'apt-get update -qq && apt-get install -y -qq curl ca-certificates'

docker exec -e MINIBRAIN_RELEASE_BASE=file:///release "$name" sh /release/install.sh --no-start | tee "$GATE_WORK/install.out"
grep -q "SHA-256 checked: minibrain-$version-py3-none-any.whl" "$GATE_WORK/install.out" || fail "the installer did not check the wheel"
grep -q "minibrain $version installed" "$GATE_WORK/install.out" || fail "the installer did not report $version installed"

listed=$(docker exec "$name" sh -c '$HOME/.local/bin/uv tool list')
say "uv tool list: $listed"
printf '%s' "$listed" | grep -q "minibrain v$version" || fail "uv tool list does not show minibrain v$version"
docker exec "$name" sh -c '$HOME/.local/bin/minibrain --help' >/dev/null

docker exec "$name" sh -c 'PATH=$HOME/.local/bin:$PATH uv run --no-project --quiet --with httpx python -I /smoke/release_smoke.py --command minibrain --no-train --slow-stop 30'
