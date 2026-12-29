#!/bin/bash
# Run the slow control daemon and restart it if it exits.
# Expects a virtual environment in .venv and the settings in .env.

cd "$(dirname "$0")/.." || exit 1

set -a
source .env
set +a

while true; do
    .venv/bin/python -m slowcontrol.daemon >> daemon.log 2>&1
    echo "$(date) Daemon exited, restarting in 5 s" >> daemon.log
    sleep 5
done
