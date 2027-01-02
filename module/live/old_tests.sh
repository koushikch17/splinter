#!/bin/bash
# Runs the tests of module/live and module/repair on the module that is used in place of virtax's own, with both parts in it.
# Usage: module/live/old_tests.sh FOLDER TEST OPTIONS [+ TEST OPTIONS]...     on a new server with virtax and our programs
# TEST is a file's name in module/live or module/repair. Each begins with the module loaded anew, and one that fails does not stop
# the next. FOLDER is where join.yml has the other module: this one is built beside it.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
to=$1-normal
shift
export SOURCE=$(ls -d /usr/src/virtax-host-* | sort -V | tail -1)
"$here/build.sh" "$to"
. ~/splinter.env
says=/sys/module/virtax_host/parameters
bad=()
hangs=0

run() {
    local file=$here/$1
    [ -e "$file" ] || file=$here/../repair/$1
    shift
    "$here/load.sh" "$to" || return 1
    echo "== $(basename "$file") $*"
    case "$file" in
        *.sh) "$file" "$to" "$@" ;;
        */repair/*) sudo env PATH="$PATH" VIRTAX_API="$VIRTAX_API" VIRTAX_API_KEY="$VIRTAX_API_KEY" PYTHONUNBUFFERED=1 python3 "$file" "$@" ;;
        *) sudo env PATH="$PATH" VIRTAX_API="$VIRTAX_API" VIRTAX_API_KEY="$VIRTAX_API_KEY" SOURCE="$SOURCE" PYTHONUNBUFFERED=1 python3 "$file" "$to" "$@" ;;
    esac
}

words=()
for word in "$@" +; do
    if [ "$word" != + ]; then words+=("$word"); continue; fi
    began=$SECONDS
    case "${words[*]} " in "test_hard.py hang "*|"test_hard.py hang1 "*|"test_hard.py late "*) hangs=1 ;; esac
    if (run "${words[@]}"); then how=passed; else how=FAILED; bad+=("${words[*]}"); fi
    echo "== $how after $((SECONDS - began)) s: ${words[*]}"
    sudo grep -s . $says/{state,last,wrong,swaps,undos,refused,pages_checked,pages_unsure,pages_wrong,account,layers,alive} | sed 's/.*parameters.//' || true
    words=()
done
# It can be taken out after all that, and loaded again. Not after a crash or a hang that a test asked for: what crashed, or never comes
# back, holds it for ever. In every other test a swap that does not end is a fault, and then loading it again fails.
if [ $(($(cat /proc/sys/kernel/tainted) >> 7 & 1)) = 1 ]; then
    echo "== Linux has crashed in a test: the module is not loaded again"
elif [ $hangs = 1 ] && [ "$(cat $says/state)" = undoing ]; then
    echo "== new code hangs, as the test asked for: the module is not loaded again"
else
    "$here/load.sh" "$to"
fi
[ ${#bad[@]} = 0 ] && echo "old tests: all right" || { printf 'old tests: FAILED %s\n' "${bad[@]}"; exit 1; }
