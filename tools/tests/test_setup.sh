#!/usr/bin/env bash
# Offline tests: no downloads, installation, Git config or shell profile edits.
set -e
source "$(dirname -- "${BASH_SOURCE[0]}")/../../setup.sh"

valid_flow_version '2.1.0 (git-flow-next)'
valid_flow_version '2.2.0 (git-flow-next)'
valid_flow_version '3.0.0 (git-flow-next)'
if valid_flow_version '2.0.0 (git-flow-next)' ||
   valid_flow_version '9.0.0 (AVH Edition)' ||
   valid_flow_version ''; then
    printf 'Incorrect version acceptance.\n' >&2
    exit 1
fi

assert_asset() {
    local asset platform digest
    asset=$(flow_asset "$1" "$2")
    read -r platform digest <<< "$asset"
    [[ "$platform" == "$3" && "$digest" =~ ^[0-9a-f]{64}$ ]]
}
assert_asset Linux x86_64 linux-amd64
assert_asset Linux aarch64 linux-arm64
assert_asset Linux i686 linux-386
assert_asset Darwin x86_64 darwin-amd64
assert_asset Darwin arm64 darwin-arm64
if flow_asset Darwin unsupported; then exit 1; fi
[[ "$(package_plan Linux Python)" == python3 ]]
[[ "$(package_plan Darwin Python)" == python ]]
[[ "$(package_plan Linux GitHub)" == gh ]]

# Force all probes to report missing tools: check mode must not install anything.
uname() { printf 'Linux\n'; }
find_python() { return 1; }
command() { return 1; }
install_package() { printf 'Unexpected package installation\n' >&2; exit 99; }
install_flow() { printf 'Unexpected download\n' >&2; exit 99; }
if main --check >/dev/null; then
    printf 'Expected nonzero when tools are missing.\n' >&2
    exit 1
else
    [[ $? -eq 1 ]]
fi
find_python() { printf 'python3\n'; }
usable_command() { [[ "$1" == git ]]; }
git() { [[ "$1" == --version ]] && printf 'git version offline\n'; }
main --check >/dev/null
if main --check --full >/dev/null; then exit 1; fi
printf '[OK] POSIX bootstrap tests passed.\n'
