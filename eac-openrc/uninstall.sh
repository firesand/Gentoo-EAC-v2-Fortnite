#!/bin/sh
# Removes the eac-openrc adapter. Run as root:  sudo ./uninstall.sh
# Epic's own files (/usr/local/bin/easyanticheat_eos, /var/lib/easyanticheat_eos,
# its unit files in /usr/lib/systemd/system) are left alone; remove those first
# with Epic's setup program, while the adapter is still installed.
set -eu

[ "$(id -u)" -eq 0 ] || { echo "Run this with sudo." >&2; exit 1; }

base=/usr/local/libexec/eac-openrc
initd=/etc/init.d/easyanticheat_eos
confd=/etc/conf.d/easyanticheat_eos

if [ -e "$initd" ] && ! grep -q 'eac-openrc' "$initd"; then
    echo "$initd was not installed by eac-openrc. Not touching it." >&2
    exit 1
fi

if [ -x "$initd" ]; then
    rc-service easyanticheat_eos stop 2>/dev/null || :
    rc-update del easyanticheat_eos default 2>/dev/null || :
fi

rm -f "$initd" "$confd" "$base/eac-activate" "$base/bin/systemctl" "$base/bin/systemd-run"
# Remove the library link only if it is the link to elogind that install.sh makes.
if [ -L "$base/lib/libsystemd.so.0" ] && [ "$(readlink "$base/lib/libsystemd.so.0")" = /usr/lib64/libelogind.so.0 ]; then
    rm -f "$base/lib/libsystemd.so.0"
fi
rmdir "$base/bin" 2>/dev/null || :
# The lib folder may hold a library you put there; it is removed only when empty.
rmdir "$base/lib" 2>/dev/null || echo "Kept $base/lib because it is not empty."
rmdir "$base" 2>/dev/null || :
echo "eac-openrc removed. The log /var/log/easyanticheat_eos.log was kept."
