#!/bin/sh
set -eu

repo="getminibrain/minibrain"
python_version="3.12"
issuer="https://token.actions.githubusercontent.com"
workflow="https://github.com/${repo}/.github/workflows/release.yml"
workflow_pattern="^https://github\\.com/getminibrain/minibrain/\\.github/workflows/release\\.yml@refs/tags/v[0-9]"
uv_version="0.13.16"
uv_installer="https://astral.sh/uv/${uv_version}/install.sh"
uv_installer_sha256="dfc0f16c69c46a5c94a153d6f77c36705a272dbb98b0ec6ce5dcfc0d6bf3742a"

mode=native
variant=""
install_uv=yes
modify_path=yes
start=ask
if [ -n "${MINIBRAIN_NO_MODIFY_PATH:-}" ]; then
    modify_path=no
fi
version="${MINIBRAIN_VERSION:-}"
extras="${MINIBRAIN_EXTRAS-}"
extras_given=no
if [ -n "${MINIBRAIN_EXTRAS+set}" ]; then
    extras_given=yes
fi
image="${MINIBRAIN_IMAGE:-ghcr.io/${repo}}"
workdir=""
started_at=$(date +%s)
quickstart="https://getminibrain.com/docs/get-started/quickstart"
home_mark="~"

usage() {
    cat <<EOF
Install minibrain from its GitHub Release.

  curl -LsSf https://getminibrain.com/install.sh | sh
  curl -LsSf https://getminibrain.com/install.sh | sh -s -- --docker

Options:
  --docker          Pull the Docker image instead and print the command that runs it
  --cpu, --cuda     The image --docker pulls (default: cuda when nvidia-smi sees a GPU, else cpu)
  --version V       Install release V instead of the latest (same as MINIBRAIN_VERSION=V)
  --extras A,B      Install these optional extras, such as postgres,qlora; empty installs none
                    (default: the extras of the minibrain this replaces)
  --no-install-uv   Stop and explain instead of installing uv when it is missing
  --no-modify-path  Leave shell startup files alone instead of putting minibrain on PATH
  --start           Start minibrain when installed, without asking
  --no-start        Do not offer to start minibrain
  -h, --help        Show this help

Environment:
  MINIBRAIN_VERSION       Release to install, such as 0.1.0 (default: the latest)
  MINIBRAIN_EXTRAS        Same as --extras
  MINIBRAIN_RELEASE_BASE  URL of a folder holding one release's files, such as a mirror (default: GitHub Releases)
  MINIBRAIN_IMAGE         Image repository for --docker (default: ghcr.io/${repo})
  MINIBRAIN_NO_MODIFY_PATH=1  Same as --no-modify-path
  UV_TORCH_BACKEND        PyTorch build for uv (default on Linux: auto, picked from the GPU driver)

The wheel is checked against the release's SHA256SUMS. When cosign is installed, SHA256SUMS
(or the image, with --docker) is also checked against its Sigstore signature from the release workflow.
EOF
}

say() {
    printf '%s\n' "$*"
}

say_thanks() {
    say ""
    say "Thank you for trying minibrain. Ideas or problems: https://github.com/getminibrain/minibrain/discussions"
}

say_usage_counts() {
    say "It sends anonymous usage counts once a day, never prompts, data or names. MINIBRAIN_TELEMETRY=0 turns them off."
}

styled() {
    [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-}" != dumb ]
}

headline() {
    if styled; then
        printf '\033[1;32m✓\033[0m \033[1m%s\033[0m\n' "$*"
    else
        printf '%s\n' "$*"
    fi
}

elapsed() {
    seconds=$(($(date +%s) - started_at))
    if [ "$seconds" -ge 60 ]; then
        printf '%d min %d s' $((seconds / 60)) $((seconds % 60))
    else
        printf '%d s' "$seconds"
    fi
}

hardware() {
    if [ "$os" = macos ]; then
        printf 'Apple silicon: trains and serves on the Metal GPU'
    elif has nvidia-smi && gpu=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -n 1) && [ -n "$gpu" ]; then
        printf 'NVIDIA %s: trains and serves with CUDA' "${gpu#NVIDIA }"
    elif has rocminfo && rocminfo >/dev/null 2>&1; then
        printf 'AMD GPU: trains and serves with ROCm'
    else
        printf 'No GPU found: runs on the CPU, which suits the smallest models'
    fi
}

can_ask() {
    [ -t 1 ] && [ -z "${CI:-}" ] && { : </dev/tty; } 2>/dev/null
}

wants_start() {
    case "$start" in
        (yes) return 0 ;;
        (no) return 1 ;;
    esac
    can_ask || return 1
    printf '\nStart minibrain now? [Y/n] '
    read -r answer </dev/tty || return 1
    case "$answer" in
        ("" | [Yy]*) return 0 ;;
        (*) return 1 ;;
    esac
}

fail() {
    printf 'minibrain install: %s\n' "$*" >&2
    exit 1
}

has() {
    command -v "$1" >/dev/null 2>&1
}

cleanup() {
    if [ -n "$workdir" ]; then
        rm -rf "$workdir"
    fi
}

parse_args() {
    while [ "$#" -gt 0 ]; do
        case "$1" in
            (--docker) mode=docker ;;
            (--cpu) variant=cpu ;;
            (--cuda) variant=cuda ;;
            (--version)
                [ "$#" -ge 2 ] || fail "--version needs a value"
                version=$2
                shift
                ;;
            (--version=*) version=${1#--version=} ;;
            (--extras)
                [ "$#" -ge 2 ] || fail "--extras needs a value, such as postgres,qlora"
                extras=$2
                extras_given=yes
                shift
                ;;
            (--extras=*)
                extras=${1#--extras=}
                extras_given=yes
                ;;
            (--no-install-uv) install_uv=no ;;
            (--no-modify-path) modify_path=no ;;
            (--start) start=yes ;;
            (--no-start) start=no ;;
            (-h | --help)
                usage
                exit 0
                ;;
            (*) fail "unknown option: $1 (see --help)" ;;
        esac
        shift
    done
    version=${version#v}
    check_version "$version"
    extras=$(printf '%s' "$extras" | tr -d ' ')
    check_extras "$extras"
}

check_extras() {
    case "$1" in
        (*[!0-9A-Za-z._,-]*) fail "not a list of extras: $1 (such as postgres,qlora)" ;;
    esac
}

installed_extras() {
    "$uv" tool list --show-extras </dev/null 2>/dev/null | awk '
        $1 == "minibrain" && match($0, /\[extras: [^]]*\]/) {
            found = substr($0, RSTART + 9, RLENGTH - 10)
            gsub(/ /, "", found)
            print found
            exit
        }'
}

install_spec() {
    if [ -n "$extras" ]; then
        printf 'minibrain[%s] @ file://%s' "$extras" "$workdir/$wheel"
    else
        printf '%s' "$workdir/$wheel"
    fi
}

check_version() {
    case "$1" in
        (*[!0-9A-Za-z._+]*) fail "not a version: $1" ;;
    esac
}

detect_platform() {
    case "$(uname -s)" in
        (Linux) os=linux ;;
        (Darwin) os=macos ;;
        (MINGW* | MSYS* | CYGWIN*) fail "on Windows, run this in WSL, use Docker Desktop, or pip (https://getminibrain.com/docs/install/python)" ;;
        (*) fail "unsupported operating system: $(uname -s)" ;;
    esac
    case "$(uname -m)" in
        (x86_64 | amd64) arch=x86_64 ;;
        (aarch64 | arm64) arch=arm64 ;;
        (*) fail "unsupported CPU: $(uname -m) (x86_64 and arm64 are supported)" ;;
    esac
}

check_native_platform() {
    if [ "$os" = macos ] && [ "$arch" = x86_64 ]; then
        fail "PyTorch has no builds for Intel Macs: use Docker instead (install.sh --docker)"
    fi
    if [ "$os" = linux ] && ls /lib/ld-musl-* >/dev/null 2>&1; then
        fail "PyTorch has no builds for musl (Alpine): use Docker or a glibc distribution"
    fi
}

fetch() {
    case "$1" in
        (https://*) curl --proto '=https' --proto-redir '=https' --tlsv1.2 -fsSL --retry 3 -o "$2" "$1" ;;
        (*) curl -fsSL -o "$2" "$1" ;;
    esac
}

release_base() {
    if [ -n "${MINIBRAIN_RELEASE_BASE:-}" ]; then
        printf '%s' "${MINIBRAIN_RELEASE_BASE%/}"
    elif [ -n "$version" ]; then
        printf 'https://github.com/%s/releases/download/v%s' "$repo" "$version"
    else
        printf 'https://github.com/%s/releases/latest/download' "$repo"
    fi
}

wheel_in() {
    awk '{ name = $2; sub(/^\*/, "", name) } name ~ /^minibrain-[^-]+-py3-none-any\.whl$/ { print name; exit }' "$1"
}

sha256_in() {
    awk -v file="$2" '{ name = $2; sub(/^\*/, "", name) } name == file { print $1; exit }' "$1"
}

sha256_of() {
    if has sha256sum; then
        sha256sum "$1" | awk '{ print $1 }'
    elif has shasum; then
        shasum -a 256 "$1" | awk '{ print $1 }'
    elif has openssl; then
        openssl dgst -sha256 -r "$1" | awk '{ print $1 }'
    else
        fail "needs sha256sum, shasum or openssl to check the download"
    fi
}

verify_checksums_signature() {
    if ! has cosign; then
        say "cosign is not installed, so only the SHA-256 is checked. With cosign, this also checks the signature."
        return 0
    fi
    fetch "$1/SHA256SUMS.sigstore.json" "$workdir/SHA256SUMS.sigstore.json" ||
        fail "the release has no SHA256SUMS.sigstore.json to check the signature with"
    if ! cosign verify-blob --bundle "$workdir/SHA256SUMS.sigstore.json" \
        --certificate-identity "${workflow}@refs/tags/v$2" --certificate-oidc-issuer "$issuer" \
        "$workdir/SHA256SUMS" >"$workdir/cosign.log" 2>&1; then
        cat "$workdir/cosign.log" >&2
        fail "SHA256SUMS does not carry a valid signature from ${workflow}@refs/tags/v$2"
    fi
    say "Signature checked: SHA256SUMS was signed by ${workflow}@refs/tags/v$2"
}

verify_wheel() {
    expected=$(sha256_in "$workdir/SHA256SUMS" "$1")
    actual=$(sha256_of "$workdir/$1")
    [ -n "$expected" ] || fail "SHA256SUMS does not list $1"
    [ "$expected" = "$actual" ] || fail "$1 does not match SHA256SUMS (expected $expected, got $actual)"
    say "SHA-256 checked: $1"
}

find_uv() {
    if has uv; then
        command -v uv
        return 0
    fi
    for candidate in "${XDG_BIN_HOME:-$HOME/.local/bin}/uv" "$HOME/.local/bin/uv" "${CARGO_HOME:-$HOME/.cargo}/bin/uv"; do
        if [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    return 1
}

install_uv_tool() {
    if [ "$install_uv" = no ]; then
        fail "uv is not installed. Install it (https://docs.astral.sh/uv/getting-started/installation/), for example with
  curl -LsSf ${uv_installer} | sh
then run this installer again."
    fi
    say "uv is not installed: installing it with its own installer (${uv_installer})" >&2
    fetch "$uv_installer" "$workdir/uv-install.sh"
    [ "$(sha256_of "$workdir/uv-install.sh")" = "$uv_installer_sha256" ] ||
        fail "the uv ${uv_version} installer from ${uv_installer} does not match its SHA-256; nothing was installed"
    sh "$workdir/uv-install.sh" </dev/null >&2
    find_uv || fail "uv was installed but cannot be found; open a new shell and run this installer again"
}

default_torch_backend() {
    if [ "$os" = linux ] && [ -z "${UV_TORCH_BACKEND:-}" ]; then
        UV_TORCH_BACKEND=auto
        export UV_TORCH_BACKEND
    fi
}

shown_path() {
    case "$1" in
        ("$HOME"/*) printf '%s/%s\n' "$home_mark" "${1#"$HOME"/}" ;;
        (*) printf '%s\n' "$1" ;;
    esac
}

on_path() {
    case ":$PATH:" in
        (*":$1:"*) return 0 ;;
        (*) return 1 ;;
    esac
}

add_to_path() {
    [ "$modify_path" = yes ] && "$uv" tool update-shell </dev/null >/dev/null 2>&1
}

print_native_next_steps() {
    say ""
    headline "minibrain $release installed in $(elapsed) · $(hardware)"
    say_usage_counts
    command="minibrain serve"
    later=""
    path_note=""
    if ! on_path "$bin_dir"; then
        command="$(shown_path "$bin_dir")/minibrain serve"
        if add_to_path; then
            later="(new terminals: minibrain serve)"
            path_note="minibrain is on PATH in new terminals. In this one, run first: export PATH=\"$bin_dir:\$PATH\""
        else
            later="(to run it as minibrain: $uv tool update-shell)"
        fi
    fi
    if wants_start; then
        say ""
        [ -n "$path_note" ] && say "$path_note"
        say "Starting minibrain. Its setup link opens in your browser; Ctrl-C stops it."
        say ""
        cleanup
        trap - EXIT
        cd "$HOME"
        exec "$bin_dir/minibrain" serve
    fi
    say ""
    say "  Start:    $command  $later"
    say "  Then:     open the setup link it prints, and add the demo model"
    say "  Guide:    $quickstart"
    say "  Upgrade:  minibrain upgrade"
    if [ -n "$path_note" ]; then
        say ""
        say "$path_note"
    fi
}

install_native() {
    check_native_platform
    has curl || fail "needs curl"
    uv=$(find_uv) || uv=$(install_uv_tool)
    if [ "$extras_given" = no ]; then
        extras=$(installed_extras)
        check_extras "$extras"
    fi
    base=$(release_base)
    say "Downloading minibrain${version:+ $version} from ${base}"
    fetch "$base/SHA256SUMS" "$workdir/SHA256SUMS" || fail "cannot download ${base}/SHA256SUMS"
    wheel=$(wheel_in "$workdir/SHA256SUMS")
    [ -n "$wheel" ] || fail "SHA256SUMS at ${base} lists no minibrain wheel"
    release=${wheel#minibrain-}
    release=${release%-py3-none-any.whl}
    check_version "$release"
    if [ -n "$version" ] && [ "$version" != "$release" ]; then
        fail "asked for $version, but ${base} holds $release"
    fi
    verify_checksums_signature "$base" "$release"
    fetch "$base/$wheel" "$workdir/$wheel" || fail "cannot download ${base}/${wheel}"
    verify_wheel "$wheel"
    default_torch_backend
    say "Installing minibrain $release with uv (Python ${python_version}${UV_TORCH_BACKEND:+, PyTorch backend $UV_TORCH_BACKEND}${extras:+, extras $extras})"
    bin_dir=$("$uv" tool dir --bin)
    PATH="$bin_dir:$PATH" "$uv" tool install --force --python "$python_version" "$(install_spec)" </dev/null
    print_native_next_steps
}

pick_variant() {
    if [ -n "$variant" ]; then
        return 0
    fi
    variant=cpu
    if [ "$os" = linux ] && has nvidia-smi && nvidia-smi -L >/dev/null 2>&1; then
        variant=cuda
    fi
}

image_tag() {
    if [ -n "$version" ] && [ "$variant" = cuda ]; then
        printf '%s-cuda' "$version"
    elif [ -n "$version" ]; then
        printf '%s' "$version"
    elif [ "$variant" = cuda ]; then
        printf 'cuda'
    else
        printf 'latest'
    fi
}

verify_image() {
    if ! has cosign; then
        say "cosign is not installed, so the image signature is not checked. With cosign, this checks it."
        return 0
    fi
    if [ -n "$version" ]; then
        set -- --certificate-identity "${workflow}@refs/tags/v${version}"
    else
        set -- --certificate-identity-regexp "$workflow_pattern"
    fi
    if ! cosign verify "$@" --certificate-oidc-issuer "$issuer" "$pinned" >"$workdir/cosign.log" 2>&1; then
        cat "$workdir/cosign.log" >&2
        docker rmi "${image}:${tag}" "$pinned" >/dev/null 2>&1 || true
        fail "$pinned does not carry a valid signature from ${workflow}; the image was removed"
    fi
    say "Signature checked: $pinned was signed by ${workflow}"
}

print_docker_next_steps() {
    gpu=""
    if [ "$variant" = cuda ]; then
        gpu=" --gpus all --shm-size 8g"
    fi
    say ""
    if [ "$variant" = cuda ]; then
        runs_on=$(hardware)
    else
        runs_on="the CPU image: runs on the CPU"
    fi
    headline "Pulled ${image}:${tag} in $(elapsed) · $runs_on"
    say_usage_counts
    say ""
    say "  Start:    docker run -d --name minibrain --restart unless-stopped --stop-timeout 30${gpu} \\"
    say "              -p 127.0.0.1:8000:8000 -v minibrain-data:/data ${pinned}"
    say "  Then:     docker logs minibrain | grep setup, open that link, and add the demo model"
    say "  Guide:    $quickstart"
    say "  Data:     the minibrain-data volume"
}

install_docker() {
    has docker || fail "needs Docker: https://docs.docker.com/get-started/get-docker/"
    docker info >/dev/null 2>&1 || fail "cannot reach the Docker daemon (is it running, and may this user use it?)"
    pick_variant
    if [ "$variant" = cuda ] && [ "$os" = macos ]; then
        fail "Docker on macOS has no GPU access: use --cpu"
    fi
    tag=$(image_tag)
    say "Pulling ${image}:${tag}"
    docker pull "${image}:${tag}" </dev/null
    pinned=$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "${image}:${tag}" | grep -F "${image}@" | head -n 1)
    [ -n "$pinned" ] || fail "cannot find the digest of ${image}:${tag}"
    verify_image
    print_docker_next_steps
}

main() {
    parse_args "$@"
    detect_platform
    workdir=$(mktemp -d)
    trap cleanup EXIT
    trap 'exit 1' INT TERM
    if [ "$mode" = docker ]; then
        install_docker
    else
        install_native
    fi
    say_thanks
}

main "$@"
