#!/usr/bin/env bash
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
gate_start smoke
need uv

ensure_wheel
cleanup "pkill -f '$GATE_WORK/venv'"
install_wheel "$GATE_WORK/venv" "minibrain @ file://$(wheel_file)"
version=$(basename "$(wheel_file)" | cut -d- -f2)
installed=$("$GATE_WORK/venv/bin/python" -I -c 'import importlib.metadata as m; print(m.version("minibrain"))')
[ "$installed" = "$version" ] || fail "installed $installed, expected $version"

HF_HOME=$(hf_cache_dir)
export HF_HOME
"$GATE_WORK/venv/bin/python" -I "$GATES_ROOT/scripts/release_smoke.py" \
    --command "$GATE_WORK/venv/bin/minibrain" --no-train
