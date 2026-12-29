#!/usr/bin/env bash
# Reproducible Sightline polyglot benchmark suite entrypoint.
# Delegates measurement, differing-snapshot contract checks, and live Telltale
# UDS metric capture to benchmarks/bench_sightline.py.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

BIN_PATH=""
JSON_OUT=""
COLD_RUNS="${COLD_RUNS:-3}"
WARM_RUNS="${WARM_RUNS:-5}"
EXTRA_ARGS=()

usage() {
  cat <<'EOF'
Usage: benchmarks/bench_sightline.sh [options]

Options:
  --bin <path>        Use an existing sightline binary (default: build optimised binary)
  --blood-repo <dir>  Override Blood repository path (default: Sightline repo root)
  --go-repo <dir>     Override Go repository path (default: Go stdlib net/http)
  --ts-repo <dir>     Override TS/JS repository path (default: global npm/lib)
  --py-repo <dir>     Override Python repository path (default: Python stdlib asyncio)
  --cold-runs <n>     Number of cold-index runs per repo (default: 3)
  --warm-runs <n>     Number of warm-index runs per repo (default: 5)
  --json-out <path>   Write JSON benchmark output to path
  -h, --help          Show this help text
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bin) BIN_PATH="$2"; shift 2 ;;
    --blood-repo|--go-repo|--ts-repo|--py-repo) EXTRA_ARGS+=("$1" "$2"); shift 2 ;;
    --cold-runs) COLD_RUNS="$2"; shift 2 ;;
    --warm-runs) WARM_RUNS="$2"; shift 2 ;;
    --json-out) JSON_OUT="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "bench_sightline.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

TMP_BUILD_DIR=""
cleanup() {
  if [[ -n "${TMP_BUILD_DIR}" && -d "${TMP_BUILD_DIR}" ]]; then
    rm -rf "${TMP_BUILD_DIR}"
  fi
}
trap cleanup EXIT

if [[ -z "${BIN_PATH}" ]]; then
  TMP_BUILD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/sightline-bench-bin.XXXXXX")"
  BIN_PATH="${TMP_BUILD_DIR}/sightline"
  echo "Building Sightline (--opt z --lto full)..." >&2
  (cd "${REPO_ROOT}" && blood build --opt z --lto full -o "${BIN_PATH}" >&2)
  # Only strip on non-Darwin platforms; macOS arm64 ad-hoc re-signing after strip
  # adds ~9 bytes to an already symbol-light --opt z --lto full Mach-O binary.
  if [[ "$(uname -s)" != "Darwin" ]] && command -v strip >/dev/null 2>&1; then
    strip "${BIN_PATH}"
  fi
fi

CMD=(
  python3 "${SCRIPT_DIR}/bench_sightline.py"
  --bin "${BIN_PATH}"
  --repo-root "${REPO_ROOT}"
  --cold-runs "${COLD_RUNS}"
  --warm-runs "${WARM_RUNS}"
)
if [[ -n "${JSON_OUT}" ]]; then
  CMD+=(--json-out "${JSON_OUT}")
fi
if [[ ${#EXTRA_ARGS[@]} -gt 0 ]]; then
  CMD+=("${EXTRA_ARGS[@]}")
fi

exec "${CMD[@]}"
