# eac-gui

An optional window for keeping the Fortnite boot up to date.

It shows which EAC kernel is running, installed, downloaded and offered by CachyOS, whether each of them matches the NVIDIA driver on Gentoo, and what `eac-check` reports. A line at the top says which step comes next, or why an update has to wait. The buttons start the scripts in `../eac-boot`.

It does nothing that those scripts do not do, and every step still works in a terminal. It also sets nothing up: Epic's service and the Secure Boot keys are steps 1 to 6 of `../README.md`, and this window is for the time after them. Its text is in English.

![The window in the Fortnite boot, with everything up to date](screenshots/up-to-date.png)

*The tested machine on 2026-12-08, after its update to 7.3.7-3.*

## What it needs

- A finished setup from `../README.md`, and this folder left where it is, next to `eac-boot`.
- `dev-python/pyqt6` or `dev-python/pyside`, with the `gui` and `widgets` USE flags.
- For the steps that ask for a password: `sys-auth/polkit` and a running polkit agent. KDE Plasma and GNOME start one with the session.

## Starting it

```bash
./gui/eac-gui
```

Start it as your normal user; it refuses to run as root. To add it to the application menu as "Gentoo EAC":

```bash
./gui/eac-gui --install-launcher
```

That writes `~/.local/share/applications/gentoo-eac.desktop` with the present location of the program, so run it again if you move the folder.

Opening the window runs `eac-check`, `eac-entry show` and `fetch-cachyos-eac --list`. None of them asks for a password or changes the system. The last one downloads the package lists of two of CachyOS's repositories, less than a megabyte together, into `eac-boot/packages`.

## What the window shows

| Part | What it tells you |
|---|---|
| Line at the top | The next step, or the reason there is none. The bar beside it is green when nothing needs doing, blue when a step is waiting, amber when an update has to wait, and red when something needs repair. |
| EAC kernel | The kernel that is running, the EAC kernel that is installed, the one that is downloaded, the one CachyOS offers, and the one kept for going back. |
| NVIDIA driver | The driver version on Gentoo, and the version each EAC kernel's modules are built for, marked "matches" or "does not match". It also names the `package.mask` file that holds the driver at its version, if there is one. |
| Starting it | The firmware boot entry, the boot order and whether Gentoo EAC is first in it, and the free space on the EFI partition. The installer wants about 390 MB free there. |
| Checks | The report of `eac-check`, with a count of what passed, failed and was skipped. "Installed files" covers the boot files on the EFI partition, which can be read only with the password on most systems. |
| Output | What the last command printed. |

## The buttons

| Button | Runs | Password | Changes |
|---|---|---|---|
| **1 Check for updates** | `fetch-cachyos-eac --list` | no | Nothing on the system. |
| **2 Download** | `fetch-cachyos-eac` | no | Only `eac-boot/packages` and `eac-boot/staging`. |
| **3 Install** | `install-eac-boot` | yes | The EAC kernel, its start-up image and its boot entry. GRUB, your own kernels and the boot order are not touched. |
| **4 Restart into Gentoo EAC** | `eac-entry reboot` | yes | Selects Gentoo EAC for the next start, then restarts five seconds later. |
| **Full check** | `eac-check` | yes | Nothing. It adds the checks that need root: the boot files on the EFI partition, the enrolled certificate and what verified this boot. |

The **More** menu:

| Entry | Runs | Password |
|---|---|---|
| Read the state again | `eac-entry show`, `eac-check` | no |
| Preview the installation (changes nothing) | `install-eac-boot --dry-run` | no |
| Would another NVIDIA driver version fit?… | `EAC_NVIDIA_VERSION=x.y.z fetch-cachyos-eac --list` | no |
| Go back to the previous kernel | `install-eac-boot` on `eac-boot/staging.previous` | yes |
| Open the folder with the logs | | no |

How they behave:

- The button for the next step is shown in bold. A button that cannot work is switched off: Download while the offered kernel needs another NVIDIA driver, Install while the downloaded kernel does not match the driver, Go back while nothing is kept.
- Button 3 names what it will do: "Install 7.3.7-3" when a different kernel is downloaded, "Install again (repair)" when the downloaded kernel is the installed one.
- Install, Go back and Restart ask a question first, then for the password. Closing the password prompt means nothing is done.
- A step that runs with administrator rights cannot be stopped from the window, and the window does not close while one runs. The restart question is the only place to stop a restart. A download can be stopped with the Stop button at the bottom.
- The commands write into a file that the window reads, and not to the window itself, so that an installation that has started can finish even if the window is lost.
- The line at the top says "ready to play" only in the Fortnite boot, after a Full check in which nothing failed and nothing was skipped. A failure under "Installed files" always reads "Repair needed", from either boot.

## An update, step by step

![The window before an update: a newer kernel is offered and fits](screenshots/update-available.png)

*Recreated on 2026-12-08: the window replaying the script output recorded on the tested machine before its update from 7.3.7-2 to 7.3.7-3.*

You need a new EAC kernel only when Epic or the NVIDIA driver calls for it. When you take one:

1. The line at the top says "Update available". Press **2 Download**. Checksums, the certificate and the signatures are checked, and the files of the current kernel are kept for going back.
2. The line says "Ready to install". Press **3 Install**, confirm, and enter the password. It takes about a minute.
3. Press **4 Restart into Gentoo EAC**.
4. Back in the Fortnite boot, press **Full check**, then start the game.

If the new kernel does not work, **More → Go back to the previous kernel** installs the kept one again.

All of this works from your normal Gentoo boot as well. There, the checks for Firmware, Kernel, IOMMU, NVIDIA and Boot chain describe that boot and say nothing about the Fortnite boot; the window says so above the list.

## The NVIDIA driver

The EAC kernel's NVIDIA modules and Gentoo's driver must be exactly the same version, so the window watches three cases.

- **You plan to raise the driver on Gentoo.** Ask first with **More → Would another NVIDIA driver version fit?…** and type the version. Raise the driver and install the matching EAC kernel together, never one alone.
- **CachyOS's kernel is built for another driver version than Gentoo has.** The line at the top says "Wait with this update" and names the version. Download is switched off. What is installed keeps working.
- **The driver on Gentoo was raised and the EAC kernel was not.** The line says "The Fortnite boot no longer matches your NVIDIA driver", and whether the downloaded or the offered kernel fits.

![The answer to the driver question: this version would not fit](screenshots/driver-question.png)

*The tested machine on 2026-12-08. The version asked about, 620.90.01, is made up for the example.*

## What it writes

- `~/.local/state/eac-gui/`: the output of the last run of each command, one file per command (`list.log`, `download.log`, `install.log`, `check.log`, `fullcheck.log` and so on).
- `~/.local/share/applications/gentoo-eac.desktop`, only after `--install-launcher`.
- Everything else is written by the scripts it starts, exactly as from a terminal.

The scripts' settings `EAC_ESP`, `EAC_LABEL` and `EAC_CMDLINE_BASE` are handed on when they are set in the window's environment, and the EFI partition recorded at installation is used for later runs. `EAC_STAGING` is ignored: the window always works with `eac-boot/staging`.

## What is tested and what is not

The main README's "What was tested" has the account for the tested machine. In short:

- **Used for real, on one machine (Plasma 6 on Wayland, PyQt6):** opening the window, which checks for updates; Download; Install, Restart into Gentoo EAC and Full check, each with the password prompt; and the comparison behind the NVIDIA driver question. That was one update, from 7.3.7-2 to 7.3.7-3, after which Fortnite ran. On 2026-12-12, after the changes that followed a review of the code, Install again (repair) was used once, and the machine started the Fortnite boot from the files it wrote, where the full check passed and Fortnite ran. On 2026-12-17 a second update, from 7.3.7-3 to 7.3.9-1, was done entirely from the window, the first with Restart into Gentoo EAC, and Fortnite ran on it.
- **Tried only against stand-in scripts:** everything in `tests/selftest.py`, which opens the window without a screen and runs 37 checks with each of PyQt6 and PySide6. It covers a whole update, Go back to the previous kernel, the preview, stopping a download, a closed or refused password prompt, a failing installation, the two NVIDIA mismatch cases, no network connection, a system with nothing set up, missing boot files or modules, a Full check that had to skip something, and an empty report.
- **Not tried at all:** other desktops and polkit agents, losing the window in the middle of an installation, an EFI partition elsewhere than `/boot/efi`, and the handing-on of `EAC_ESP`, `EAC_LABEL` and `EAC_CMDLINE_BASE`.

## Messages you may see

- `kf.notifications: Failed to play sound with canberra: IO error`, in the terminal the window was started from. KDE could not play the sound that goes with a question. It does not affect anything.
- `dracut[E]: i18n_vars not set!`, in the output of Install. It comes from dracut and appears in a terminal as well. On the tested machine the installation finished and the kernel started.

## Removing it

```bash
./gui/eac-gui --remove-launcher
```

```bash
rm -rf ~/.local/state/eac-gui
```

The window installs nothing else. The rest of the setup does not depend on it.
