#!/usr/bin/env bash
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
gate_start security
need uv curl python3

SCHEMATHESIS_VERSION=4.36.2
ZAP_IMAGE=${GATES_ZAP_IMAGE:-ghcr.io/zaproxy/zaproxy:stable@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c}

ensure_wheel
cleanup "pkill -f '$GATE_WORK/venv'"
install_wheel "$GATE_WORK/venv" "minibrain @ $(wheel_uri)"
python=$GATE_WORK/venv/bin/python

cd "$GATES_ROOT"
uv pip freeze --quiet --python "$python" >"$GATE_WORK/runtime.txt"
uv export --quiet --frozen --only-group dev --no-hashes --no-emit-project -o "$GATE_WORK/dev.txt"
uv pip compile --quiet --python "$python" --constraints "$GATE_WORK/runtime.txt" \
    --group pyproject.toml:dev -o "$GATE_WORK/dev.txt"
uv pip install --quiet --python "$python" -r "$GATE_WORK/dev.txt"
uv pip check --python "$python" || fail "the test tools clash with the versions the wheel installs"
cd "$GATE_WORK"
installed=$("$python" -I -c 'import minibrain, pathlib; print(pathlib.Path(minibrain.__file__).resolve())')
case "$installed" in
"$(cd "$GATE_WORK" && pwd -P)"/venv/*) say "minibrain comes from the wheel: $installed" ;;
*) fail "the attack suite would import minibrain from $installed, not the wheel" ;;
esac

site=$("$python" -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
printf '%s\n' "$GATES_ROOT" >"$site/minibrain-gate-tests.pth"
installed=$("$python" -I -c 'import minibrain, pathlib; print(pathlib.Path(minibrain.__file__).resolve())')
case "$installed" in
"$(cd "$GATE_WORK" && pwd -P)"/venv/*) ;;
*) fail "with the tests importable, minibrain comes from $installed, not the wheel" ;;
esac

say "the attack suite in tests/security against the installed wheel"
PYTHONSAFEPATH=1 "$python" -I -m pytest -q -p no:cacheprovider --import-mode=append \
    --rootdir "$GATES_ROOT" -c "$GATES_ROOT/pyproject.toml" -n 4 --timeout=600 "$GATES_ROOT/tests/security"

uv venv --quiet --python 3.12 "$GATE_WORK/fuzz"
uv pip install --quiet --python "$GATE_WORK/fuzz/bin/python" "schemathesis==$SCHEMATHESIS_VERSION"

zap=()
if docker info >/dev/null 2>&1; then
    mkdir -p "$GATE_WORK/zap"
    cp "$GATES_DIR/zap-rules.tsv" "$GATE_WORK/zap/"
    chmod -R a+rwX "$GATE_WORK/zap"
    zap=(--zap-image "$ZAP_IMAGE" --zap-dir "$GATE_WORK/zap")
elif [ -n "${CI:-}" ]; then
    fail "the ZAP baseline needs docker"
else
    say "docker is not running here: the ZAP baseline runs in CI"
fi

mkdir -p "$GATE_WORK/home"
say "the route sweep, headers, cookies, canaries and schemathesis over HTTP against minibrain serve"
MINIBRAIN_HOME=$GATE_WORK/home MINIBRAIN_OFFLINE=1 "$python" -I "$GATES_DIR/security_check.py" \
    "$GATE_WORK/venv/bin/minibrain" "$GATES_LOG_DIR/security-serve.log" \
    --schemathesis "$GATE_WORK/fuzz/bin/st" ${zap[@]+"${zap[@]}"}
