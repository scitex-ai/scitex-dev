#!/usr/bin/env bash
set -euo pipefail

. /etc/os-release
if [[ "${ID:-}:${VERSION_ID:-}:$(dpkg --print-architecture)" != ubuntu:24.04:amd64 ]]; then
  printf 'Apptainer installation requires Ubuntu 24.04 amd64\n' >&2
  exit 1
fi

manifest=$(realpath "$(dirname "${BASH_SOURCE[0]}")/apptainer-1.6.1.sha256")
release=https://github.com/apptainer/apptainer/releases/download/v1.6.1
packages=(apptainer_1.6.1_amd64.deb apptainer-suid_1.6.1_amd64.deb)
downloads=$(mktemp -d "$RUNNER_TEMP/scitex-dev-apptainer.XXXXXXXX")
trap 'rm -rf -- "$downloads"' EXIT
chmod 0755 "$downloads"
cd "$downloads"

for package in "${packages[@]}"; do
  curl --fail --silent --show-error --location --retry 3 \
    --output "$package" "$release/$package"
done
sha256sum --check --strict "$manifest"

sudo apt-get -o Acquire::Retries=3 update
sudo apt-get -o Acquire::Retries=3 install -y \
  "./${packages[0]}" "./${packages[1]}"
apptainer version
