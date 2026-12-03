#!/usr/bin/env bash
# Rebuild the FinSight environment, data and model on a new machine (SE-3).
#
#   conda create -n finguard python=3.11 -y && conda activate finguard   # any Python 3.11 env
#   AI1_RAW_DIR=/path/to/received/raw scripts/setup_pipeline.sh [--with-api] [--skip-install]
#                                                               [--skip-tests]
#
# 1. Checks Python 3.11.  2. Installs the locked dependencies (--with-api adds the API).
# 3. Copies raw files missing from data/raw/ out of AI1_RAW_DIR; existing files are never
#    overwritten.  4. Verifies docs/ai1-raw.sha256.  5. Runs scripts/build_features.py and
#    scripts/train_cashflow_model.py.  6. Runs the tests.
set -euo pipefail

usage() { sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; }

with_api=0
install=1
tests=1
for arg in "$@"; do
  case "$arg" in
    --with-api) with_api=1 ;;
    --skip-install) install=0 ;;
    --skip-tests) tests=0 ;;
    -h | --help) usage; exit 0 ;;
    *) echo "unknown option: $arg" >&2; usage >&2; exit 2 ;;
  esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PYTHON="${PYTHON:-python}"
step() { printf '\n==> %s\n' "$*"; }

step "Python 3.11"
"$PYTHON" -c 'import sys
if sys.version_info[:2] != (3, 11):
    sys.exit(f"Python 3.11 is required, found {sys.version.split()[0]} ({sys.executable})")
print(sys.executable, sys.version.split()[0])'

if [ "$install" = 1 ]; then
  step "Locked dependencies"
  reqs=(-r requirements.txt -c requirements-lock.txt)
  if [ "$with_api" = 1 ]; then
    reqs+=(-r services/api/requirements-dev.txt -c services/api/requirements-lock.txt)
  fi
  "$PYTHON" -m pip install "${reqs[@]}"
  "$PYTHON" -m pip check
fi

step "Raw data in data/raw/ (never modified)"
mkdir -p data/raw
missing=()
while read -r _ path; do
  [ -f "$path" ] || missing+=("$path")
done < docs/ai1-raw.sha256
if [ "${#missing[@]}" -gt 0 ]; then
  if [ -z "${AI1_RAW_DIR:-}" ]; then
    echo "missing: ${missing[*]}" >&2
    echo "set AI1_RAW_DIR to the folder received from AI 1 (it holds transactions.parquet)" >&2
    exit 1
  fi
  for path in "${missing[@]}"; do
    source_file="$AI1_RAW_DIR/$(basename "$path")"
    if [ ! -f "$source_file" ]; then
      echo "not found: $source_file" >&2
      exit 1
    fi
    cp "$source_file" "$path"
    echo "copied $(basename "$path")"
  done
fi
if command -v sha256sum > /dev/null; then
  sha256sum --check docs/ai1-raw.sha256
else
  shasum -a 256 --check docs/ai1-raw.sha256
fi

step "Daily panel, balances and features"
"$PYTHON" scripts/build_features.py
step "XGBoost model and residual pool (GPU if available, else CPU)"
"$PYTHON" scripts/train_cashflow_model.py

if [ "$tests" = 1 ]; then
  step "Tests"
  "$PYTHON" -m pytest -q -ra
  if [ "$with_api" = 1 ]; then
    "$PYTHON" -m pytest -q -ra services/api/tests
  fi
fi

step "Done"
if [ "$with_api" = 1 ]; then
  echo "Start the API with: services/api/start.sh"
fi
