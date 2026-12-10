#!/usr/bin/env bash
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
gate_start hsm
need uv softhsm2-util

library=""
for candidate in /usr/lib/softhsm/libsofthsm2.so /usr/lib/x86_64-linux-gnu/softhsm/libsofthsm2.so \
    /usr/lib/aarch64-linux-gnu/softhsm/libsofthsm2.so /opt/homebrew/lib/softhsm/libsofthsm2.so \
    /usr/local/lib/softhsm/libsofthsm2.so; do
    if [ -f "$candidate" ]; then
        library=$candidate
        break
    fi
done
[ -n "$library" ] || fail "no libsofthsm2.so found: install SoftHSM2"

cleanup "pkill -f '$GATE_WORK/venv'"
ensure_wheel
mkdir -p "$GATE_WORK/tokens" "$GATE_WORK/home"
printf 'directories.tokendir = %s\nobjectstore.backend = file\nlog.level = INFO\n' "$GATE_WORK/tokens" \
    >"$GATE_WORK/softhsm2.conf"
export SOFTHSM2_CONF=$GATE_WORK/softhsm2.conf
pin=246813579
softhsm2-util --init-token --free --label minibrain --so-pin 12345678 --pin "$pin"

uv venv --quiet --python 3.12 "$GATE_WORK/venv"
wheel=$(wheel_file)
UV_TORCH_BACKEND=cpu uv pip install --quiet --python "$GATE_WORK/venv/bin/python" "minibrain[hsm] @ file://$wheel"

export MINIBRAIN_HSM_PIN=$pin MINIBRAIN_HOME=$GATE_WORK/home
"$GATE_WORK/venv/bin/python" -I "$GATES_DIR/hsm_check.py" "$GATE_WORK/venv/bin/minibrain" "$library" "$GATE_WORK/serve.log"
