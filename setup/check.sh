#!/bin/bash
# Looks whether setup/try.sh can work on this server. It only reads and changes nothing. Usage: sudo setup/check.sh
# One line for each thing. It ends with 0 when nothing is missing, and with 3 when something is.
set -uo pipefail
kept=/var/lib/splinter-try      # what setup/try.sh keeps on a server it has worked on
missing=0

good() { printf 'good      %-14s %s\n' "$1" "$2"; }
note() { printf 'look      %-14s %s\n' "$1" "$2"; }
bad() { printf 'MISSING   %-14s %s\n' "$1" "$2"; missing=$((missing + 1)); }
text() { cat "$1" 2>/dev/null || true; }

linux=$(uname -r)
# What the release file says, without running it here.
release=$(. /etc/os-release 2>/dev/null && echo "${ID:-} ${VERSION_ID:-}")

if [ "$(id -u)" = 0 ]; then
    good root "yes"
else
    bad root "this is not root. Start it with sudo"
fi

# Ubuntu 26.04 comes with sudo-rs, and can have the older one too.
if command -v sudo >/dev/null; then
    good sudo "$(sudo --version | sed -n 1p)"
else
    bad sudo "there is none, and virtax's installer needs it: apt-get install sudo"
fi

if [ "$(uname -m)" = x86_64 ]; then
    good processor "x86-64"
else
    bad processor "this is $(uname -m), and the attach module is for x86-64 only"
fi

# 10, 232 is the number of Linux's KVM device: another file in its place does not count.
if [ "$(stat -L -c %t:%T /dev/kvm 2>/dev/null)" != a:e8 ]; then
    bad KVM "there is no /dev/kvm. Switch on virtualization in the firmware, or take a cloud server with nested virtualization"
elif [ "$(id -u)" = 0 ] && ! (: <>/dev/kvm) 2>/dev/null; then
    bad KVM "/dev/kvm is there and cannot be opened. In a container: use the server itself"
elif [ "$(text /sys/module/kvm_intel/parameters/ept)$(text /sys/module/kvm_amd/parameters/npt)" = N ]; then
    bad KVM "nested paging (EPT or NPT) is off"
else
    good KVM "/dev/kvm"
fi

if [ "$release" = "ubuntu 26.04" ]; then
    good system "Ubuntu 26.04"
else
    bad system "this is ${release:-not known}, and we tried it on Ubuntu 26.04 only. Take a server with that"
fi

if ! printf '6.17\n%s\n' "$linux" | sort -VC; then
    bad Linux "$linux is too old: virtax needs 6.17 or later"
elif [ ! -d /sys/kernel/livepatch ]; then
    bad Linux "$linux was built without live patching, which attach needs. Take Ubuntu's own Linux"
elif grep -qs '^CONFIG_X86_KERNEL_IBT=y' "/boot/config-$linux"; then
    bad Linux "$linux was built with IBT, with which attach does not work"
elif others=$(ls /sys/kernel/livepatch | grep -vx virtax_attach | tr "\n" " "); then
    bad Linux "another live patch is on (${others% }). Take it off first"
elif [ "$linux" = 7.0.0-1024-azure ]; then
    good Linux "$linux, the one of our runs on GitHub"
else
    good Linux "$linux has what is needed. Our runs on GitHub used 7.0.0-1024-azure"
fi

if [ -e "/lib/modules/$linux/build/Makefile" ] || apt-cache show "linux-headers-$linux" >/dev/null 2>&1; then
    good headers "of $linux"
else
    note headers "apt does not know linux-headers-$linux yet. If 'apt-get update' does not change that, no module can be built here"
fi

lock=$(text /sys/kernel/security/lockdown)
if [ "$(text /sys/module/module/parameters/sig_enforce)" = Y ] || [[ "${lock:-[none]}" != *"[none]"* ]]; then
    bad "Secure Boot" "this Linux only loads signed modules, and ours is not signed. Switch Secure Boot off in the firmware"
else
    good "Secure Boot" "off, or not in the way"
fi

# A server sold with 16 GB shows a little less.
memory=$(awk '/^MemTotal/ {print int($2 / 1048576)}' /proc/meminfo)
if [ "$memory" -ge 14 ]; then
    good memory "$memory GB"
else
    bad memory "$memory GB, and we tried it with 16 GB and not with less"
fi

# The second time virtax is there already.
need=60
[ ! -e "$kept/installed" ] || need=30
disk=$(df -BG --output=avail /var/lib | tail -1 | tr -dc 0-9)
if [ "${disk:-0}" -ge "$need" ]; then
    good disk "$disk GB free"
else
    bad disk "${disk:-0} GB free where /var/lib is, and it needs $need GB"
fi

if [ -e "$kept/before" ]; then
    good virtax "what is here was put here by setup/try.sh"
elif [ -e /etc/virtax ] || [ -e /var/lib/virtax ] || [ -e /usr/local/bin/virtax-worker ] || [ -e /sys/module/virtax_host ]; then
    bad virtax "virtax is on this server already, and the demo may harm its machines. Take a server without it"
else
    good virtax "not here yet"
fi

if [ "$missing" = 0 ]; then
    echo "check: nothing is missing"
else
    echo "check: $missing missing. Nothing was changed"
    exit 3
fi
