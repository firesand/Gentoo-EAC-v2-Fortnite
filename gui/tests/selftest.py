#!/usr/bin/python3 -I
"""Self-test for eac-gui.  Run as a normal user:

    ./tests/selftest.py

The window is opened without a screen (Qt's "offscreen" platform) against
stand-ins for the four scripts and for pkexec, kept in a folder made for the
test.  Nothing on the system is read as input or changed, no password prompt
appears and nothing is downloaded.  It runs once with each of PyQt6 and PySide6
that is installed.  It shows that the window draws the right conclusion from
what the scripts report and starts the right command.  It cannot show what the
real scripts, the real password prompt or a real desktop do.
"""
import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
GUI = os.path.join(os.path.dirname(HERE), "eac-gui")

FETCH = r'''#!/bin/bash
here=$(cd "$(dirname "$0")" && pwd); ctl=$here/ctl; staging=$here/staging
offered=$(cat "$ctl/offered"); needed=$(cat "$ctl/needed"); gentoo=${EAC_NVIDIA_VERSION:-$(cat "$ctl/gentoo")}
installed=$(sed -n 's/^KERNEL_RELEASE=//p' "$ctl/state" 2>/dev/null)
echo; echo "==> Reading CachyOS's package index"
if [ -e "$ctl/offline" ]; then echo "Error: Could not download the package index from https://mirror.invalid/repo." >&2; exit 1; fi
printf '    %-34s %-12s %6d MB\n' linux-cachyos-eac "$offered" 152
echo "    Total download: 161 MB"
echo; echo "==> Compared with this system"
echo "    EAC kernel installed here:   ${installed:-none}"
echo "    EAC kernel CachyOS offers:   $offered-cachyos-eac"
echo "    NVIDIA driver it is built for: $needed"
echo "    NVIDIA driver on Gentoo:       $gentoo"
if [ "$needed" != "$gentoo" ]; then echo "    Result: NOT usable yet. Gentoo needs x11-drivers/nvidia-drivers-$needed first"
elif [ "$installed" = "$offered-cachyos-eac" ]; then echo "    Result: you already have this kernel. Nothing to update."
else echo "    Result: this kernel fits this system and can be installed."; fi
if [ -e "$ctl/partial" ]; then echo "    Not every repository could be read, so CachyOS may offer a newer kernel than is shown here."; fi
if [ "${1:-}" = --list ]; then echo "    Nothing was downloaded (--list)."; exit 0; fi
if [ "$needed" != "$gentoo" ]; then echo "Stopped before downloading." >&2; exit 3; fi
echo; echo "==> Downloading and checking the packages"
if [ -e "$ctl/slow" ]; then sleep 300; fi
for pct in 0.0 40.2 100.0; do printf '\r%-40s %5s%%' "####################" "$pct" >&2; sleep 0.05; done; echo >&2
if [ -f "$staging/EAC-STAGING-INFO" ] && ! grep -q "^KERNEL_RELEASE=$offered-" "$staging/EAC-STAGING-INFO"; then
    rm -rf "$staging.previous"; mv "$staging" "$staging.previous"
fi
rm -rf "$staging"; mkdir -p "$staging"
printf 'KERNEL_RELEASE=%s-cachyos-eac\nPACKAGE_VERSION=%s\nNVIDIA_VERSION=%s\nFETCHED=2026-12-12\n' "$offered" "$offered" "$needed" > "$staging/EAC-STAGING-INFO"
echo; echo "==> Done. The files are ready in $staging."
'''
INSTALL = r'''#!/bin/bash
here=$(cd "$(dirname "$0")" && pwd); ctl=$here/ctl; staging=${EAC_STAGING:-$here/staging}
echo; echo "==> Checking the unpacked files"
[ -f "$staging/EAC-STAGING-INFO" ] || { echo "Error: $staging is not ready." >&2; exit 1; }
krel=$(sed -n 's/^KERNEL_RELEASE=//p' "$staging/EAC-STAGING-INFO"); nv=$(sed -n 's/^NVIDIA_VERSION=//p' "$staging/EAC-STAGING-INFO")
if [ "${1:-}" = --dry-run ]; then echo; echo "==> Dry run finished. Nothing was changed."; exit 0; fi
if [ "${FAKE_ROOT:-0}" != 1 ]; then echo "Error: Run this with sudo." >&2; exit 1; fi
echo "dracut[E]: i18n_vars not set!" >&2
if [ -e "$ctl/install_slow" ]; then sleep 1.5; fi
if [ -e "$ctl/install_fail" ]; then echo "Error: /boot/efi has only 120 MB free; 390 MB are needed." >&2; exit 1; fi
printf 'KERNEL_RELEASE=%s\nNVIDIA_VERSION=%s\nINSTALLED=2026-12-12\nESP=/boot/efi\n' "$krel" "$nv" > "$ctl/state"
echo; echo "==> Done"
'''
ENTRY = r'''#!/bin/bash
here=$(cd "$(dirname "$0")" && pwd); ctl=$here/ctl
case "${1:-show}" in
    show) if [ -e "$ctl/no_entry" ]; then echo "Error: There is no Gentoo EAC boot entry yet. Run install-eac-boot first." >&2; exit 1; fi
          cat "$ctl/entry" ;;
    reboot) [ "${FAKE_ROOT:-0}" = 1 ] || { echo "Error: Run this with sudo." >&2; exit 1; }
            echo "+ efibootmgr --quiet --bootnext 0000"; : > "$ctl/rebooted" ;;
esac
'''
CHECK = r'''#!/bin/bash
here=$(cd "$(dirname "$0")" && pwd); ctl=$here/ctl
name=report; if [ "${FAKE_ROOT:-0}" = 1 ]; then name=report-root; fi
cat "$ctl/$name"; if grep -q '^\[FAIL\]' "$ctl/$name"; then exit 1; fi
'''
PKEXEC = r'''#!/bin/bash
here=$(cd "$(dirname "$0")" && pwd); ctl=$here/ctl
printf '%s\n' "$*" >> "$ctl/pkexec.log"
case "$(cat "$ctl/pkexec" 2>/dev/null)" in
    dismiss) echo "Error executing command as another user: Request dismissed" >&2; exit 126 ;;
    deny)    echo "Error executing command as another user: Not authorized" >&2; exit 127 ;;
esac
exec env -i PATH=/usr/bin:/bin FAKE_ROOT=1 "$@"
'''


def report(eac=True, root=False, running="7.3.7-2-cachyos-eac", installed="7.3.7-2-cachyos-eac", problem=None):
    """What eac-check prints, in the words it uses."""
    out = ["", "Firmware", "[ OK ] Secure Boot is enabled", "[ OK ] TPM 2.0 found", "", "Kernel"]
    if eac:
        out += ["[ OK ] Running CachyOS's EAC kernel (%s)" % running, "[ OK ] Lockdown is in integrity mode"]
    else:
        out += ["[FAIL] Running %s, not the EAC kernel" % running,
                '       Start the "Gentoo EAC" firmware entry. The checks below describe the kernel that is running now.',
                "[FAIL] Lockdown is not in integrity mode ([none] integrity confidentiality)"]
    out += ["", "Boot chain"]
    if root:
        out += ["[ OK ] The CachyOS EAC CA is enrolled in the firmware",
                "[ OK ] This boot was verified by the CachyOS EAC CA" if eac
                else "[FAIL] This boot was not verified by the CachyOS EAC CA"]
    else:
        out += ["[SKIP] Whether the CachyOS EAC CA is enrolled in the firmware (needs sudo)",
                "[SKIP] Which certificate verified this boot (needs sudo)"]
    out += ["", "Installed files"]
    if problem == "modules":
        out += ["[FAIL] The modules of the EAC kernel are missing (/usr/lib/modules/%s)" % installed,
                "       Something removed them, for example a kernel clean-up. Repair: sudo ./install-eac-boot"]
    else:
        out += ["[ OK ] The modules of the EAC kernel are in place (%s)" % installed]
    if not root:
        out += ["[SKIP] The boot files on /boot/efi (needs sudo)"]
    elif problem == "boot manager":
        out += ["[FAIL] The boot manager is missing (/boot/efi/EFI/cachyos-eac/systemd-bootx64.efi)",
                "       Repair: sudo ./install-eac-boot", "[ OK ] The kernel is signed by CachyOS"]
    elif problem == "no sbverify":
        out += ["[ OK ] The boot manager is there", "[ OK ] The kernel is there",
                "[SKIP] Signatures of the boot files (install app-crypt/sbsigntools)"]
    else:
        out += ["[ OK ] The boot manager is signed by CachyOS", "[ OK ] The kernel is signed by CachyOS",
                "[ OK ] The initramfs is the one built for the installed EAC kernel"]
    out += ["[ OK ] The firmware has a boot entry for the EAC boot manager (Boot0000)", "",
            "Easy Anti-Cheat service", "[ OK ] The Easy Anti-Cheat socket @easyanticheat_eos is listening", ""]
    return "\n".join(out) + "\n"


def run_with(toolkit, work):
    """The whole test with one toolkit.  Returns (passed, failed names)."""
    stubs, ctl = os.path.join(work, "eac-boot"), os.path.join(work, "eac-boot", "ctl")
    os.makedirs(ctl)
    for name, text in (("fetch-cachyos-eac", FETCH), ("install-eac-boot", INSTALL), ("eac-entry", ENTRY),
                       ("eac-check", CHECK), ("fake-pkexec", PKEXEC)):
        with open(os.path.join(stubs, name), "w") as handle:
            handle.write(text)
        os.chmod(os.path.join(stubs, name), 0o755)
    os.environ.update({"QT_QPA_PLATFORM": "offscreen", "EAC_GUI_SCRIPTS": stubs, "EAC_GUI_STATE": os.path.join(ctl, "state"),
                       "EAC_GUI_ROOT_HELPER": os.path.join(stubs, "fake-pkexec"), "XDG_STATE_HOME": os.path.join(work, "state")})
    for name in ("EAC_ESP", "EAC_LABEL", "EAC_CMDLINE_BASE", "EAC_STAGING"):
        os.environ.pop(name, None)
    sys.dont_write_bytecode = True
    sys.modules["PySide6" if toolkit == "PyQt6" else "PyQt6"] = None        # the other one is not to be used
    loader = importlib.machinery.SourceFileLoader("eac_gui", GUI)
    gui = importlib.util.module_from_spec(importlib.util.spec_from_loader("eac_gui", loader))
    loader.exec_module(gui)
    QtGui, QtWidgets = gui.QtGui, gui.QtWidgets
    used = gui.QtCore.__name__.split(".")[0]
    app = QtWidgets.QApplication(["selftest"])
    asked, opened, failed, passed = [], [], [], [0]
    yes = QtWidgets.QMessageBox.StandardButton.Yes
    QtWidgets.QMessageBox.question = staticmethod(lambda *a, **k: (asked.append(a[2]), yes)[1])
    QtWidgets.QMessageBox.information = staticmethod(lambda *a, **k: asked.append(a[2]))
    QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: (os.environ["WHATIF"], True))
    QtGui.QDesktopServices.openUrl = staticmethod(lambda url: opened.append(url.toLocalFile()) or True)

    def check(name, condition, detail=""):
        print(("PASS  " if condition else "FAIL  ") + f"[{used}] {name}" + (f"   [{detail}]" if detail and not condition else ""))
        if condition:
            passed[0] += 1
        else:
            failed.append(name)

    def put(name, text=""):
        with open(os.path.join(ctl, name), "w") as handle:
            handle.write(text)

    def take(name):
        if os.path.exists(os.path.join(ctl, name)):
            os.remove(os.path.join(ctl, name))

    def reset(installed="7.3.7-2", staged="7.3.7-2", offered="7.3.7-3", needed="620.85.02", gentoo="620.85.02",
              running="7.3.7-2-cachyos-eac", previous=None, problem=None, root_problem=None, order="0001,0000"):
        for path in (ctl, os.path.join(stubs, "staging"), os.path.join(stubs, "staging.previous")):
            shutil.rmtree(path, ignore_errors=True)
        os.makedirs(ctl)
        eac = running.endswith("-cachyos-eac")
        release = (installed or "none") + "-cachyos-eac"
        put("offered", offered), put("needed", needed), put("gentoo", gentoo)
        put("report", report(eac, False, running, release, problem))
        put("report-root", report(eac, True, running, release, root_problem or problem))
        put("entry", "Gentoo EAC is Boot0000\nBoot order: %s\nIt is in the boot order.\n" % order)
        if installed:
            put("state", "KERNEL_RELEASE=%s\nNVIDIA_VERSION=620.85.02\nINSTALLED=2026-12-04\nESP=/boot/efi\n" % release)
        for folder, version in (("staging", staged), ("staging.previous", previous)):
            if version:
                os.makedirs(os.path.join(stubs, folder))
                with open(os.path.join(stubs, folder, "EAC-STAGING-INFO"), "w") as handle:
                    handle.write("KERNEL_RELEASE=%s-cachyos-eac\nPACKAGE_VERSION=%s\nNVIDIA_VERSION=620.85.02\n"
                                 "FETCHED=2026-12-04\n" % (version, version))
        gui.running_kernel = lambda: running
        gui.gentoo_nvidia = lambda: gentoo
        gui.nvidia_hold = lambda: "/etc/portage/package.mask/eac-nvidia"
        gui.free_megabytes = lambda path: 812
        asked.clear()

    def settle(window, timeout=30):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            app.processEvents()
            if window.task is None and not window.queue:
                app.processEvents()
                return
            time.sleep(0.01)
        raise SystemExit("selftest: timed out waiting for " + (window.task.title if window.task else "the window"))

    def pump(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    def opened_window():
        window = gui.Window()
        window.show()
        settle(window)
        return window

    def title(window):
        return window.banner_title.text()

    def bold(window):
        return [key for key, button in window.buttons.items() if button.font().bold()]

    def pkexec_log():
        path = os.path.join(ctl, "pkexec.log")
        if not os.path.exists(path):
            return []
        with open(path) as handle:
            return handle.read().splitlines()

    # ------------------------------------------------------------- an update, start to finish
    reset()
    w = opened_window()
    check("an offered kernel that fits is announced", title(w) == "Update available: 7.3.7-3", title(w))
    check("download is the step in bold", bold(w) == ["download"], str(bold(w)))
    check("the skipped checks are counted and explained", "3 skipped" in w.checks_title.text(), w.checks_title.text())
    check("opening the window asks for no password", pkexec_log() == [])
    w.buttons["download"].click()
    pump(0.15)
    check("buttons are off while a command runs", not any(button.isEnabled() for button in w.buttons.values()))
    settle(w)
    text = w.output.toPlainText()
    check("after the download the installation is next", title(w) == "Ready to install: 7.3.7-3" and bold(w) == ["install"], title(w))
    check("the progress line is rewritten, not repeated", text.count("%") == 1 and "100.0%" in text, str(text.count("%")))
    check("the kernel that was in use is offered for going back", w.act_back.isEnabled() and "7.3.7-2" in w.act_back.text(), w.act_back.text())
    put("pkexec", "dismiss")
    w.buttons["install"].click(); settle(w)
    check("a closed password prompt means nothing was done", title(w) == "Nothing was done", title(w))
    put("pkexec", "deny")
    w.buttons["install"].click(); settle(w)
    check("a refused password is reported as such", title(w) == "Not allowed", title(w))
    put("pkexec", "ok"); put("install_fail")
    w.buttons["install"].click(); settle(w)
    check("a failed installation is reported with its reason",
          title(w) == "The installation did not finish" and "only 120 MB free" in w.banner_detail.text(), w.banner_detail.text())
    take("install_fail"); take("pkexec.log")
    w.buttons["install"].click(); settle(w)
    check("after the installation a restart is next", title(w) == "Restart to use the new kernel" and bold(w) == ["reboot"], title(w))
    check("the password prompt is given the script itself", pkexec_log() == [os.path.join(stubs, "install-eac-boot")], str(pkexec_log()))
    check("what the script writes to its error output is shown too", "i18n_vars not set" in w.output.toPlainText())
    put("install_slow")
    w.buttons["install"].click(); pump(0.4)
    check("the window does not close while a root command runs", w.close() is False and w.isVisible())
    settle(w); take("install_slow")
    w.buttons["reboot"].click(); settle(w)
    check("restart asks first and then runs eac-entry reboot",
          any("Restart the computer" in q for q in asked) and os.path.exists(os.path.join(ctl, "rebooted"))
          and pkexec_log()[-1] == os.path.join(stubs, "eac-entry") + " reboot", str(pkexec_log()[-1:]))
    w.act_back.trigger(); settle(w)
    wanted = "/usr/bin/env EAC_STAGING=%s %s" % (os.path.join(stubs, "staging.previous"), os.path.join(stubs, "install-eac-boot"))
    check("going back hands the folder across the password prompt", pkexec_log()[-1] == wanted, str(pkexec_log()[-1:]))
    w.close()

    # ------------------------------------------------------------------- what the state means
    reset(needed="625.10.03")
    w = opened_window()
    check("a kernel for another NVIDIA driver has to wait",
          title(w).startswith("Wait with this update") and not w.buttons["download"].isEnabled() and bold(w) == [], title(w))
    w.close()
    reset(needed="625.10.03", gentoo="625.10.03")
    w = opened_window()
    check("a raised driver on Gentoo is flagged, with the way out",
          title(w) == "The Fortnite boot no longer matches your NVIDIA driver" and bold(w) == ["download"]
          and not w.buttons["install"].isEnabled(), title(w))
    w.close()
    reset(); put("offline")
    w = opened_window()
    check("without a connection it says what is installed and why it could not ask",
          title(w) == "Installed: 7.3.7-2" and "Could not download the package index" in w.banner_detail.text(), w.banner_detail.text())
    w.close()
    reset(installed=None, staged=None); put("no_entry")
    w = opened_window()
    check("nothing set up: it says so and offers neither install nor restart",
          title(w) == "Not set up yet" and not w.buttons["install"].isEnabled() and not w.buttons["reboot"].isEnabled(), title(w))
    w.close()

    reset(offered="7.3.7-2", running="7.3.7-cachyos-dist")
    w = opened_window()
    check("normal boot, up to date: restart is offered", title(w) == "Up to date" and bold(w) == ["reboot"], title(w))
    check("it says that the boot files were not looked at without the password",
          "were not looked at" in w.banner_detail.text(), w.banner_detail.text())
    check("failures that describe the running boot are explained", "say nothing about the Fortnite boot" in w.checks_view.toPlainText())
    w.close()
    reset(offered="7.3.7-2", running="7.3.7-cachyos-dist", root_problem="boot manager")
    w = opened_window()
    w.buttons["fullcheck"].click(); settle(w)
    check("a missing boot manager means repair, not restart",
          title(w) == "Repair needed" and "boot manager is missing" in w.banner_detail.text() and bold(w) == ["install"],
          f"{title(w)} / {bold(w)}")
    w.close()
    reset(offered="7.3.7-2", problem="modules")
    w = opened_window()
    check("missing modules mean repair", title(w) == "Repair needed" and bold(w) == ["install"], title(w))
    w.close()
    reset(offered="7.3.7-2", running="7.3.7-cachyos-dist"); put("partial")
    w = opened_window()
    check("a repository that could not be read is mentioned, and the kernel is not called the newest",
          "could not be read" in w.banner_detail.text() and "is the one CachyOS offers" not in w.banner_detail.text(),
          w.banner_detail.text())
    w.close()

    reset(offered="7.3.7-2")
    w = opened_window()
    check("Fortnite boot, up to date: the full check is suggested",
          title(w) == "Up to date, and in the Fortnite boot" and bold(w) == ["fullcheck"], title(w))
    w.buttons["fullcheck"].click(); settle(w)
    check("after a full check without failures or gaps it is ready",
          title(w) == "Up to date and ready to play" and "full report" in w.checks_title.text(), title(w))
    os.environ["WHATIF"] = "625.10.03"
    w.act_whatif.trigger(); settle(w)
    check("the driver question answers without changing what is offered",
          title(w) == "NVIDIA 625.10.03 would not fit" and w.offer["nvidia_needed"] == "620.85.02", title(w))
    check("the driver question shows the setting in the command line", "EAC_NVIDIA_VERSION=625.10.03" in w.output.toPlainText())
    take("pkexec.log")
    w.act_preview.trigger(); settle(w)
    check("the preview runs without the password", "Dry run finished" in w.output.toPlainText() and pkexec_log() == [])
    put("report", report(True, False, problem="modules"))
    w.act_refresh.trigger(); settle(w)
    check("reading the state again picks up a change", title(w) == "Repair needed", title(w))
    [action for action in w.more.menu().actions() if "logs" in action.text()][0].trigger()
    check("the log folder is the one in the user's state folder", opened == [os.path.join(work, "state", "eac-gui")], str(opened))
    w.close()
    reset(offered="7.3.7-2", root_problem="no sbverify")
    w = opened_window()
    w.buttons["fullcheck"].click(); settle(w)
    check("a full check that had to skip something is not called ready",
          title(w) == "Up to date, but 1 check(s) could not be run" and "sbsigntools" in w.banner_detail.text(),
          f"{title(w)} / {w.banner_detail.text()}")
    w.close()
    reset(offered="7.3.7-2"); put("report", "")
    w = opened_window()
    check("an empty report is not taken for passed checks", title(w) == "The checks gave no report", title(w))
    w.close()

    reset(); put("slow")
    w = opened_window()
    w.buttons["download"].click(); pump(0.6)
    running = subprocess.run(["pgrep", "-f", "^sleep 300$"], capture_output=True, text=True).stdout.split()
    w.stop.click(); settle(w)
    left = [pid for pid in subprocess.run(["pgrep", "-f", "^sleep 300$"], capture_output=True, text=True).stdout.split()
            if pid in running]
    check("stopping a download ends the script and what it started", bool(running) and not left and title(w) == "Download stopped",
          f"{running} -> {left}, {title(w)}")
    w.close()
    return passed[0], failed


def main():
    if os.geteuid() == 0:
        sys.exit("Run the self-test as a normal user, not as root.")
    if len(sys.argv) == 3 and sys.argv[1] == "--toolkit":
        with tempfile.TemporaryDirectory(prefix="eac-gui-selftest-") as work:
            passed, failed = run_with(sys.argv[2], work)
        print(f"{sys.argv[2]}: {passed} of {passed + len(failed)} checks passed.")
        return 1 if failed else 0
    toolkits = [name for name in ("PyQt6", "PySide6") if importlib.util.find_spec(name)]
    if not toolkits:
        sys.exit("Neither PyQt6 nor PySide6 is installed.")
    codes = [subprocess.run([sys.executable, os.path.abspath(__file__), "--toolkit", name]).returncode for name in toolkits]
    print("\n" + ("All checks passed with " if not any(codes) else "There were failures with ")
          + " and ".join(toolkits) + ".")
    return 1 if any(codes) else 0


if __name__ == "__main__":
    sys.exit(main())
