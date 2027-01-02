#!/usr/bin/env bash
set -euo pipefail

MAESTRO_VERSION="cli-2.14.0"
MAESTRO_URL="https://github.com/mobile-dev-inc/Maestro/releases/download/${MAESTRO_VERSION}/maestro.zip"
MAESTRO_SHA256="8ec4d45b57d8fe1cabac5063fba93fe8badd1b0768a01918be2c192b28b96500"
INSTALL_DIR="${HOME}/.maestro"

if [ -x "${INSTALL_DIR}/bin/maestro" ] || command -v maestro >/dev/null 2>&1; then
  exit 0
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT
ZIP_PATH="${TMP_DIR}/maestro.zip"

curl --proto '=https' --tlsv1.2 -fsSL "${MAESTRO_URL}" -o "${ZIP_PATH}"

if command -v sha256sum >/dev/null 2>&1; then
  printf '%s  %s\n' "${MAESTRO_SHA256}" "${ZIP_PATH}" | sha256sum -c -
else
  printf '%s  %s\n' "${MAESTRO_SHA256}" "${ZIP_PATH}" | shasum -a 256 -c -
fi

unzip -q "${ZIP_PATH}" -d "${TMP_DIR}"
rm -rf "${INSTALL_DIR}"
mv "${TMP_DIR}/maestro" "${INSTALL_DIR}"
chmod +x "${INSTALL_DIR}/bin/maestro"
