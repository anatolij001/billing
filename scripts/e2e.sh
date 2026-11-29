#!/usr/bin/env bash
# E2E-проверки интерфейса: временная SQLite с вымышленными данными + системный Chromium.
set -euo pipefail
cd "$(dirname "$0")/.."
exec uv run --with playwright python tests_e2e/run_checks.py "$@"
