#!/bin/sh
set -eu
cd "$(dirname "$0")"
python -m venv .venv
.venv/bin/python -m pip install --no-index --find-links vendor/wheels -r requirements.lock autotest-apiscout==1.0.0
echo 'Run . .venv/bin/activate and export PLAYWRIGHT_BROWSERS_PATH="$PWD/vendor/browsers"'
