#!/bin/bash
# The edges of setup/try.sh and of attach --watch, on a new server that is thrown away. Usage: sudo edges.sh REPOSITORY
# It needs nothing installed: setup/try.sh brings virtax as it is released. About 13 minutes. edges.py lies beside it.
# Each line begins with "ok", "BROKEN" or "note". It ends with 1 when a line says BROKEN, and with 2 when it could not go on.
set -uo pipefail
repo=$(cd "$1" && pwd)
mine=$(cd "$(dirname "$0")" && pwd)
kept=/var/lib/splinter-try
out=$(mktemp -d /root/edges.XXXX)
broken=0
ok() { printf 'ok      %s\n' "$*"; }
bad() { printf 'BROKEN  %s\n' "$*"; broken=$((broken + 1)); }
note() { printf 'note    %s\n' "$*"; }
step() { printf '\n== %s (after %s s)\n' "$*" "$SECONDS"; }
with_vx() {      # one part of edges.py, with what it needs to reach virtax, as setup/try.sh runs the demo
    install -m 644 "$mine/edges.py" "$kept/splinter/proof/edges.py"
    (cd "$kept" && sudo -u splinter-try -H -- "$kept/splinter/proof/run.sh" proof/edges.py "$@")
}
[ "$(id -u)" = 0 ] || { echo "this needs root"; exit 2; }

step "1. setup/try.sh is killed before it has noted what was here"
setsid "$repo/setup/try.sh" >"$out/killed" 2>&1 </dev/null &
pid=$!
until [ -d "$kept" ] || ! kill -0 "$pid" 2>/dev/null; do :; done
kill -9 -- "-$pid"
wait "$pid" 2>/dev/null
if [ -d "$kept" ] && [ ! -e "$kept/before" ]; then
    ls -la "$kept"
    "$repo/setup/try.sh" --remove >"$out/remove" 2>&1
    code=$?
    sed 's/^/        | /' "$out/remove"
    if [ -d "$kept" ] && grep -q 'nothing of setup/try.sh is on this server' "$out/remove"; then
        bad "--remove (ended with $code) says that nothing of it is here, and $kept is"
    else
        ok "--remove (ended with $code) says how it is, or took it out"
    fi
else
    note "the kill came too early or too late: this edge was not reached"
    sed 's/^/        | /' "$out/killed"
fi

step "2. setup/try.sh after that"
"$repo/setup/try.sh" 2>&1 | tee "$out/first" | tail -25
if grep -q 'All as expected' "$out/first"; then ok "it goes on and shows both harms"; else bad "it does not go on after the kill"; exit 2; fi

step "3. The server is used: a machine of one's own, and splinter attach. Then setup/try.sh once more, which refuses"
with_vx make || exit 2
"$repo/splinter" attach || exit 2
"$repo/splinter" status
before=$(cat /sys/module/virtax_attach/parameters/{brain,arm} | tr '\n' ' ')
"$repo/setup/try.sh" >"$out/third" 2>&1
code=$?
tail -6 "$out/third" | sed 's/^/        | /'
after=$(cat /sys/module/virtax_attach/parameters/{brain,arm} 2>/dev/null | tr '\n' ' ')
[ "$code" = 3 ] && ok "it refuses with 3" || note "it ended with $code"
if [ "$before" = "$after" ]; then
    ok "the refusal changed nothing: $after"
else
    bad "REFUSED WITH 3 AND CHANGED: attached was '$before', now it is '${after:-not attached}'. The machine lost its protection"
fi
[ ! -e /sys/module/virtax_attach ] || "$repo/splinter" detach
"$repo/setup/try.sh" --remove >"$out/taken" 2>&1
code=$?
tail -3 "$out/taken" | sed 's/^/        | /'
if [ "$code" = 3 ] && [ -d "$kept" ] && [ -e /sys/module/virtax_host ] && with_vx there; then
    ok "--remove refuses with 3 while a machine of one's own is there, and the machine is still there"
else
    bad "--remove ended with $code, and a machine of one's own was there"
fi
with_vx away || exit 2

step "4. attach --watch"
with_vx watch 2>&1 | tee "$out/watch"
grep -q '^edges: came to its end' "$out/watch" || { bad "the part with the watch did not come to its end"; }
broken=$((broken + $(grep -c '^BROKEN' "$out/watch")))

step "5. --remove after all that"
"$repo/setup/try.sh" --remove | tail -5
if "$repo/.github/nothing-left.sh"; then ok "nothing is left"; else bad "--remove left something"; fi
rm -rf "$out"
printf '\nedges: %s BROKEN, after %s s\n' "$broken" "$SECONDS"
[ "$broken" = 0 ]
