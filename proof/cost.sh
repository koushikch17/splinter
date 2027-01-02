#!/bin/bash
# Builds virtax's own tests of its module, stops virtax, and measures memory faults on stock and on the attached module.
# Usage: proof/cost.sh FOLDER. It ends every machine: use a server you can spare.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
to=$(cd "$1" && pwd)
commit=$(cat "$here/../virtax/COMMIT")
mkdir -p "$to/tests/zig" "$to/tests/virtax"
cd "$to/tests/virtax"
git init -q
git fetch -q --depth 1 https://github.com/boxd-sh/virtax.git "$commit"
git checkout -q "$commit"
python3 -m pip download -q --no-deps -d "$to/tests/zig" ziglang==0.17.1
python3 -m zipfile -e "$to"/tests/zig/ziglang-*.whl "$to/tests/zig"
chmod +x "$to/tests/zig/ziglang/zig"
[ ! -f ~/.cargo/env ] || . ~/.cargo/env
PATH=$to/tests/zig/ziglang:$PATH cargo test -q --locked --package virtax-host-module --test memory --no-run --message-format=json >"$to/tests/built"
test=$(sed -n 's/.*"executable":"\([^"]*\/memory-[^"]*\)".*/\1/p' "$to/tests/built")
sudo systemctl stop virtax-worker virtax-storage virtax-ingress virtax-console virtax-control
sudo pkill -x virtax-vmm || true
sleep 2
# The tests make a mapping of the module's memory executable, which Ubuntu forbids for everything in /dev.
sudo mount -o remount,exec /dev
sudo env PYTHONUNBUFFERED=1 python3 "$here/cost.py" "$to" "$test"
