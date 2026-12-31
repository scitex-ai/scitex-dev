#!/usr/bin/env bash
set -euo pipefail

. /etc/os-release
case "${ID:-}:${VERSION_CODENAME:-}" in
  ubuntu:noble|ubuntu:resolute) ;;
  *)
    printf 'Unsupported OS for the Apptainer PPA: %s\n' "${PRETTY_NAME:-unknown}" >&2
    exit 1
    ;;
esac
version="1.6.1-1~$VERSION_CODENAME"

sudo apt-get -o Acquire::Retries=3 update
if ! command -v add-apt-repository >/dev/null; then
  sudo apt-get -o Acquire::Retries=3 install -y --no-install-recommends software-properties-common
fi
sudo add-apt-repository --yes --no-update ppa:apptainer/ppa
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
  "apptainer=$version" "apptainer-suid=$version"
apptainer version
