#!/usr/bin/env bash
#
# Build the flattened textbook static site atomically via a staging directory.

set -Eeuo pipefail
shopt -s inherit_errexit
IFS=$'\n\t'

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
readonly SCRIPT_DIR
readonly PUBLIC_DIR="${SCRIPT_DIR}/public"
readonly STYLE_FILE="${SCRIPT_DIR}/public.css"
readonly TEMPLATE_FILE="${SCRIPT_DIR}/templates/index.html.j2"
readonly BUILD_SCRIPT="${SCRIPT_DIR}/scripts/build_site.py"

STAGE_DIR=""

# Print an error message to stderr and exit non-zero.
fail() {
  local -r message="$1"
  printf 'Error: %s\n' "${message}" >&2
  exit 1
}

# Remove any temporary staging directory on script exit or interruption.
cleanup() {
  if [[ -n "${STAGE_DIR}" && -d "${STAGE_DIR}" ]]; then
    rm -rf -- "${STAGE_DIR}"
  fi
}

# Verify required external CLI dependencies exist on PATH.
check_dependencies() {
  command -v uv >/dev/null 2>&1 \
    || fail "uv is required to run the Python site builder"
}

# Verify required build inputs exist before creating staging artefacts.
validate_inputs() {
  local -r required_files=(
    "${STYLE_FILE}"
    "${TEMPLATE_FILE}"
    "${BUILD_SCRIPT}"
  )
  local file_path=""
  for file_path in "${required_files[@]}"; do
    [[ -f "${file_path}" ]] || fail "missing required file: ${file_path}"
  done
}

# Build into an isolated staging directory before replacing public/.
stage_and_publish() {
  STAGE_DIR="$(mktemp -d "${SCRIPT_DIR}/.public-stage.XXXXXX")"
  local -r staged_public="${STAGE_DIR}/public"

  uv run --frozen python "${BUILD_SCRIPT}" \
    --root-dir "${SCRIPT_DIR}" \
    --output-dir "${staged_public}" \
    --template "${TEMPLATE_FILE}" \
    --style "${STYLE_FILE}" \
    "$@"

  rm -rf -- "${PUBLIC_DIR}"
  mv -- "${staged_public}" "${PUBLIC_DIR}"
}

# Entrypoint: validate environment and inputs, then publish static output.
main() {
  trap 'cleanup' EXIT INT TERM
  check_dependencies
  validate_inputs
  stage_and_publish "$@"
}

main "$@"
