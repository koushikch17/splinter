#!/bin/bash
# Installs a one-server virtax cluster here, then puts Splinter's build in place of its programs.
# Usage: setup/install.sh, after setup/build.sh. Needs a kernel of 6.17 or later and /dev/kvm.
# The kernel module and the guest's files are those of release 0.1.28: our commit does not change them.
set -euo pipefail
release=0.1.28
source=${VIRTAX_DIR:-$HOME/virtax}/target/release
site=https://storage.googleapis.com/virtax-releases
one=$HOME/virtax-one
bin=$HOME/.local/bin

[ -c /dev/kvm ] || { echo "install: this server has no /dev/kvm" >&2; exit 1; }
printf '6.17\n%s\n' "$(uname -r)" | sort -VC || { echo "install: the kernel is $(uname -r), and virtax needs 6.17 or later" >&2; exit 1; }
[ -x "$source/virtax-vmm" ] || { echo "install: run setup/build.sh first" >&2; exit 1; }

# The kernel module is built here, and virtax-install comes in over SSH.
sudo apt-get update -qq
sudo apt-get install -yqq dkms jq openssh-server "linux-headers-$(uname -r)" >/dev/null
sudo systemctl start ssh

route=$(ip route get 1.1.1.1)
card=$(sed -n 's/.* dev \([^ ]*\).*/\1/p' <<<"$route")
address=$(sed -n 's/.* src \([^ ]*\).*/\1/p' <<<"$route")

if ! systemctl is-active --quiet virtax-worker; then
    mkdir -p "$one" ~/.ssh
    cd "$one"
    curl -fsSL --retry 3 $site/install-virtax-install.sh | VIRTAX_VERSION=$release sh
    # virtax-install reaches its hosts over SSH, this one too.
    [ -f ~/.ssh/id_ed25519 ] || ssh-keygen -q -t ed25519 -N '' -f ~/.ssh/id_ed25519
    grep -qsf ~/.ssh/id_ed25519.pub ~/.ssh/authorized_keys || cat ~/.ssh/id_ed25519.pub >>~/.ssh/authorized_keys
    chmod 600 ~/.ssh/authorized_keys
    ssh-keyscan -H "$address" >>~/.ssh/known_hosts 2>/dev/null
    rm -f cluster.toml
    ./virtax-install init --example single-node
    sed -i "s/192\.0\.2\.10/$address/g; s/ssh = \"ubuntu@/ssh = \"$USER@/; s/^version = .*/version = \"$release\"/; s/^outside = .*/outside = \"$card\"/" cluster.toml
    ./virtax-install up cluster.toml
fi

# What the tools need to reach the cluster.
mkdir -p "$bin"
umask 077
cat >~/splinter.env <<V
export PATH=\$PATH:$bin
export VIRTAX_API=$address
export VIRTAX_API_KEY=\$(cat $one/.virtax-state/api-key)
V
umask 022
install -m 755 "$source/vx" "$bin/vx"
. ~/splinter.env

for machine in $(vx machine list --json | jq -r '.machines[] | select(.phase != "stopped") | .id'); do
    vx machine stop "$machine" --force --wait >/dev/null
done
sudo systemctl stop virtax-worker virtax-storage virtax-ingress virtax-console virtax-control
# The worker keeps spare monitors ready: an old one left here would run the next machine.
sudo pkill -x virtax-vmm || true
for program in control console worker vmm ingress; do
    sudo install -m 755 "$source/virtax-$program" "/usr/local/bin/virtax-$program"
done
sudo systemctl start virtax-control
sleep 2
sudo systemctl start virtax-console virtax-storage virtax-worker virtax-ingress
for _ in $(seq 30); do
    vx node list 2>/dev/null | grep -q 'worker.*alive' && break
    sleep 1
done
vx node list
echo "install: done. Run '. ~/splinter.env' before vx."
