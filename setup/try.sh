#!/bin/bash
# Shows on a new server what bad kernel code and a failed page do to five running machines, without Splinter and with it.
# Usage: sudo setup/try.sh              looks (setup/check.sh), installs virtax as it is released, runs demo/attach.py
#        sudo setup/try.sh --remove     takes out again what it put in. ENDS every machine on this server
# For a server you can throw away: our code runs in its kernel. It may be started again at any time and goes on from there.
# It ends with 0: done. 3: refused, and nothing is changed. Anything else: it failed, and --remove takes out what is there.
#
# All that it does not do as root it does as a user of its own, splinter-try, who may use sudo without a password and whose
# key opens this server only to itself. virtax's installer comes in over SSH, and so it needs no key and no password of yours.
set -Eeuo pipefail     # E: the trap below also hears of what fails inside a function
here=$(cd "$(dirname "$0")/.." && pwd)
user=splinter-try
kept=/var/lib/$user
rights=/etc/sudoers.d/$user
log=/var/log/$user.log
units="virtax-console virtax-control virtax-ingress virtax-worker virtax-storage virtax-unanswered virtax-single-node"

step="the start"
say() { step=$*; printf '\n== %s\n' "$*"; }
stop() { trap - ERR; echo "try: $1" >&2; exit "${2:-1}"; }
# No step ends without a word: whatever fails and is not dealt with where it stands is named here.
failed() { stop "failed in \"$step\", line $2, with $1: $3
try: start the same again, or take out what is there: sudo setup/try.sh --remove" "$1"; }
trap 'failed $? $LINENO "$BASH_COMMAND"' ERR
trap 'stop "stopped in \"$step\". Start the same again, or take out what is there: sudo setup/try.sh --remove" 130' INT TERM HUP
as_user() { (cd "$kept" && sudo -u "$user" -H -- "$@"); }
# One of our programs or vx, as root and with what it needs to reach virtax.
with_virtax() { as_user bash -c '. ~/splinter.env && sudo env PATH="$PATH" VIRTAX_API="$VIRTAX_API" VIRTAX_API_KEY="$VIRTAX_API_KEY" "$@"' - "$@"; }

prepare() {
    if [ ! -e "$kept/before" ]; then
        mkdir -p "$kept"
        {
            echo "ssh=$(systemctl is-active --quiet ssh.service || systemctl is-active --quiet ssh.socket && echo active || echo off)"
            echo "forward=$(cat /proc/sys/net/ipv4/ip_forward)"
        } >"$kept/before.new"
        dpkg-query -W -f '${Package}\n' | sort -u >"$kept/packages"
        mv "$kept/before.new" "$kept/before"      # last: with it the rest is there
    fi
    id "$user" >/dev/null 2>&1 || useradd --system --home-dir "$kept" --no-create-home --shell /bin/bash --password '*' "$user"
    echo "$user ALL=(ALL) NOPASSWD:ALL" >"$rights.new"
    chmod 440 "$rights.new"
    mv "$rights.new" "$rights"
    # The user cannot look into the home of another one, so it gets a copy of the repository.
    rm -rf "$kept/splinter"
    mkdir "$kept/splinter"
    tar -C "$here" --exclude=./.git -cf - . | tar -C "$kept/splinter" -xf -
    chown -R "$user:" "$kept"
    chmod 755 "$kept"
}

install_virtax() {
    # A new cloud server often installs its updates in its first minutes.
    for _ in $(seq 60); do
        pgrep -x 'apt|apt-get|dpkg|apt\.systemd\.dai' >/dev/null || break
        sleep 5
    done
    # From a run that was stopped. virtax's installer keeps its state in virtax-one/.virtax-state and goes on from it.
    rm -f "$kept/.ssh/id_ed25519" "$kept/.ssh/id_ed25519.pub" "$kept/.ssh/authorized_keys" "$kept/virtax-one/cluster.toml"
    if ! as_user "$kept/splinter/module/attach/stock.sh" >"$log" 2>&1 </dev/null; then
        tail -30 "$log" >&2
        stop "virtax could not be installed. All of it is in $log. Start this again, or take it out: sudo setup/try.sh --remove"
    fi
    touch "$kept/installed"
}

# What a demo that was killed has left. Machines of somebody else are not touched, and then there is no demo.
clear_up() {
    local machines id name
    if [ -e /sys/module/virtax_attach ]; then
        python3 "$kept/splinter/module/attach/attach.py" off --lost
    fi
    machines=$(with_virtax vx --json machine list | jq -r '.machines[] | "\(.id) \(.name)"')
    while read -r id name; do
        case "$name" in
            "") ;;
            demo-code* | demo-page*) ;;
            *) stop "there is a machine of yours here ($name), and the demo may harm it. Remove it first. Nothing was done to it" 3 ;;
        esac
    done <<<"$machines"
    while read -r id name; do
        [ -n "$id" ] || continue
        with_virtax vx machine stop "$id" --force --wait >/dev/null </dev/null || true
        with_virtax vx machine remove "$id" --disks all >/dev/null </dev/null
    done <<<"$machines"
    for id in $(with_virtax vx --json point list | jq -r '.points[] | select((.name // "") | startswith("demo-")) | .id'); do
        with_virtax vx point remove "$id" >/dev/null
    done
}

remove() {
    local unit ssh forward new dumps
    [ -e "$kept/before" ] || stop "nothing of setup/try.sh is on this server. Nothing was changed" 3
    ssh=$(sed -n 's/^ssh=//p' "$kept/before")
    forward=$(sed -n 's/^forward=//p' "$kept/before")
    if [ -e /sys/module/virtax_attach ]; then
        say "Giving the module back to virtax's own code"
        python3 "$kept/splinter/module/attach/attach.py" off --lost
    fi
    say "Taking virtax out"
    # From here on virtax is not whole: without these two, the next start puts a new one here.
    rm -rf "$kept/installed" "$kept/virtax-one"
    # virtax has no command for this. It is what its installer says to take off a host, and what else it puts there.
    for unit in $units; do
        [ ! -e "/etc/systemd/system/$unit.service" ] || systemctl disable --now "$unit.service" 2>/dev/null || echo "$unit did not stop well"
    done
    pkill -x virtax-vmm || true
    for _ in $(seq 50); do pgrep -x virtax-vmm >/dev/null || break; sleep 0.2; done
    pkill -9 -x virtax-vmm && sleep 1
    if [ -e /sys/module/virtax_host ] && ! rmmod virtax_host; then
        stop "virtax_host is still in use and stays loaded. Restart this server, then: sudo setup/try.sh --remove"
    fi
    if dpkg-query -W virtax-host-dkms >/dev/null 2>&1; then
        DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 purge -yqq virtax-host-dkms >/dev/null
    fi
    rm -rf /etc/systemd/system/virtax-*.service /etc/systemd/system/virtax-*.service.d
    systemctl daemon-reload
    systemctl reset-failed "virtax-*" 2>/dev/null || true
    rm -f /usr/local/bin/virtax-{control,console,worker,vmm,ingress} /etc/modules-load.d/virtax.conf /etc/sysctl.d/60-virtax-forward.conf \
        /etc/modprobe.d/99-virtax-kvm-{amd,intel}.conf
    if command -v nft >/dev/null; then
        nft list tables | awk '$3 ~ /^virtax/ {print $2, $3}' | while read -r family table; do nft delete table "$family" "$table"; done
    fi
    ip -o link | awk -F': ' '$2 ~ /^virtax/ {sub(/@.*/, "", $2); print $2}' | while read -r link; do ip link delete "$link" 2>/dev/null || true; done
    # awk, as grep ends with 1 when there is no such place, and that is the usual case.
    findmnt -rno TARGET | awk '/^\/(var\/lib|run)\/virtax/' | sort -r | while read -r place; do umount "$place"; done
    rm -rf --one-file-system /etc/virtax /var/lib/virtax /usr/share/virtax /run/virtax /var/lib/virtax-attach /run/virtax_attach.lock \
        /sys/fs/bpf/virtax-*      # what its network programs keep in Linux
    [ "$forward" != 0 ] || echo 0 >/proc/sys/net/ipv4/ip_forward
    # Only when nobody can have come in through it: then it was started for virtax's installer.
    [ "$ssh" = active ] || systemctl stop ssh.socket ssh.service 2>/dev/null || true
    say "Taking out the demo and the user $user"
    new=$(dpkg-query -W -f '${Package}\n' | sort -u | comm -13 "$kept/packages" - | tr '\n' ' ')
    rm -rf /var/tmp/splinter-demo /var/tmp/splinter-demo.log "$log" "$rights"
    pkill -u "$user" || true
    for _ in $(seq 50); do pgrep -u "$user" >/dev/null || break; sleep 0.2; done
    # What virtax's installer leaves in /tmp when it is killed.
    find /tmp /var/tmp -maxdepth 1 -user "$user" -exec rm -rf {} +
    # The demo ends machines on purpose, and Linux keeps a dump of each, with the machine's memory in it. Only those since we came here.
    for dumps in /var/lib/systemd/coredump /var/lib/apport/coredump /var/crash; do
        [ ! -d "$dumps" ] || find "$dumps" -maxdepth 1 -type f -name '*virtax-vmm.*' -newer "$kept/before" -delete
    done
    userdel "$user"
    rm -rf --one-file-system "$kept"      # last: as long as it is there, --remove can be asked again
    echo "All of it is out."
    [ -z "$new" ] || printf 'Packages of Ubuntu that came with it and stay, as others may use them by now:\n  %s\n' "$new"
}

case "${1:-}" in
    "" | --remove) ;;
    *) sed -n '2,6p' "$0" | sed 's/^# //'; exit 2 ;;
esac
if [ "$(id -u)" != 0 ]; then stop "this needs root: sudo setup/try.sh ${1:-}" 3; fi
exec 9>/run/$user.lock
flock -n 9 || stop "another one is at work" 3

if [ "${1:-}" = --remove ]; then
    remove
    rm -f /run/$user.lock
    exit 0
fi

say "1 of 3. Can this server do it?"
"$here/setup/check.sh" || { rm -f /run/$user.lock; exit 3; }

say "2 of 3. virtax 0.1.30 as it is released, and nothing of ours in it"
if [ -e "$kept/installed" ]; then
    echo "it is here already"
    clear_up
    prepare
else
    echo "about 2 minutes. What the installer says goes to $log"
    prepare
    install_virtax
fi

say "3 of 3. The same bad code and the same failed page, with Splinter and without it"
status=0
as_user "$kept/splinter/proof/run.sh" demo/attach.py || status=$?
if [ "$status" != 0 ]; then
    stop "the demo did not go as expected. Every step of it is in /var/tmp/splinter-demo.log" "$status"
fi
cat <<V

virtax is still here, and none of our code runs in it now. What you can do next:
  sudo setup/try.sh              the same again
  sudo setup/try.sh --remove     takes all of it out. ENDS every machine on this server
V
