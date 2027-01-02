#!/bin/bash
# Installs virtax as it is released on a new server, with nothing of ours. Usage: module/attach/stock.sh
set -euo pipefail
release=${RELEASE:-0.1.30}
site=https://storage.googleapis.com/virtax-releases
one=$HOME/virtax-one
echo "kernel $(uname -r), $(nproc) processors, $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2)"
echo "nested paging: $(cat /sys/module/kvm_{intel/parameters/ept,amd/parameters/npt} 2>/dev/null | tr '\n' ' ')"
grep -E '^CONFIG_(LIVEPATCH|KALLSYMS_ALL|X86_KERNEL_IBT|MODULE_SIG_FORCE|DEBUG_INFO_BTF_MODULES|MEMORY_FAILURE)=' "/boot/config-$(uname -r)"
cat /sys/kernel/security/lockdown 2>/dev/null || true
sudo apt-get update -qq
sudo apt-get install -yqq dkms jq zstd openssh-server "linux-headers-$(uname -r)" >/dev/null
sudo systemctl start ssh
route=$(ip route get 1.1.1.1)
card=$(sed -n 's/.* dev \([^ ]*\).*/\1/p' <<<"$route")
address=$(sed -n 's/.* src \([^ ]*\).*/\1/p' <<<"$route")
mkdir -p "$one" ~/.ssh ~/.local/bin
cd "$one"
curl -fsSL --retry 3 $site/install-virtax-install.sh | VIRTAX_VERSION=$release sh
curl -fsSL --retry 3 $site/install-vx.sh | VIRTAX_VERSION=$release sh
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -q -t ed25519 -N '' -f ~/.ssh/id_ed25519
cat ~/.ssh/id_ed25519.pub >>~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
ssh-keyscan -H "$address" >>~/.ssh/known_hosts 2>/dev/null
./virtax-install init --example single-node
sed -i "s/192\.0\.2\.10/$address/g; s/ssh = \"ubuntu@/ssh = \"$USER@/; s/^version = .*/version = \"$release\"/; s/^outside = .*/outside = \"$card\"/" cluster.toml
./virtax-install up cluster.toml
umask 077
cat >~/splinter.env <<V
export PATH=\$PATH:$HOME/.local/bin
export VIRTAX_API=$address
export VIRTAX_API_KEY=\$(cat $one/.virtax-state/api-key)
V
. ~/splinter.env
vx node list
