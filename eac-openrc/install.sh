#!/bin/sh
# Installs or updates the eac-openrc adapter. Run as root:  sudo ./install.sh
# It copies five files and, if needed, links elogind's library under the name
# Epic's programs ask for. It starts nothing and enables nothing.
set -eu

[ "$(id -u)" -eq 0 ] || { echo "Run this with sudo." >&2; exit 1; }

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
base=/usr/local/libexec/eac-openrc
initd=/etc/init.d/easyanticheat_eos
confd=/etc/conf.d/easyanticheat_eos
elogind=/usr/lib64/libelogind.so.0

for file in eac-activate systemctl systemd-run easyanticheat_eos.initd easyanticheat_eos.confd; do
    [ -f "$here/$file" ] || { echo "Missing $here/$file" >&2; exit 1; }
done

# Never replace a service file that is not ours.
if [ -e "$initd" ] && ! grep -q 'eac-openrc' "$initd"; then
    echo "$initd exists and was not installed by eac-openrc. Not touching it." >&2
    exit 1
fi

install -d -o root -g root -m 0755 "$base" "$base/bin" "$base/lib"
install -o root -g root -m 0755 "$here/eac-activate" "$base/eac-activate"
install -o root -g root -m 0755 "$here/systemctl" "$base/bin/systemctl"
install -o root -g root -m 0755 "$here/systemd-run" "$base/bin/systemd-run"
install -o root -g root -m 0755 "$here/easyanticheat_eos.initd" "$initd"
if [ -e "$confd" ]; then
    echo "Kept your existing $confd"
else
    install -o root -g root -m 0644 "$here/easyanticheat_eos.confd" "$confd"
fi

# Epic's setup program and service need libsystemd.so.0 to start at all. They use
# three functions from it, all of which elogind's library provides under the same
# version tags (checked 2026-12-04). The link lives in a private folder that is
# used for Epic's programs only. A system without elogind needs the library from
# elsewhere: a package that installs it system-wide, or a copy in that folder.
if ldconfig -p 2>/dev/null | grep -q 'libsystemd\.so\.0'; then
    echo "This system has its own libsystemd.so.0; no link needed."
elif [ -e "$base/lib/libsystemd.so.0" ]; then
    echo "Kept the existing $base/lib/libsystemd.so.0"
elif [ -e "$elogind" ]; then
    ln -s "$elogind" "$base/lib/libsystemd.so.0"
    echo "Linked $base/lib/libsystemd.so.0 -> $elogind"
else
    echo "Warning: neither libsystemd.so.0 nor $elogind exists. Epic's programs will not start" >&2
    echo "until a package provides libsystemd.so.0 or a copy is placed in $base/lib." >&2
    echo "See \"What you need\" in the main README for a system without elogind." >&2
fi

cat <<EOF
Installed:
  $base/eac-activate
  $base/bin/systemctl, $base/bin/systemd-run   (kept off the normal PATH on purpose)
  $initd
  $confd
Nothing was started or enabled. If the service was already running, restart it:
  sudo rc-service easyanticheat_eos restart
EOF
