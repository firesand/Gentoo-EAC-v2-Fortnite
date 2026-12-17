#!/usr/bin/python3 -I
"""Self-test for the scripts in eac-boot.  Run as a normal user:

    ./tests/selftest.py

Each script is run as a copy whose fixed paths point into a folder made for the
test, with stand-ins for the commands that would reach the system (efibootmgr,
dracut, mount, findmnt, lsblk, df, depmod, modinfo, sbverify, curl and others)
and a made-up package mirror.  Nothing outside that folder is changed.  It shows
that the logic holds: what is replaced when, what survives an interruption,
which firmware entry is chosen.  It cannot show what the real tools, a real EFI
partition or the firmware do.
"""
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import io
import hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
LOADER = "\\EFI\\cachyos-eac\\systemd-bootx64.efi"
OUR_PART = "11111111-2222-3333-4444-555555555555"
OTHER_PART = "99999999-8888-7777-6666-555555555555"
results = []

# Paths the scripts name outright.  In the copies they point below the test's own root.
PREFIXES = ("/var/lib/eac-gentoo", "/usr/lib/modules", "/boot", "/efi", "/etc/xdg",
            "/usr/share/cachyos-eac", "/var/lib/sbctl", "/var/db/pkg", "/proc/cmdline",
            "/proc/net/unix", "/sys/class/block", "/usr/local/bin/easyanticheat_eos")
PREFIX = re.compile(r"(?<![\w/.$}\\-])(" + "|".join(re.escape(p) for p in sorted(PREFIXES, key=len, reverse=True))
                    + r")(?![\w-])")

STAND_INS = {
    "id": 'if [ "${1:-}" = -u ]; then echo "${FAKE_UID:-0}"; else exec @id@ "$@"; fi\n',
    "uname": 'if [ "${1:-}" = -r ] && [ -e "$FIX/uname" ]; then cat "$FIX/uname"; else exec @uname@ "$@"; fi\n',
    "findmnt": 'field=; target=0; path=\n'
               'while [ $# -gt 0 ]; do\n'
               '    case "$1" in -no) field=$2; shift ;; --target) target=1 ;; *) path=$1 ;; esac\n'
               '    shift\n'
               'done\n'
               'line=$(awk -v p="$path" \'$1 == p\' "$FIX/mounts" 2>/dev/null | head -1)\n'
               'if [ -z "$line" ]; then\n'
               '    [ "$target" = 1 ] || exit 1\n'
               '    line="/ /dev/fakeroot ext4 rw"\n'
               'fi\n'
               'set -- $line\n'
               'case "$field" in TARGET) echo "$1" ;; SOURCE) echo "$2" ;; FSTYPE) echo "$3" ;; OPTIONS) echo "$4" ;; esac\n',
    "lsblk": 'case "${2:-}" in PKNAME) echo fakedisk ;; PARTUUID) cat "$FIX/partuuid" 2>/dev/null ;; esac\nexit 0\n',
    "df": 'printf \'Filesystem 1024-blocks Used Available Capacity Mounted on\\n/dev/fakeesp1 1000000 1 %s 1%% %s\\n\' '
          '"$(cat "$FIX/free_kb" 2>/dev/null || echo 900000)" "${2:-}"\n',
    "efibootmgr": 'if [ $# -eq 0 ]; then cat "$FIX/efibootmgr"; exit 0; fi\n'
                  'echo "efibootmgr $*" >> "$LOG"\n'
                  'case " $* " in *" --create-only "*)\n'
                  '    count=$(grep -c \'^Boot[0-9A-F]\\{4\\}\' "$FIX/efibootmgr")\n'
                  '    printf \'Boot%04X* Gentoo EAC\\tHD(1,GPT,%s,0x800,0x200000)/\\\\EFI\\\\cachyos-eac\\\\systemd-bootx64.efi\\n\' '
                  '"$((count + 16))" "$(cat "$FIX/partuuid")" >> "$FIX/efibootmgr" ;;\n'
                  'esac\n',
    "dracut": 'for last; do :; done\n'
              'echo "dracut $*" >> "$LOG"\n'
              'if [ -e "$FIX/dracut_fail" ]; then exit 1; fi\n'
              'if [ -e "$FIX/dracut_uki" ]; then printf \'MZ made-up unified kernel image\\n\' > "$last"\n'
              'else echo "initramfs made by: dracut $*" > "$last"; fi\n',
    "install": 'for last; do :; done\n'
               'if [ -e "$FIX/fail_install" ]; then\n'
               '    case "$last" in *"$(cat "$FIX/fail_install")")\n'
               '        echo "install: cannot create regular file \'$last\': No space left on device" >&2; exit 1 ;;\n'
               '    esac\n'
               'fi\n'
               '@install@ "$@" || exit\n'
               'if [ -e "$FIX/corrupt_install" ]; then\n'
               '    case "$last" in *"$(cat "$FIX/corrupt_install")") echo damaged >> "$last" ;; esac\n'
               'fi\n',
    "bsdtar": 'if [ -e "$FIX/fail_extract" ]; then\n'
              '    case " $* " in *"$(cat "$FIX/fail_extract")"*" -C "*) echo "bsdtar: write error" >&2; exit 1 ;; esac\n'
              'fi\n'
              'exec @bsdtar@ "$@"\n',
    "curl": 'out=; url=\n'
            'while [ $# -gt 0 ]; do\n'
            '    case "$1" in -o) out=$2; shift ;; --retry|--connect-timeout) shift ;; -*) ;; *) url=$1 ;; esac\n'
            '    shift\n'
            'done\n'
            'echo "curl $url" >> "$LOG"\n'
            'if [ -e "$FIX/offline" ]; then exit 6; fi\n'
            'cp "$MIRROR/$(basename "$url")" "$out"\n',
    "mv": 'for last; do :; done\n'
          'if [ -e "$FIX/fail_mv" ]; then\n'
          '    case "$last" in *"$(cat "$FIX/fail_mv")") echo "mv: cannot move to \'$last\': Input/output error" >&2; exit 1 ;; esac\n'
          'fi\n'
          'exec @mv@ "$@"\n',
    "modinfo": 'cat "$3"\n',
    "sbverify": 'case "${1:-}" in\n'
                '    --cert) head -c 6 "$3" | grep -q \'^SIGNED\' ;;\n'
                '    --list) if head -c 7 "$2" | grep -q \'^SIGNED2\'; then printf \'signature 1\\nsignature 2\\n\'\n'
                '            elif head -c 6 "$2" | grep -q \'^SIGNED\'; then printf \'signature 1\\n\'; fi ;;\n'
                'esac\n',
    "sbctl": 'exit 1\n',
    "tpm2_eventlog": 'exit 0\n',
}
for quiet in ("depmod", "chown", "mount", "sync", "eclean-kernel", "reboot"):
    STAND_INS[quiet] = 'echo "%s $*" >> "$LOG"\n' % quiet


def check(name, condition, detail=""):
    results.append((name, bool(condition)))
    print(("PASS  " if condition else "FAIL  ") + name + (f"   [{detail}]" if detail and not condition else ""))


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def write(path, data=b""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data if isinstance(data, bytes) else data.encode())


class Sandbox:
    def __init__(self, work, name="box"):
        self.top = os.path.join(work, name)
        self.root, self.bin, self.fix = (os.path.join(self.top, part) for part in ("root", "bin", "fix"))
        self.mirror, self.project = os.path.join(self.top, "mirror"), os.path.join(self.top, "project", "eac-boot")
        self.log = os.path.join(self.top, "calls.log")
        for folder in (self.root, self.bin, self.fix, self.mirror, self.project):
            os.makedirs(folder)
        real = {tool: shutil.which(tool) for tool in ("id", "uname", "install", "bsdtar", "mv")}
        missing = [tool for tool, path in real.items() if not path]
        if missing or not shutil.which("openssl"):
            sys.exit("selftest: needs " + ", ".join(missing or ["openssl"]))
        for command, body in STAND_INS.items():
            for tool, path in real.items():
                body = body.replace(f"@{tool}@", path)
            path = os.path.join(self.bin, command)
            write(path, f"#!/bin/sh\nFIX='{self.fix}'\nLOG='{self.log}'\nMIRROR='{self.mirror}'\n{body}")
            os.chmod(path, 0o755)
        self.esp = self.root + "/boot/efi"
        os.makedirs(self.esp)
        os.makedirs(self.root + "/boot/EFI")           # where a kernel clean-up tool would look as well
        os.makedirs(self.root + "/usr/lib/modules")
        write(self.root + "/proc/cmdline", "BOOT_IMAGE=/vmlinuz root=UUID=abc rw quiet\n")
        write(self.root + "/sys/class/block/fakeesp1/partition", "1\n")
        write(self.fix + "/mounts", f"{self.esp} /dev/fakeesp1 vfat rw,relatime\n")
        write(self.fix + "/partuuid", OUR_PART + "\n")
        write(self.fix + "/efibootmgr", "BootCurrent: 0001\nTimeout: 1 seconds\nBootOrder: 0001\n"
              "Boot0001* gentoo\tHD(2,GPT,aaaaaaaa-0000-0000-0000-000000000000,0x1000,0x100000)/\\EFI\\gentoo\\grubx64.efi\n")
        self.ca = self.new_ca("ca")
        for script in ("fetch-cachyos-eac", "install-eac-boot", "eac-check", "eac-entry"):
            self.copy(script)

    def new_ca(self, name):
        folder = os.path.join(self.top, name)
        os.makedirs(folder)
        crt = os.path.join(folder, "ca.crt")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3", "-subj",
                        "/CN=Selftest EAC CA " + name, "-keyout", os.path.join(folder, "key.pem"), "-out", crt],
                       check=True, capture_output=True)
        der = subprocess.run(["openssl", "x509", "-in", crt, "-outform", "DER"], check=True, capture_output=True).stdout
        fingerprint = subprocess.run(["openssl", "x509", "-in", crt, "-noout", "-fingerprint", "-sha256"],
                                     check=True, capture_output=True, text=True).stdout.strip().split("=", 1)[1]
        return {"crt": read(crt), "der": der, "fingerprint": fingerprint}

    def copy(self, script):
        with open(os.path.join(SCRIPTS, script)) as handle:
            text = handle.read()
        if script != "fetch-cachyos-eac":                     # that one keeps the PATH it is given
            fixed = "PATH=/usr/sbin:/usr/bin:/sbin:/bin"
            if fixed not in text:
                sys.exit(f"selftest: {script} no longer sets {fixed}; the test has to follow the script")
            text = text.replace(fixed, f"PATH={self.bin}:/usr/bin:/bin")
        else:
            text, count = re.subn(r'^CA_FINGERPRINT="[^"]*"$', f'CA_FINGERPRINT="{self.ca["fingerprint"]}"', text, flags=re.M)
            if count != 1:
                sys.exit("selftest: the certificate fingerprint was not found in fetch-cachyos-eac")
        text = PREFIX.sub(lambda match: self.root + match.group(1), text)
        path = os.path.join(self.project, script)
        write(path, text)
        os.chmod(path, 0o755)

    def run(self, script, *args, uid=0, **env):
        done = subprocess.run([os.path.join(self.project, script), *args], capture_output=True, text=True, timeout=120,
                              env={"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": self.top, "LC_ALL": "C",
                                   "FAKE_UID": str(uid), "EAC_MIRROR": "http://mirror.invalid/repo", **env})
        return done.returncode, done.stdout + done.stderr

    def flag(self, name, value=None):
        path = os.path.join(self.fix, name)
        if value is None:
            if os.path.exists(path):
                os.remove(path)
        else:
            write(path, value)

    def calls(self, clear=True):
        lines = read(self.log).decode().splitlines() if os.path.exists(self.log) else []
        if clear and os.path.exists(self.log):
            os.remove(self.log)
        return lines

    # ---- the made-up mirror
    def publish(self, version, nvidia=None, ca=None, signed=True, v3=None, v3_nvidia=None, v3_arch="x86_64"):
        """Put one EAC kernel into the mirror's generic repository, with the boot manager
        and the key, and optionally another kernel into its x86-64-v3 repository.  Both
        repositories keep their files in one folder here; the stand-in for curl goes by
        the file name and records the whole address."""
        ca = ca or self.ca

        def kernel(pkgver, driver, arch):
            krel = f"{pkgver}-cachyos-eac"
            mark = b"SIGNED " if signed else b"plain  "
            found = {"linux-cachyos-eac": (pkgver, arch, {
                f"usr/lib/modules/{krel}/vmlinuz": mark + b"kernel " + krel.encode(),
                f"usr/lib/modules/{krel}/kernel/README": b"modules of " + krel.encode()}, "")}
            if driver:
                found["linux-cachyos-eac-nvidia-open"] = (pkgver, arch, {
                    f"usr/lib/modules/{krel}/extramodules/nvidia.ko.zst": driver.encode()},
                    f"%DEPENDS%\nlinux-cachyos-eac={pkgver}\nnvidia-utils={driver}\n\n")
            return found

        generic = kernel(version, nvidia, "x86_64")
        generic["systemd-boot-cachyos-signed"] = ("262.2_1-1", "x86_64", {
            "usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed": b"SIGNED boot manager"}, "")
        generic["cachyos-eac-signing-key"] = ("1-2", "any", {
            "usr/share/cachyos-eac/cachyos-eac-ca.crt": ca["crt"],
            "usr/share/cachyos-eac/cachyos-eac-ca.der": ca["der"],
            "var/lib/sbctl/keys/custom/db/cachyos-eac-ca.der": ca["der"]}, "")
        other = kernel(v3, v3_nvidia, v3_arch) if v3 else {}
        other["some-other-package"] = ("1.0-1", "x86_64_v3", {"usr/share/doc/other": b"not ours"}, "")

        shutil.rmtree(self.mirror)
        os.makedirs(self.mirror)
        for index, packages in (("cachyos.db", generic), ("cachyos-v3.db", other)):
            with tarfile.open(os.path.join(self.mirror, index), "w") as tar_index:
                for name, (pkgver, arch, files, extra) in packages.items():
                    filename = f"{name}-{pkgver}-{arch}.pkg.tar.zst"
                    package = os.path.join(self.mirror, filename)
                    with tarfile.open(package, "w") as tar:
                        for member, data in files.items():
                            info = tarfile.TarInfo(member)
                            info.size = len(data)
                            tar.addfile(info, io.BytesIO(data))
                    desc = (f"%FILENAME%\n{filename}\n\n%NAME%\n{name}\n\n%VERSION%\n{pkgver}\n\n"
                            f"%CSIZE%\n{os.path.getsize(package)}\n\n"
                            f"%SHA256SUM%\n{hashlib.sha256(read(package)).hexdigest()}\n\n"
                            f"%ARCH%\n{arch}\n\n{extra}").encode()
                    info = tarfile.TarInfo(f"{name}-{pkgver}/desc")
                    info.size = len(desc)
                    tar_index.addfile(info, io.BytesIO(desc))
        return f"{v3 or version}-cachyos-eac" if v3 and v3_arch == "x86_64" else f"{version}-cachyos-eac"

    def fetched(self):
        """The addresses the download script asked for since the last look."""
        return [line.split(" ", 1)[1] for line in self.calls() if line.startswith("curl ")]

    # ---- what is there
    def staged(self, folder="staging"):
        path = os.path.join(self.project, folder, "EAC-STAGING-INFO")
        if not os.path.exists(path):
            return None
        return dict(line.split("=", 1) for line in read(path).decode().splitlines())["KERNEL_RELEASE"]

    def state(self):
        path = self.root + "/var/lib/eac-gentoo/state"
        if not os.path.exists(path):
            return {}
        return dict(line.split("=", 1) for line in read(path).decode().splitlines())

    def boot_files(self):
        found = {}
        for name in ("EFI/cachyos-eac/vmlinuz", "EFI/cachyos-eac/initrd", "EFI/cachyos-eac/systemd-bootx64.efi",
                     "loader/entries/gentoo-eac.conf"):
            path = os.path.join(self.esp, name)
            found[name] = read(path) if os.path.exists(path) else None
        return found

    def leftovers(self):
        return [os.path.join(folder, name) for folder, _, names in os.walk(self.esp) for name in names
                if name.endswith(".new")]


def test_download(work):
    box = Sandbox(work, "download")
    a = box.publish("7.1.0-1")
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000)
    check("download: a system without the x11-drivers folder is not a silent stop",
          code == 0 and "Result:" in out and "No NVIDIA modules" in out, f"exit {code}\n{out}")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: the first download unpacks and passes its checks",
          code == 0 and box.staged() == a and not os.path.exists(box.project + "/staging.new"), f"exit {code}\n{out}")
    code, out = box.run("install-eac-boot")
    check("download: (that kernel is installed for the cases below)", code == 0 and box.state().get("KERNEL_RELEASE") == a, out)

    b = box.publish("7.2.0-1")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: a newer kernel moves the installed one to staging.previous",
          code == 0 and box.staged() == b and box.staged("staging.previous") == a, f"exit {code}\n{out}")
    c = box.publish("7.3.0-1")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: a second download without an installation keeps the installed kernel for going back",
          code == 0 and box.staged() == c and box.staged("staging.previous") == a and "never installed" in out,
          f"exit {code}, staging {box.staged()}, previous {box.staged('staging.previous')}\n{out}")

    d = box.publish("7.4.0-1")
    box.flag("fail_extract", "systemd-boot-cachyos-signed")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: an unpacking that breaks off leaves the files in use complete",
          code != 0 and box.staged() == c and box.staged("staging.previous") == a
          and os.path.exists(box.project + f"/staging/usr/lib/modules/{c}/vmlinuz")
          and not os.path.exists(box.project + "/staging.new"), f"exit {code}\n{out}")
    box.flag("fail_extract")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: the next run after that works", code == 0 and box.staged() == d, f"exit {code}\n{out}")

    write(box.project + "/staging.new/usr/lib/modules/9.9.9-cachyos-eac/vmlinuz", "left by a run that was killed")
    write(box.project + "/staging.new/.eac-unpacking")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: what a killed run left behind is cleared away", code == 0 and box.staged() == d
          and not os.path.exists(box.project + "/staging.new"), f"exit {code}\n{out}")
    os.makedirs(box.project + "/staging.new")
    write(box.project + "/staging.new/holiday.jpg", "not ours")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: a folder that is not the script's own is not removed",
          code != 0 and os.path.exists(box.project + "/staging.new/holiday.jpg") and "was not created by this script" in out,
          f"exit {code}\n{out}")
    shutil.rmtree(box.project + "/staging.new")

    box.publish("7.5.0-1", ca=box.new_ca("other-ca"))
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: another certificate than the expected one stops it, and the files in use stay",
          code != 0 and "fingerprint" in out and box.staged() == d, f"exit {code}\n{out}")
    box.publish("7.5.0-2", signed=False)
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: an unsigned kernel stops it, and the files in use stay",
          code != 0 and "not signed" in out and box.staged() == d, f"exit {code}\n{out}")

    write(box.root + "/var/db/pkg/x11-drivers/nvidia-drivers-550.1-r1/PF", "nvidia-drivers-550.1-r1")
    box.publish("7.6.0-1", nvidia="560.2")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: a kernel built for another NVIDIA driver stops before anything is replaced",
          code == 3 and "NOT usable yet" in out and box.staged() == d, f"exit {code}\n{out}")
    e = box.publish("7.6.0-2", nvidia="550.1")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("download: a kernel built for the installed NVIDIA driver is taken",
          code == 0 and box.staged() == e and "NVIDIA modules built for:    550.1" in out, f"exit {code}\n{out}")


def test_repositories(work):
    box = Sandbox(work, "repositories")
    newer = box.publish("7.1.0-1", v3="7.2.0-1")
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000)
    check("repositories: a newer build that only the x86-64-v3 repository lists is the one offered",
          code == 0 and "EAC kernel CachyOS offers:   " + newer in out and "x86_64_v3/cachyos-v3" in out, f"exit {code}\n{out}")
    box.calls()
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    asked = box.fetched()
    check("repositories: the kernel comes from that repository, key and boot manager from the generic one",
          code == 0 and box.staged() == newer
          and any(url.endswith("/x86_64_v3/cachyos-v3/linux-cachyos-eac-7.2.0-1-x86_64.pkg.tar.zst") for url in asked)
          and any("/x86_64/cachyos/cachyos-eac-signing-key-" in url for url in asked)
          and any("/x86_64/cachyos/systemd-boot-cachyos-signed-" in url for url in asked), f"exit {code}\n{asked}\n{out}")

    box.publish("7.3.0-1", v3="7.3.0-1")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    asked = [url for url in box.fetched() if "linux-cachyos-eac-7.3.0-1" in url]
    check("repositories: the same build in both is taken from the first one",
          code == 0 and asked == ["http://mirror.invalid/repo/x86_64/cachyos/linux-cachyos-eac-7.3.0-1-x86_64.pkg.tar.zst"],
          f"exit {code}\n{asked}")
    box.publish("7.3.0-1", v3="7.9.0-1", v3_arch="x86_64_v3")
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000)
    check("repositories: a build for newer processors only is left out, and said to be",
          code == 0 and "offers:   7.3.0-1-cachyos-eac" in out and "built for x86_64_v3 only" in out, f"exit {code}\n{out}")
    box.publish("7.3.0-1", v3="7.1.0-1")
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000)
    check("repositories: an older build in the other repository does not win",
          code == 0 and "offers:   7.3.0-1-cachyos-eac" in out, f"exit {code}\n{out}")
    box.publish("7.3.9-1", v3="7.3.10-1")
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000)
    check("repositories: versions are compared as numbers (7.3.10 is newer than 7.3.9)",
          code == 0 and "offers:   7.3.10-1-cachyos-eac" in out, f"exit {code}\n{out}")

    box.publish("7.3.0-1", v3="7.4.0-1")
    write(box.mirror + "/cachyos-v3.db", "    <html><body>404 Not Found</body></html>\n")     # how the real mirror answers
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000)
    check("repositories: an index that is really a web page is left out, and the other one still answers",
          code == 0 and "could not be read" in out and "offers:   7.3.0-1-cachyos-eac" in out, f"exit {code}\n{out}")
    check("repositories: it then says that a newer kernel may exist", "Not every repository could be read" in out, out)
    box.publish("7.3.0-1", v3="7.4.0-1")
    write(box.mirror + "/cachyos.db", "<html></html>\n")
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000)
    check("repositories: without the repository that has the key and the boot manager it stops",
          code != 0 and "was not found" in out, f"exit {code}\n{out}")
    box.flag("offline", "")
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000)
    check("repositories: with no index at all it says that it could not download one",
          code != 0 and "Could not download the package index" in out, f"exit {code}\n{out}")
    box.flag("offline")

    write(box.root + "/var/db/pkg/x11-drivers/nvidia-drivers-550.1/PF", "nvidia-drivers-550.1")
    before = box.staged()
    box.publish("7.3.0-1", nvidia="550.1", v3="7.4.0-1")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("repositories: a newer kernel whose NVIDIA modules are not listed yet is not taken by halves",
          code != 0 and "mid-update" in out and box.staged() == before, f"exit {code}\n{out}")
    newer = box.publish("7.3.0-1", nvidia="550.1", v3="7.4.0-1", v3_nvidia="550.1")
    box.calls()
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    asked = box.fetched()
    check("repositories: kernel and NVIDIA modules then come from the same newer build",
          code == 0 and box.staged() == newer
          and any(url.endswith("/x86_64_v3/cachyos-v3/linux-cachyos-eac-nvidia-open-7.4.0-1-x86_64.pkg.tar.zst") for url in asked),
          f"exit {code}\n{asked}\n{out}")
    box.publish("7.3.0-1", nvidia="550.1", v3="7.5.0-1", v3_nvidia="560.2")
    code, out = box.run("fetch-cachyos-eac", uid=1000)
    check("repositories: a newer build for another NVIDIA driver stops before anything is replaced",
          code == 3 and "NOT usable yet" in out and box.staged() == newer, f"exit {code}\n{out}")

    box.calls()
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000, EAC_MIRROR="http://mirror.invalid/repo/x86_64/cachyos/")
    check("repositories: EAC_MIRROR in its earlier form, naming the generic repository, still works",
          code == 0 and "http://mirror.invalid/repo/x86_64/cachyos/cachyos.db" in box.fetched(), f"exit {code}\n{out}")
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000, EAC_REPOS="x86_64/cachyos")
    check("repositories: EAC_REPOS limits which ones are read",
          code == 0 and "offers:   7.3.0-1-cachyos-eac" in out and not any("cachyos-v3" in url for url in box.fetched()),
          f"exit {code}\n{out}")
    code, out = box.run("fetch-cachyos-eac", "--list", uid=1000, EAC_REPOS="x86_64/cachyos ../../etc")
    check("repositories: a repository name that is not one is refused", code != 0 and "Unexpected repository name" in out,
          f"exit {code}\n{out}")


def test_install(work):
    box = Sandbox(work, "install")
    a = box.publish("7.1.0-1")
    box.run("fetch-cachyos-eac", uid=1000)
    code, out = box.run("install-eac-boot")
    first = box.boot_files()
    check("install: a first installation puts the four boot files in place",
          code == 0 and all(first.values()) and box.leftovers() == [], f"exit {code}\n{out}")
    check("install: it records the kernel and the partition",
          box.state().get("KERNEL_RELEASE") == a and box.state().get("ESP_PARTUUID") == OUR_PART, str(box.state()))
    created = [line for line in box.calls() if "--create-only" in line]
    check("install: it creates one firmware entry, outside the boot order",
          len(created) == 1 and "--bootorder" not in " ".join(created), str(created))
    code, out = box.run("install-eac-boot")
    check("install: a second run finds its own entry and creates no other",
          code == 0 and not [line for line in box.calls() if "--create-only" in line], out)
    again = box.boot_files()
    check("install: a second run of the same kernel leaves a working set",
          again["EFI/cachyos-eac/vmlinuz"] == first["EFI/cachyos-eac/vmlinuz"] and all(again.values()))

    b = box.publish("7.2.0-1")
    box.run("fetch-cachyos-eac", uid=1000)
    before = box.boot_files()
    code, out = box.run("install-eac-boot", "--dry-run", uid=1000)
    check("install: a dry run changes nothing", code == 0 and box.boot_files() == before and box.state().get("KERNEL_RELEASE") == a, out)
    check("install: a dry run does not suggest removing the modules of the installed kernel",
          "sudo rm -rf" not in out and "Leave them where they are" in out and a in out, out)

    for broken, flag in (("initrd.new", "fail_install"), ("gentoo-eac.conf.new", None), ("vmlinuz.new", "corrupt_install")):
        if flag:
            box.flag(flag, broken)
        else:                                   # the boot entry cannot be written: its place is taken by a folder
            os.makedirs(os.path.join(box.esp, "loader/entries", broken))
        code, out = box.run("install-eac-boot")
        check(f"install: an update that fails at {broken} leaves the old boot files whole and together",
              code != 0 and box.boot_files() == before and box.state().get("KERNEL_RELEASE") == a,
              f"exit {code}\n{out[-600:]}")
        if flag:
            check(f"install: after failing at {broken}, no half-written file stays on the partition",
                  box.leftovers() == [], str(box.leftovers()))
            box.flag(flag)
        else:
            os.rmdir(os.path.join(box.esp, "loader/entries", broken))
    box.flag("dracut_uki", "")
    code, out = box.run("install-eac-boot")
    check("install: a unified kernel image in place of the initramfs stops it before the partition is touched",
          code != 0 and box.boot_files() == before, f"exit {code}\n{out[-400:]}")
    box.flag("dracut_uki")

    # The one moment that is not covered: the renames themselves.
    box.flag("fail_mv", "cachyos-eac/vmlinuz")
    code, out = box.run("install-eac-boot")
    check("install: stopped between the renames, it says that the set may be mixed and how to put it right",
          code != 0 and "mixed set" in out and "Run this script again" in out, f"exit {code}\n{out[-500:]}")
    code, report = box.run("eac-check")
    check("install: eac-check then tells that the boot files do not belong together",
          "[FAIL] The initramfs on the EFI partition is not the one built for the installed EAC kernel" in report, report[-900:])
    box.flag("fail_mv")

    code, out = box.run("install-eac-boot")
    after = box.boot_files()
    check("install: the update then goes through, and kernel, initramfs and entry are the new ones",
          code == 0 and b.encode() in after["EFI/cachyos-eac/vmlinuz"] and b.encode() in after["EFI/cachyos-eac/initrd"]
          and b[:-len("-cachyos-eac")].encode() in after["loader/entries/gentoo-eac.conf"]
          and box.state().get("KERNEL_RELEASE") == b and box.leftovers() == [], f"exit {code}\n{out[-600:]}")
    check("install: after the real installation it names the modules that are left over",
          f"rm -rf {box.root}/usr/lib/modules/{a}" in out, out[-600:])
    code, out = box.run("install-eac-boot", EAC_STAGING=box.project + "/staging.previous")
    check("install: going back installs the kept kernel again",
          code == 0 and box.state().get("KERNEL_RELEASE") == a and a.encode() in box.boot_files()["EFI/cachyos-eac/initrd"],
          f"exit {code}\n{out[-400:]}")


def test_partitions(work):
    entry_line = "Boot%s* Gentoo EAC\tHD(1,GPT,%s,0x800,0x200000)/" + LOADER + "\n"
    box = Sandbox(work, "partitions")
    box.publish("7.1.0-1")
    box.run("fetch-cachyos-eac", uid=1000)
    with open(box.fix + "/efibootmgr", "a") as handle:
        handle.write(entry_line % ("0007", OTHER_PART))         # the same file name on another partition
    code, out = box.run("install-eac-boot")
    listing = read(box.fix + "/efibootmgr").decode()
    check("partitions: an entry for the same file on another partition is not taken for ours",
          code == 0 and len([line for line in box.calls() if "--create-only" in line]) == 1 and OUR_PART in listing,
          f"exit {code}\n{out[-500:]}")
    ours = re.search(r"^Boot([0-9A-F]{4}).*" + OUR_PART, listing, re.M).group(1)
    code, out = box.run("eac-entry", "show", uid=1000)
    check("partitions: eac-entry names the entry of this installation's partition",
          code == 0 and f"Gentoo EAC is Boot{ours}" in out and ours != "0007", out)
    code, out = box.run("eac-entry", "reboot", "--dry-run", uid=1000)
    check("partitions: a restart would select that entry", f"--bootnext {ours}" in out and "0007" not in out, out)
    code, out = box.run("eac-check")
    check("partitions: eac-check finds the entry", f"boot entry for the EAC boot manager (Boot{ours})" in out, out)

    write(box.fix + "/efibootmgr", "BootOrder: 0001\n" + entry_line % ("0007", OTHER_PART))
    code, out = box.run("eac-entry", "show", uid=1000)
    check("partitions: with an entry on another partition only, eac-entry refuses and says why",
          code != 0 and "another partition" in out, f"exit {code}\n{out}")
    code, out = box.run("eac-check")
    check("partitions: eac-check reports that as a failure", "[FAIL] The firmware's entry for the EAC boot manager is for another partition" in out, out)

    # An installation recorded before partitions were noted, and a partition without an ID.
    state = box.root + "/var/lib/eac-gentoo/state"
    write(state, "".join(line + "\n" for line in read(state).decode().splitlines() if not line.startswith("ESP_PARTUUID=")))
    box.flag("partuuid", "")
    write(box.fix + "/efibootmgr", "BootOrder: 0001\n" + entry_line % ("0003", OUR_PART) + entry_line % ("0007", OTHER_PART))
    code, out = box.run("eac-entry", "show", uid=1000)
    check("partitions: where the partition cannot be told, two candidates are not guessed between",
          code != 0 and "EAC_ENTRY=" in out, f"exit {code}\n{out}")
    code, out = box.run("eac-entry", "show", uid=1000, EAC_ENTRY="0003")
    check("partitions: naming the entry settles it", code == 0 and "Gentoo EAC is Boot0003" in out, out)


def test_check(work):
    box = Sandbox(work, "check")
    krel = box.publish("7.1.0-1")
    box.run("fetch-cachyos-eac", uid=1000)
    box.run("install-eac-boot")
    listening = "0000000000000000: 00000002 00000000 00010000 0005 01 12345 @easyanticheat_eos\n"
    write(box.root + "/proc/net/unix", "Num RefCount Protocol Flags Type St Inode Path\n" + listening)
    write(box.root + "/usr/local/bin/easyanticheat_eos", "#!/bin/sh\n")
    os.chmod(box.root + "/usr/local/bin/easyanticheat_eos", 0o755)

    def section(out, title):
        match = re.search(r"^" + re.escape(title) + r"\n(.*?)(?=\n\n|\Z)", out, re.M | re.S)
        return match.group(1) if match else ""

    code, out = box.run("eac-check")
    files = section(out, "Installed files")
    check("check: a complete installation has no failure under Installed files",
          "[FAIL]" not in files and "[SKIP]" not in files and files.count("[ OK ]") >= 7, files)
    check("check: it confirms kernel, initramfs and entry belong together",
          all(text in files for text in ("The kernel on the EFI partition is the installed EAC kernel",
                                         "The initramfs is the one built for the installed EAC kernel",
                                         "The boot entry names files that are there")), files)
    check("check: a listening socket of that name is found", "[ OK ] The Easy Anti-Cheat socket" in out, out[-300:])

    code, out = box.run("eac-check", uid=1000)
    check("check: without root and with a readable partition the boot files are still judged",
          "The boot manager" in section(out, "Installed files"), section(out, "Installed files"))
    os.chmod(box.esp, 0o000)
    try:
        code, out = box.run("eac-check", uid=1000)
        check("check: without root and an unreadable partition they are skipped, not passed",
              "[SKIP] The boot files" in section(out, "Installed files"), section(out, "Installed files"))
    finally:
        os.chmod(box.esp, 0o755)

    saved = box.boot_files()
    for name, expected in (("EFI/cachyos-eac/initrd", "[FAIL] The initramfs is missing or empty"),
                           ("loader/entries/gentoo-eac.conf", "[FAIL] The boot entry is missing"),
                           ("EFI/cachyos-eac/systemd-bootx64.efi", "[FAIL] The boot manager is missing"),
                           ("EFI/cachyos-eac/vmlinuz", "[FAIL] The kernel is missing")):
        os.remove(os.path.join(box.esp, name))
        code, out = box.run("eac-check")
        check(f"check: a missing {os.path.basename(name)} is a failure with the repair named",
              code != 0 and expected in out and "Repair: sudo ./install-eac-boot" in section(out, "Installed files"),
              section(out, "Installed files"))
        write(os.path.join(box.esp, name), saved[name])

    write(box.esp + "/EFI/cachyos-eac/initrd", "initramfs of some other kernel")
    code, out = box.run("eac-check")
    check("check: an initramfs that belongs to another kernel is noticed",
          "[FAIL] The initramfs on the EFI partition is not the one built for the installed EAC kernel" in out,
          section(out, "Installed files"))
    write(box.esp + "/EFI/cachyos-eac/initrd", "MZ a unified kernel image")
    code, out = box.run("eac-check")
    check("check: a unified kernel image in place of the initramfs is noticed", "is an EFI program" in out,
          section(out, "Installed files"))
    write(box.esp + "/EFI/cachyos-eac/initrd", saved["EFI/cachyos-eac/initrd"])
    write(box.esp + "/EFI/cachyos-eac/vmlinuz", "SIGNED kernel of another version")
    code, out = box.run("eac-check")
    check("check: a kernel that is not the installed one is noticed",
          "[FAIL] The kernel on the EFI partition is not the installed EAC kernel" in out, section(out, "Installed files"))
    write(box.esp + "/EFI/cachyos-eac/vmlinuz", saved["EFI/cachyos-eac/vmlinuz"])
    entry = saved["loader/entries/gentoo-eac.conf"].decode()
    write(box.esp + "/loader/entries/gentoo-eac.conf", entry.replace("module.sig_enforce=1", ""))
    code, out = box.run("eac-check")
    check("check: a boot entry without one of the EAC options is noticed",
          "[FAIL] The boot entry cannot be used: option module.sig_enforce=1 is missing" in out, section(out, "Installed files"))
    write(box.esp + "/loader/entries/gentoo-eac.conf", saved["loader/entries/gentoo-eac.conf"])
    shutil.rmtree(box.root + f"/usr/lib/modules/{krel}")
    code, out = box.run("eac-check")
    check("check: missing modules are a failure", "[FAIL] The modules of the EAC kernel are missing" in out,
          section(out, "Installed files"))

    connected = "0000000000000000: 00000003 00000000 00000000 0005 03 12346 @easyanticheat_eos\n"
    similar = "0000000000000000: 00000002 00000000 00010000 0005 01 12347 @easyanticheat_eos_other\n"
    write(box.root + "/proc/net/unix", "Num RefCount Protocol Flags Type St Inode Path\n" + connected + similar)
    code, out = box.run("eac-check")
    check("check: a connected socket and a similar name do not count as the listening socket",
          "[FAIL] Nothing is listening on @easyanticheat_eos" in out, out[-300:])


def test_syntax():
    for script in ("fetch-cachyos-eac", "install-eac-boot", "eac-check", "eac-entry"):
        done = subprocess.run(["bash", "-n", os.path.join(SCRIPTS, script)], capture_output=True, text=True)
        check(f"shell syntax: {script}", done.returncode == 0, done.stderr)


def main():
    if os.geteuid() == 0:
        sys.exit("Run the self-test as a normal user, not as root.")
    with tempfile.TemporaryDirectory(prefix="eac-boot-selftest-") as work:
        for test in (test_download, test_repositories, test_install, test_partitions, test_check):
            test(work)
        os.chmod(work, 0o755)
    test_syntax()
    failed = [name for name, ok in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
