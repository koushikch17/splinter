#!/bin/bash
# Shows on a new server what bad kernel code and a failed page do to five running machines, without Splinter and with it.
# Usage: sudo setup/try.sh              looks (setup/check.sh), installs virtax as it is released, runs demo/attach.py
#        sudo setup/try.sh --remove     takes out again what it put in, and virtax with all that is in it. It refuses when a
#                                       machine or a point of yours is there. With --remove --all it does not look, and DELETES them
# For a server you can throw away: our code runs in its kernel. It may be started again at any time and goes on
# from there. It refuses when a machine of yours is here by then, or when you have attached Splinter yourself.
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
lock=/run/$user.lock
units="virtax-console virtax-control virtax-ingress virtax-worker virtax-storage virtax-unanswered virtax-single-node"

step="the start"
say() { step=$*; printf '\n== %s\n' "$*"; }
stop() { trap - ERR; echo "try: $1" >&2; exit "${2:-1}"; }
# Only before the first change.
refuse() { rm -f "$lock"; stop "$1" 3; }
# No step ends without a word: whatever fails and is not dealt with where it stands is named here.
# A program that ends with 3 does not make it a refusal of ours: something may be changed by then.
failed() { stop "failed in \"$step\", line $2, with $1: $3
try: start the same again, or take out what is there: sudo setup/try.sh --remove" "$(($1 == 3 ? 1 : $1))"; }
trap 'failed $? $LINENO "$BASH_COMMAND"' ERR
trap 'stop "stopped in \"$step\". Start the same again, or take out what is there: sudo setup/try.sh --remove" 130' INT TERM HUP
as_user() { (cd "$kept" && sudo -u "$user" -H -- "$@"); }
# One of our programs or vx, as root and with what it needs to reach virtax.
with_virtax() { as_user bash -c '. ~/splinter.env && sudo env PATH="$PATH" VIRTAX_API="$VIRTAX_API" VIRTAX_API_KEY="$VIRTAX_API_KEY" "$@"' - "$@"; }

prepare() {
    if [ ! -e "$kept/before" ]; then
        mkdir -p "$kept"      # remove() knows that this folder without the note means: nothing else was made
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

# The machines or points of virtax, one in a line: its id and its name.
listed() { with_virtax vx --json "$1" list | jq -r ".${1}s[] | \"\(.id) \(.name)\""; }
# Whether this is a name that proof/crowd.py gives for demo/attach.py: demo-code and its copies demo-code-0 to -3, the same with page.
of_demo() { [[ $1 =~ ^demo-(code|page)(-[0-3])?$ ]]; }

# What a demo that was killed has left. Machines of somebody else are not touched, and then there is no demo.
# First it looks at all that can make it refuse, and only then it changes something.
clear_up() {
    local machines points id name seen=" "
    machines=$(listed machine)
    points=$(listed point)
    while read -r id name; do
        [ -n "$id" ] || continue
        # The demo's: its note is here, and it gives each name once.
        if [ ! -e "$kept/demo" ] || ! of_demo "$name" || [[ "$seen" == *" $name "* ]]; then
            refuse "there is a machine here that may be yours ($id, $name), and the demo may harm it. Remove it first. Nothing was changed"
        fi
        seen+="$name "
    done <<<"$machines"
    if [ -e /sys/module/virtax_attach ]; then
        # The demo attaches only while its machines are here. Without them, or without its note, somebody else has attached.
        if [ ! -e "$kept/demo" ] || [ "$seen" = " " ]; then
            refuse "Splinter is attached here, and not by this demo. The demo needs it off: sudo ./splinter detach. Nothing was changed"
        fi
        python3 "$here/module/attach/attach.py" off --lost
    fi
    while read -r id name; do
        [ -n "$id" ] || continue
        with_virtax vx machine stop "$id" --force --wait >/dev/null </dev/null || true
        with_virtax vx machine remove "$id" --disks all >/dev/null </dev/null
    done <<<"$machines"
    # A point does not disturb the demo, and a name does not prove whose it is.
    while read -r id name; do
        ! of_demo "$name" || echo "the point $id ($name) stays: it may be yours. Else: vx point remove $id"
    done <<<"$points"
}

# Before --remove: virtax goes with all that is in it, so nothing of somebody else may be there.
nothing_of_others() {
    local found id name
    if ! found=$(listed machine && listed point); then
        refuse "virtax does not say whether machines or points of yours are here. Nothing was changed. To take it out with all that is in it: sudo setup/try.sh --remove --all"
    fi
    while read -r id name; do
        [ -z "$id" ] || of_demo "$name" ||
            refuse "$id ($name) in virtax may be yours, and would be deleted. Nothing was changed. Remove it first, or take out virtax with all that is in it: sudo setup/try.sh --remove --all"
    done <<<"$found"
}

remove() {
    local unit ssh forward new dumps
    if [ ! -e "$kept/before" ]; then
        [ -e "$kept" ] || refuse "nothing of setup/try.sh is on this server. Nothing was changed"
        # Killed before the note was there, when nothing else was made yet, or at the very end of --remove, when all else was out.
        rm -rf --one-file-system "$kept"
        echo "There was only the folder $kept, from a start or a --remove that was stopped. It is out."
        return
    fi
    [ ! -e "$kept/installed" ] || [ "${1:-}" = --all ] || nothing_of_others
    ssh=$(sed -n 's/^ssh=//p' "$kept/before")
    forward=$(sed -n 's/^forward=//p' "$kept/before")
    if [ -e /sys/module/virtax_attach ]; then
        say "Giving the module back to virtax's own code"
        python3 "$here/module/attach/attach.py" off --lost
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
    rm -rf /var/tmp/splinter-demo /var/tmp/splinter-demo.log "$log" "$rights" "$rights.new"
    if id "$user" >/dev/null 2>&1; then      # not there when --remove was stopped after this
        pkill -u "$user" || true
        for _ in $(seq 50); do pgrep -u "$user" >/dev/null || break; sleep 0.2; done
        # What virtax's installer leaves in /tmp when it is killed.
        find /tmp /var/tmp -maxdepth 1 -user "$user" -exec rm -rf {} +
    fi
    # The demo ends machines on purpose, and Linux keeps a dump of each, with the machine's memory in it. Only those since we came here.
    for dumps in /var/lib/systemd/coredump /var/lib/apport/coredump /var/crash; do
        [ ! -d "$dumps" ] || find "$dumps" -maxdepth 1 -type f -name '*virtax-vmm.*' -newer "$kept/before" -delete
    done
    ! id "$user" >/dev/null 2>&1 || userdel "$user"
    rm -rf --one-file-system "$kept"      # last: as long as it is there, --remove can be asked again
    echo "All of it is out."
    [ -z "$new" ] || printf 'Packages of Ubuntu that came with it and stay, as others may use them by now:\n  %s\n' "$new"
}

case "$*" in
    "" | --remove | "--remove --all") ;;
    *) sed -n '2,8p' "$0" | sed 's/^# //'; exit 2 ;;
esac
if [ "$(id -u)" != 0 ]; then stop "this needs root: sudo setup/try.sh ${1:-}" 3; fi
exec 9>"$lock"
# The second look: the one before us may have taken the file away since we opened it.
flock -n 9 && [ "$lock" -ef /proc/self/fd/9 ] || stop "another one is at work. Nothing was changed" 3

if [ "${1:-}" = --remove ]; then
    remove "${2:-}"
    rm -f "$lock"
    exit 0
fi

say "1 of 3. Can this server do it?"
"$here/setup/check.sh" || refuse "this server cannot do it. Nothing was changed"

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
touch "$kept/demo"      # as long as this is there, a module that is attached may be the demo's
as_user "$kept/splinter/proof/run.sh" demo/attach.py || status=$?
[ -e /sys/module/virtax_attach ] || rm -f "$kept/demo"
if [ "$status" != 0 ]; then
    stop "the demo did not go as expected. Every step of it is in /var/tmp/splinter-demo.log"
fi
cat <<V

virtax is still here, and none of our code runs in it now. What you can do next:
  sudo setup/try.sh              the same again
  sudo setup/try.sh --remove     takes all of it out
V
