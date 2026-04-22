#!/bin/bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v python3 >/dev/null 2>&1; then
    PYTHON_EXE="python3"
elif command -v python >/dev/null 2>&1; then
    PYTHON_EXE="python"
else
    echo "Python was not found in PATH."
    exit 1
fi

echo "Running preflight checks for Inventory Control 3..."
echo
echo "[1/2] Compile check"
"$PYTHON_EXE" -m py_compile "$SCRIPT_DIR/app.py" "$SCRIPT_DIR/test_app.py"

echo
echo "[2/2] Workflow smoke test"
"$PYTHON_EXE" "$SCRIPT_DIR/test_app.py"

echo
echo "Preflight passed."