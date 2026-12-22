#!/bin/bash
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    echo "Create .venv and install requirements.txt first. See DEPLOYMENT.md."
    exit 1
fi
export SECUREFIX_ENV=local
exec .venv/bin/python -u -m scripts.github_demo --local --open
