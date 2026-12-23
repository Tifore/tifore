#!/usr/bin/env bash
# Bootstrap the optional developer helper without requiring Python first.
set -o pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
FLOW_VERSION=2.1.0

confirm() {
    local answer
    printf '%s [y/N] ' "$1"
    read -r answer || return 1
    case "$answer" in y|Y|yes|YES|Yes) return 0 ;; *) return 1 ;; esac
}

# Apple command-line-tool stubs may open an installation dialog on first use.
# A diagnostic must not prompt to install Xcode or the command-line tools.
usable_command() {
    local executable
    executable=$(command -v "$1") || return 1
    if [[ "$(uname -s)" == Darwin && ( "$executable" == /usr/bin/git || "$executable" == /usr/bin/python3 ) ]]; then
        xcode-select -p >/dev/null 2>&1 || return 1
    fi
    printf '%s\n' "$executable"
}

find_python() {
    local name executable
    for name in python3 python3.15 python3.14 python3.13 python3.12 python3.11; do
        executable=$(usable_command "$name") || continue
        if "$executable" -B -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
            printf '%s\n' "$executable"
            return 0
        fi
    done
    return 1
}

valid_flow_version() {
    # Reject the legacy implementation even if it happens to have a high version number.
    [[ "$1" =~ ^([0-9]+)\.([0-9]+)\.([0-9]+)[[:space:]]+\(git-flow-next\)$ ]] || return 1
    local major=${BASH_REMATCH[1]} minor=${BASH_REMATCH[2]}
    (( 10#$major > 2 || (10#$major == 2 && 10#$minor >= 1) ))
}

package_plan() {
    local os=$1 tool=$2
    case "$os:$tool" in
        Darwin:Python) printf 'python' ;;
        Linux:Python) printf 'python3' ;;
        Darwin:Git|Linux:Git) printf 'git' ;;
        Darwin:GitHub|Linux:GitHub) printf 'gh' ;;
        *) return 1 ;;
    esac
}

install_package() {
    local os=$1 tool=$2 name
    name=$(package_plan "$os" "$tool") || return 1
    local -a command=()
    if [[ "$os" == Darwin ]] && command -v brew >/dev/null; then
        command=(brew install "$name")
    elif [[ "$os" == Linux ]]; then
        if command -v apt-get >/dev/null; then
            command=(apt-get install "$name")
        elif command -v dnf >/dev/null; then
            command=(dnf install "$name")
        fi
        if [[ ${#command[@]} -gt 0 && $(id -u) != 0 ]]; then
            if ! command -v sudo >/dev/null; then
                printf '[NOTE] No sudo. Install %s manually.\n' "$tool"
                return 1
            fi
            command=(sudo "${command[@]}")
        fi
    fi
    if [[ ${#command[@]} -eq 0 ]]; then
        printf '[NOTE] No supported package manager. Install %s manually and rerun setup.\n' "$tool"
        return 1
    fi
    printf 'Proposed:'; printf ' %q' "${command[@]}"; printf '\n'
    confirm "Install $tool with the package manager?" || return 1
    # No automatic yes flag; package managers may ask for their own confirmation.
    "${command[@]}"
}

flow_asset() {
    # Exact SHA-256 digests of the official v2.1.0 GitHub release assets.
    case "$1:$2" in
        Linux:x86_64) printf '%s %s\n' linux-amd64 e335b5818f2b2f820c17844c194030d0db78f3cdfa9bb999fcb9ce092ba9ecd2 ;;
        Linux:aarch64|Linux:arm64) printf '%s %s\n' linux-arm64 aea866eb7f9287aedf65795251ef3f556b4c7b677d3aa201f2089ec8ee4166eb ;;
        Linux:i386|Linux:i486|Linux:i586|Linux:i686) printf '%s %s\n' linux-386 78e0f62c6001e1c5847d11a81bf60fb2de56d9e6aa510358b1a38621f7b2ba4f ;;
        Darwin:x86_64) printf '%s %s\n' darwin-amd64 a7a47251c98cf723aa2a5206b654f1a358f0ab71b778c2ca05ad0e6540578d50 ;;
        Darwin:arm64) printf '%s %s\n' darwin-arm64 50267d0a64e9e86aef5e936fc39a84eb3e135f841b433d5e2aac713afad8b7f3 ;;
        *) return 1 ;;
    esac
}

verify_archive() {
    local file=$1 expected=$2 actual
    if command -v sha256sum >/dev/null; then
        actual=$(sha256sum "$file") || return 1
    elif command -v shasum >/dev/null; then
        actual=$(shasum -a 256 "$file") || return 1
    else
        printf 'No SHA-256 verification tool found.\n' >&2
        return 1
    fi
    [[ ${actual%% *} == "$expected" ]]
}

install_flow() (
    # A subshell keeps the cleanup trap local to this installation.
    local os=$1 platform digest asset filename url directory target tmp member listing entry count=0
    asset=$(flow_asset "$os" "$(uname -m)") || { printf 'Unsupported architecture; see https://git-flow.sh/docs/installation/\n'; return 1; }
    read -r platform digest <<< "$asset"
    filename="git-flow-next-v$FLOW_VERSION-$platform.tar.gz"
    url="https://github.com/gittower/git-flow-next/releases/download/v$FLOW_VERSION/$filename"
    directory="$HOME/.local/bin"
    target="$directory/git-flow"
    if [[ -e "$target" || -L "$target" ]]; then
        printf '[NOTE] %s already exists; it will not be overwritten. Resolve PATH or upgrade it manually.\n' "$target"
        return 1
    fi
    for entry in curl tar mktemp; do
        command -v "$entry" >/dev/null || { printf 'Missing %s; install it manually.\n' "$entry"; return 1; }
    done
    printf 'Proposed download: %s\nDestination: %s\n' "$url" "$target"
    confirm "Download and install Git Flow Next $FLOW_VERSION after SHA-256 validation?" || return 1
    tmp=$(mktemp -d) || return 1
    # Clean only the two exact temporary files created by this function.
    trap 'rm -f -- "$tmp/archive.tar.gz" "$tmp/git-flow"; rmdir -- "$tmp"' EXIT
    curl --fail --location --proto '=https' --tlsv1.2 --output "$tmp/archive.tar.gz" "$url" || return 1
    verify_archive "$tmp/archive.tar.gz" "$digest" || { printf 'Git Flow Next archive SHA-256 mismatch.\n' >&2; return 1; }
    listing=$(tar -tzf "$tmp/archive.tar.gz") || return 1
    while IFS= read -r entry; do
        if [[ ${entry##*/} == git-flow ]]; then member=$entry; count=$((count + 1)); fi
    done <<< "$listing"
    [[ $count -eq 1 ]] || { printf 'Expected exactly one git-flow binary.\n' >&2; return 1; }
    # Stream one known entry to a new file, rather than extracting archive paths.
    tar -xOzf "$tmp/archive.tar.gz" -- "$member" > "$tmp/git-flow" || return 1
    [[ -s "$tmp/git-flow" ]] || return 1
    mkdir -p -- "$directory" || return 1
    # noclobber prevents accidental replacement if a destination appeared meanwhile.
    (set -C; cat "$tmp/git-flow" > "$target") || return 1
    chmod 755 -- "$target" || return 1
    printf '[OK] Official archive verified and Git Flow Next installed at %s.\n' "$target"
)

main() {
    local check=0 full=0 os python flow='' flow_ok=0 item
    local -a missing=()
    for item in "$@"; do
        case "$item" in
            --check) check=1 ;;
            --full) full=1 ;;
            --help|-h) printf 'Usage: bash setup.sh [--check] [--full]\n--check: report only. --full: include GitHub CLI and Git Flow Next.\n'; return 0 ;;
            *) printf 'Unknown option: %s\n' "$item" >&2; return 2 ;;
        esac
    done
    os=$(uname -s) || return 1
    case "$os" in Linux|Darwin) ;; *) printf 'Use setup.ps1 on Windows.\n'; return 1 ;; esac
    [[ -f "$ROOT/tools/tifore.py" ]] || { printf 'Run this script from a trusted Tifore checkout.\n'; return 1; }
    if python=$(find_python); then printf '[OK] %s\n' "$("$python" --version)"; else printf '[MISSING] Python 3.11+\n'; missing+=(Python); fi
    if usable_command git >/dev/null; then
        printf '[OK] %s\n' "$(git --version)"
        if [[ $full -eq 1 ]] && flow=$(git flow version 2>/dev/null) && valid_flow_version "$flow"; then flow_ok=1; fi
    else printf '[MISSING] Git\n'; missing+=(Git); fi
    if [[ $full -eq 0 ]]; then flow_ok=1; fi
    if command -v gh >/dev/null; then printf '[OK] GitHub CLI\n'; elif [[ $full -eq 0 ]]; then printf '[NOTE] GitHub CLI is optional for local work.\n'; else printf '[MISSING] GitHub CLI\n'; missing+=(GitHub); fi
    if [[ $full -eq 1 ]]; then
        if [[ $flow_ok -eq 1 ]]; then printf '[OK] Git Flow Next %s\n' "$flow"; else printf '[MISSING/OLD] Git Flow Next 2.1.0+\n'; fi
    fi
    if [[ $check -eq 1 ]]; then [[ ${#missing[@]} -eq 0 && $flow_ok -eq 1 ]]; return $?; fi
    if [[ ${#missing[@]} -gt 0 ]]; then
        for item in "${missing[@]}"; do install_package "$os" "$item" || printf '[NOTE] %s was not installed.\n' "$item"; done
        printf 'Open a new terminal if required and rerun setup. No alias installed yet.\n'
        return 1
    fi
    if [[ $flow_ok -eq 0 ]]; then
        install_flow "$os" || return 1
        # Never modify shell startup files automatically. The child shell cannot update the caller's PATH.
        printf 'In your current terminal, run: export PATH="$HOME/.local/bin:$PATH"\nThen rerun bash setup.sh. Add this to your preferred shell configuration only if desired.\n'
        return 1
    fi
    "$python" -B "$ROOT/tools/tifore.py" setup || return 1
    if ! git -C "$ROOT" config --local --get alias.tifore >/dev/null; then
        printf '[NOTE] Local alias was not installed. Rerun setup when ready.\n'; return 1
    fi
    "$python" -B "$ROOT/tools/tifore.py" doctor
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then main "$@"; exit $?; fi
