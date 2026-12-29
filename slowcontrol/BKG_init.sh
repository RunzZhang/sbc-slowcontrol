#!/bin/bash
# Start the background program and restart it if it stops.
# Called by crontab after a reboot. The settings are read from ../.env

cd "$(dirname "$0")" || exit 1

set -a
source ../.env
set +a

while true; do
    python ./SBC_background.py
    sleep 2
done
