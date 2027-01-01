#!/bin/bash
# Runs one of our tests as root, with what it needs to reach virtax. Usage: proof/run.sh TEST.py [OPTIONS]
set -euo pipefail
cd "$(dirname "$0")/.."
. ~/splinter.env
sudo env PATH="$PATH" VIRTAX_API="$VIRTAX_API" VIRTAX_API_KEY="$VIRTAX_API_KEY" PYTHONUNBUFFERED=1 python3 "$@"
