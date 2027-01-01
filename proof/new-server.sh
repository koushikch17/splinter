#!/bin/bash
# Installs virtax with our programs on a new server, such as a GitHub runner. Usage: proof/new-server.sh PROGRAMS.tgz
set -euo pipefail
mkdir -p ~/virtax/target/release
tar xzf "$1" -C ~/virtax/target/release
echo "kernel $(uname -r), $(nproc) processors, $(free -g | awk '/Mem/{print $2}') GB of memory, $(df -h --output=avail / | tail -1) of disk free"
"$(dirname "$0")/../setup/install.sh"
