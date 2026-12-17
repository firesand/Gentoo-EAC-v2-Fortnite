# Gentoo EAC v2 (Fortnite)

**English** | [Bahasa Indonesia](README.id.md)

A Gentoo tutorial for running Fortnite in a way that complies, for now, with Easy Anti-Cheat Linux v2 (EAC v2), including on OpenRC and with NVIDIA graphics.

This guide and its scripts add a second boot entry to an existing Gentoo installation. That entry starts the same Gentoo system with the signed boot manager, kernel and NVIDIA modules that CachyOS publishes for Easy Anti-Cheat Linux v2 (EAC v2). Your normal Gentoo boot, kernel and boot loader are left as they are. On OpenRC, a small adapter also starts Epic's anti-cheat service, which otherwise depends on systemd.

Nothing is spoofed or bypassed. The game sees a genuine CachyOS-signed boot chain with Secure Boot, kernel lockdown, enforced module signatures and the IOMMU on, and it talks to Epic's own unmodified service.

> **Status.** Tested on one machine on 2026-12-04 (details under "What was tested"). Fortnite installed, started and ran. Everything else is untested, and Epic does not list Gentoo as supported. "For now" is meant literally: the setup met EAC v2's requirements on that date, and Epic can change them at any time. Use it at your own risk.
>
> The scripts and this guide were written with the help of an AI model (Claude) and tested by the author. Read the scripts before you run them; three of them run as root.

## How it works

EAC v2 checks the whole start-up chain: the firmware must have Secure Boot on and a TPM 2.0, and the boot manager, the kernel and every kernel module must be signed with a key Epic recognizes. A kernel you build yourself cannot qualify, however you sign it.

CachyOS publishes a kernel, NVIDIA modules and a systemd-boot that are signed for this purpose, and [Epic's setup guide](https://www.easy.ac/support/articles#linux-setup) points to CachyOS's instructions. This guide borrows only those signed parts:

```
firmware (Secure Boot, TPM)
  └─ "Gentoo EAC" boot entry
       └─ systemd-boot, signed by CachyOS
            └─ linux-cachyos-eac kernel, signed by CachyOS
                 ├─ NVIDIA modules, signed with that kernel's key (if you use NVIDIA)
                 └─ your Gentoo system, unchanged
```

The initramfs is built locally with dracut; it is not part of the signed chain.

## What you need

- x86-64 Gentoo with glibc, started in UEFI mode.
- TPM 2.0 and the IOMMU (Intel VT-d or AMD-Vi) switched on in the firmware.
- A firmware that lets you delete the Secure Boot keys ("Setup Mode").
- `sys-kernel/dracut` and `sys-boot/efibootmgr`.
- An EFI system partition with 400 MB free. `install-eac-boot` looks for it at `/boot/efi`, `/efi` and `/boot`, in that order, and prints the one it uses. If yours is mounted elsewhere, name it: `sudo EAC_ESP=/your/path ./eac-boot/install-eac-boot`. The setting goes after `sudo`, because by default `sudo` does not hand on a setting placed in front of it. Later runs and `eac-check` use the partition of the last installation.
- Graphics:
  - **AMD or Intel:** nothing extra. This path of the scripts has not been run on real hardware.
  - **NVIDIA, GTX 16 / RTX 20 series or newer:** `x11-drivers/nvidia-drivers` must be exactly the version CachyOS built its modules for. The download script tells you both versions.
  - **Older NVIDIA cards** that need the 580 driver series are not handled by the scripts.
- Init system:
  - **OpenRC:** use the adapter in `eac-openrc/`. Epic's programs also need a library named `libsystemd.so.0`.
    - **With elogind:** nothing more is needed. The adapter's installer links elogind's library under that name.
    - **Without elogind** (for example turnstile with seatd): install a package that provides the library without systemd. A user reported that `libsystemd` from the [benzene-overlay](https://github.com/universebenzene/benzene-overlay) works ([issue #1](https://github.com/firesand/Gentoo-EAC-v2-Fortnite/issues/1)); the overlay describes its `sys-libs/libsystemd` as a standalone package for that purpose. This has not been run here.
  - **systemd:** you do not need the adapter. This has not been tested.

Only this layout has been run here: GRUB as the main boot loader, dracut, OpenRC with elogind, an ASUS board. "What was tested" also has one user's report from a different layout. If systemd-boot is already your main boot manager, it shares the `loader/` folder on the EFI partition with the entry created here, and the scripts do not handle that.

## Before you start

- **Disk encryption and Windows.** Replacing the Secure Boot keys changes what the TPM measures. BitLocker will ask for its recovery key, and a LUKS volume bound to the TPM will ask for its passphrase. Have them ready.
- **The revocation list is emptied.** Deleting the keys also deletes the firmware's list of revoked boot files (`dbx`), and these steps do not restore it.
- **Normal Gentoo will not start while Secure Boot is on**, unless your own boot loader and kernels are signed with your own key. Either switch Secure Boot off for normal Gentoo, or sign them (see the Gentoo Wiki article "Secure Boot").
- **The Fortnite boot is locked down.** Only modules signed with that kernel load, so nothing you built through Portage for your own kernel is available there (xpadneo, VirtualBox, v4l2loopback and so on). For xpadneo, see "Xbox controllers and xpadneo". Hibernation and tools that write to low-level hardware registers do not work either.
- **The NVIDIA driver version is pinned** to what CachyOS built for, in your normal boot too.

## Get the files

```bash
git clone https://github.com/firesand/Gentoo-EAC-v2-Fortnite.git
```

```bash
cd Gentoo-EAC-v2-Fortnite
```

## Step 1: Epic's anti-cheat service

All commands are run from the folder that contains this README.

On **OpenRC**, install the adapter first. It copies a few files and, where elogind is installed, links its library under the name Epic's programs ask for; it starts nothing.

```bash
sudo ./eac-openrc/install.sh
```

Download Epic's setup program. The link is the one on Epic's setup guide ("EAC Linux service").

```bash
mkdir -p epic && curl -fL -o epic/easyanticheat_eos_setup https://modules-cdn.eac-prod.on.epicgames.com/service/linux_x64/easyanticheat_eos_setup
```

```bash
chmod +x epic/easyanticheat_eos_setup
```

Start the adapter, then run Epic's setup. The two settings in front apply to this one command: where the `systemctl` stand-in is, and where the library is. Run it through `sudo` from your own account, because that is how it learns which user to authorize.

```bash
sudo rc-update add easyanticheat_eos default
```

```bash
sudo rc-service easyanticheat_eos start
```

```bash
sudo env PATH=/usr/local/libexec/eac-openrc/bin:/usr/sbin:/usr/bin LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib ./epic/easyanticheat_eos_setup install standalone
```

It should end with "Easy Anti-Cheat is now installed" and "Authorized user". Then ask Epic's program, as your normal user, whether everything is in place:

```bash
env PATH=/usr/local/libexec/eac-openrc/bin:$PATH LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib ./epic/easyanticheat_eos_setup verify-installation standalone; echo "exit code: $?"
```

```bash
sudo tail -n 12 /var/log/easyanticheat_eos.log
```

You want `exit code: 0`, and in the log "a client connected", "service reported ready" and "service ended".

**With `doas` in place of `sudo`.** Epic's program recognizes only `sudo` and `pkexec`. Started through `doas`, it stops with "Unable to infer UID from pkexec/sudo". Name your user with `--uid` at the end of the command (reported in [issue #1](https://github.com/firesand/Gentoo-EAC-v2-Fortnite/issues/1), not run here):

```bash
doas env PATH=/usr/local/libexec/eac-openrc/bin:/usr/sbin:/usr/bin LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib ./epic/easyanticheat_eos_setup install standalone --uid=$(id -u)
```

The scripts in this repository only check that they run as root, so `doas` can start them too. A setting such as `EAC_ESP` then goes after `env`: `doas env EAC_ESP=/your/path ./eac-boot/install-eac-boot`.

On **systemd**, skip the adapter and run `sudo ./epic/easyanticheat_eos_setup install standalone` directly.

## Step 2: tools

Install the tools for the next steps. On a stable system they need to be keyworded first.

```bash
printf '%s\n' 'app-crypt/sbctl ~amd64' 'app-crypt/sbsigntools ~amd64' 'app-crypt/tpm2-tools ~amd64' | sudo tee /etc/portage/package.accept_keywords/eac
```

```bash
sudo emerge --ask app-crypt/sbctl app-crypt/sbsigntools app-crypt/tpm2-tools sys-boot/efibootmgr sys-kernel/dracut
```

## Step 3: download and check CachyOS's files

This runs as your normal user and only writes into `eac-boot/`. It downloads about 160 MB.

```bash
./eac-boot/fetch-cachyos-eac
```

The script checks each file against CachyOS's package index, checks the certificate against the fingerprint published in [CachyOS's package sources](https://github.com/CachyOS/CachyOS-PKGBUILDS/tree/master/eac/cachyos-eac-signing-key), and checks the Secure Boot signatures of the kernel and the boot manager.

CachyOS lists the EAC kernel in several of its repositories, and they do not all receive a new build at the same time. The script reads the generic repository and the one for x86-64-v3 and takes each package from whichever lists the newest build; it prints the repository beside each package. Only packages labelled for plain x86_64 are taken, never one labelled for newer processors only.

**NVIDIA only.** If the two NVIDIA versions it prints differ, install exactly the version the modules were built for before you continue. Then stop Portage from moving past it (replace the version with the one printed):

```bash
echo '>x11-drivers/nvidia-drivers-620.85.02' | sudo tee /etc/portage/package.mask/eac-nvidia
```

## Step 4: install the boot files

Look first. This changes nothing and prints every step, including the boot entry it will write.

```bash
./eac-boot/install-eac-boot --dry-run
```

Then do it.

```bash
sudo ./eac-boot/install-eac-boot
```

It copies the EAC kernel's modules to `/usr/lib/modules/`, builds an initramfs with dracut (a plain one, also where dracut is set up to build unified kernel images), copies the boot manager, kernel and initramfs to `EFI/cachyos-eac/` on the EFI partition, and creates a firmware entry called **Gentoo EAC** that is not in the boot order. The entry's kernel options are your current ones plus the options EAC checks for. It does not touch your boot loader, your kernels or any key.

It also keeps a copy of the signed kernel in `/boot` under a name GRUB ignores, and writes a small settings file for `eclean-kernel` if that tool is installed and has none. Both are there so that kernel clean-up tools leave the EAC kernel alone. It does neither where the EFI partition holds unified kernel images or boot entries other than the EAC one; see "Keeping it working".

## Step 5: first start, Secure Boot still off

Start the new entry once. This sets it for the next start only and reboots.

```bash
sudo ./eac-boot/eac-entry reboot
```

Log in and run the check:

```bash
sudo ./eac-boot/eac-check
```

Everything under Kernel, IOMMU, NVIDIA, Installed files and Easy Anti-Cheat service should be `[ OK ]`. Failures about Secure Boot and the certificate, under Firmware and Boot chain, are expected at this point. If the system does not come up, reset the machine: your normal Gentoo starts as before.

Put the entry into the boot order behind your normal one, so that the firmware's boot menu offers it. You will need that once Secure Boot is on.

```bash
sudo ./eac-boot/eac-entry add-to-order
```

## Step 6: Secure Boot keys

This replaces the factory keys with three sets: your own, Microsoft's and the CachyOS EAC certificate.

1. In the firmware setup, delete the Secure Boot keys so that it enters Setup Mode, and leave Secure Boot off. On the tested ASUS board: **Boot → Secure Boot → Secure Boot Mode: Custom → Key Management → delete all Secure Boot variables**, with **OS Type** on **Other OS**.

2. Back in Linux, confirm `Setup Mode: Enabled`:

   ```bash
   sudo sbctl status
   ```

3. Create your keys and enrol all three sets. This is the form for ASUS and Gigabyte boards; for other boards CachyOS's guide recommends an extra option, see [its key enrolment step](https://wiki.cachyos.org/configuration/easy_anti_cheat/).

   ```bash
   sudo sbctl create-keys
   ```

   ```bash
   sudo sbctl enroll-keys --microsoft --custom
   ```

4. Confirm that `db` lists `CachyOS EAC CA`, and back up `/var/lib/sbctl` somewhere safe.

   ```bash
   sudo sbctl list-enrolled-keys
   ```

5. Switch Secure Boot on in the firmware (on the tested board: **OS Type → Windows UEFI Mode**), open the firmware's boot menu and pick **Gentoo EAC**.

6. Run the check again:

   ```bash
   sudo ./eac-boot/eac-check
   ```

   It should end with "All checks passed", including "This boot was verified by the CachyOS EAC CA".

Never run `sbctl sign` on the files in `EFI/cachyos-eac/`. A second signature makes EAC reject them; `install-eac-boot` restores the originals.

## Step 7: the launcher and the game

In the Gentoo EAC boot, download the Linux AppImage of the Epic Games Launcher from https://launcher.epicgames.com, make it executable and start it. On OpenRC, put the library setting in front:

```bash
LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib ./EpicGamesLauncher-x86_64-*.AppImage
```

Install Fortnite and start it. On the first start the launcher offers to download its Proton runtime.

In the tested run the library setting was present. Whether the launcher needs it is not known.

## Xbox controllers and xpadneo

If you use `games-util/xpadneo`, an Xbox controller on Bluetooth stops working in the Gentoo EAC boot: it connects, but ends up with no driver. xpadneo cannot be loaded there, and its udev rule still takes the controller away from the kernel's own driver. The same happens in your normal boot on a new kernel for which xpadneo has not been rebuilt yet.

Replace that rule with the version in `gamepad/`. It is the same rule with one added condition: a controller is only handed to xpadneo when that driver is loaded.

```bash
sudo install -m 0644 gamepad/60-xpadneo.rules /etc/udev/rules.d/60-xpadneo.rules
```

```bash
sudo udevadm control --reload
```

Then switch the controller off and on again.

Optionally, let the kernel's Xbox driver load by itself wherever xpadneo is missing. Without this the controller runs on the generic driver, which has no rumble.

```bash
sudo install -m 0644 gamepad/zz-xbox-fallback.conf /etc/modprobe.d/zz-xbox-fallback.conf
```

On the tested machine, an Xbox One S controller (ID 02FD) kept the kernel's `microsoft` driver and got a joystick device once the rule was replaced. The optional fallback was checked in a dry run only. xpadneo's extras, such as trigger rumble and the battery level, are not available in the EAC boot. A wired controller uses the `xpad` driver, which the EAC kernel includes.

The file in `/etc` takes the place of xpadneo's packaged rule, so a later change to that rule by an xpadneo update has no effect until you remove the replacement.

## Switching between the two boots

| To do this | Secure Boot in the firmware | Then |
|---|---|---|
| Play | On | Pick **Gentoo EAC** in the firmware's boot menu |
| Normal Gentoo | Off, unless your own boot chain is signed | Starts by itself |

## Keeping it working

Your normal Gentoo boot does not depend on any of this. Its boot loader and kernels are never touched, so it keeps starting whatever happens to the Fortnite boot (with Secure Boot off, unless your own boot chain is signed).

- **Gentoo's own kernel:** update it as usual. It lives beside the EAC kernel and neither affects the other. NVIDIA modules for your own kernel are rebuilt at the pinned driver version.
- **The NVIDIA driver:** it stays at the masked version. Before raising it, see what CachyOS builds for with `./eac-boot/fetch-cachyos-eac --list`; put `EAC_NVIDIA_VERSION=x.y.z` in front to test a version you plan to install. Raise the driver on Gentoo and the EAC kernel together, never one alone.
- **A new EAC kernel from CachyOS:** you need it only when Epic or the driver calls for it. `--list` shows whether a different kernel is offered and whether it fits this system, without changing anything. To install it, run `./eac-boot/fetch-cachyos-eac`, `./eac-boot/install-eac-boot --dry-run` and `sudo ./eac-boot/install-eac-boot`, then start Gentoo EAC and run `sudo ./eac-boot/eac-check`. The download stops before it changes anything if the NVIDIA versions differ. Both scripts work beside the files in use: the download is unpacked and checked in `eac-boot/staging.new`, and the installer writes the new boot files next to the old ones on the EFI partition and checks them there, before they take the old ones' place. If either script fails or is interrupted before that point, the Fortnite boot is left as it was. What remains is the instant in which the four boot files are renamed; `eac-check` tells whether kernel, initramfs and boot entry belong together, and running the installer again puts them right.
- **Going back:** when a different kernel is downloaded, the files that were in `eac-boot/staging` move to `eac-boot/staging.previous`. If you download twice without installing in between, the folder keeps the kernel that is installed, and the one you never installed is dropped. `sudo EAC_STAGING=eac-boot/staging.previous ./eac-boot/install-eac-boot` installs the kept kernel again.
- **Repairing:** `sudo ./eac-boot/install-eac-boot` puts every file of the Fortnite boot back from this folder, so keep the folder. Run it also after you change your kernel options or your root file system, because the boot entry is a copy made at install time.
- **Kernel clean-up tools:** the EAC kernel's image is on the EFI partition and not in `/boot`, so `eclean-kernel` would take its modules for leftovers, and the `loader` folder on the EFI partition makes that tool abort. `install-eac-boot` prevents both: it keeps a copy of the signed kernel as `/boot/bzImage-9999-eac-<version>`, and writes `/etc/xdg/eclean-kernel.rc` with `-L std` if `eclean-kernel` is installed and has no settings file. The EAC kernel then counts as one of the kernels `eclean-kernel -n` keeps, so raise that number by one. On the tested machine, `eclean-kernel --pretend` then listed only old Gentoo kernels; an actual clean-up has not been run. `eac-check` reports whether the protection is in place and whether the modules are still there.
- **Kernel clean-up tools, where your own kernels are unified kernel images:** if the EFI partition holds unified kernel images in `EFI/Linux`, or boot entries other than the EAC one in `loader/entries`, `eclean-kernel` already reads the kernels from there. With `-L std` and the copy in `/boot` it would no longer see them and would take their modules for leftovers, so `install-eac-boot` leaves its settings alone and keeps no copy in `/boot`. Nothing protects the EAC kernel's modules on such a system: `eclean-kernel` removes them unless the EAC kernel is running, and `sudo ./eac-boot/install-eac-boot` puts them back. This case was tried only with `eclean-kernel --pretend` on test folders, not on a real system.
- **Firmware updates:** a firmware (BIOS) update can reset the Secure Boot keys and the boot entries. Repair as above to get the entry back, then repeat step 6 without `sbctl create-keys`, since your keys still exist in `/var/lib/sbctl`.
- **Epic updates its service or changes its requirements:** `sudo ./eac-boot/eac-check` shows the state of the machine. `eac-openrc/README.md` lists the `systemctl` calls the adapter knows; an update of Epic's service may make others, and they are recorded in the system log under the tag `eac-openrc-systemctl`.

### A window for these steps (optional)

`gui/eac-gui` shows the state of the Fortnite boot in one window and starts the same scripts for you:

```bash
./gui/eac-gui
```

- **What it shows:** the EAC kernel that is running, installed, downloaded and offered by CachyOS; the NVIDIA driver version each of them belongs to; the firmware boot entry and the boot order; and the report of `eac-check`. A line at the top says which step comes next, or why an update has to wait.
- **What the buttons do:** check for updates (`fetch-cachyos-eac --list`), download (`fetch-cachyos-eac`), install or repair (`install-eac-boot`), restart into Gentoo EAC (`eac-entry reboot`) and the full check (`eac-check`). The **More** menu has the preview (`--dry-run`), going back to the previous kernel, and the test of another NVIDIA driver version. The output of each command is shown and also kept in `~/.local/state/eac-gui/`.
- **Passwords:** it runs as your normal user. Opening it and checking for updates ask for nothing. Install, restart and the full check are started through `pkexec`, which asks for the administrator password each time; that needs `sys-auth/polkit` and a running polkit agent, which KDE Plasma and GNOME have.
- **What it needs:** `dev-python/pyqt6` or `dev-python/pyside`, with the `gui` and `widgets` USE flags.
- **Application menu:** `./gui/eac-gui --install-launcher` adds it as "Gentoo EAC", and `--remove-launcher` takes it out again.

It does nothing that the scripts do not do, and every command in this section keeps working without it. [`gui/README.md`](gui/README.md) describes it in full, with more screenshots.

![The window in the Fortnite boot, with everything up to date](gui/screenshots/up-to-date.png)

## When something goes wrong

| What you see | What to do |
|---|---|
| Epic's setup: "error while loading shared libraries: libsystemd.so.0" | It was started without `LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib` |
| `verify-installation` exits with 9 and "The service did not answer" | The adapter is not running: `sudo rc-service easyanticheat_eos start` |
| `verify-installation` exits with 22 | Your user is not authorized. Run Epic's setup again through `sudo` from your own account |
| Epic's setup: "Unable to infer UID from pkexec/sudo" | It was started through `doas` or in a root shell. Add `--uid=` and your user's number to the end of the command; see the end of step 1 |
| Gentoo EAC stops while starting with "VFS: Unable to mount root fs on unknown-block(0,0)" | One cause: the initramfs on the EFI partition is a unified kernel image, which dracut builds when its settings say `uefi="yes"`. Run `install-eac-boot` again; it now tells dracut to build a plain initramfs |
| "Secure Boot Violation" when starting normal Gentoo | Expected with Secure Boot on and an unsigned boot loader. Switch Secure Boot off |
| "Secure Boot Violation" when starting Gentoo EAC | The keys were not enrolled as described. Delete them and repeat step 6 |
| `eac-check`: the NVIDIA module is not loaded | `sudo dmesg \| grep -i -E 'nvidia\|module verification'` in the EAC boot; check that the driver versions match |
| `eac-check`: the boot was "also verified by" your own key | Something in the EAC chain was signed with your key. Run `install-eac-boot` again |
| The game says it only recognizes the keys of supported distributions | You are not in the Gentoo EAC boot, or `eac-check` reports a failure |

## Removing it

1. In the firmware, restore the factory Secure Boot keys and switch Secure Boot back to how you had it.
2. Remove Epic's service, then the adapter:

   ```bash
   sudo env PATH=/usr/local/libexec/eac-openrc/bin:/usr/sbin:/usr/bin LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib /usr/local/bin/easyanticheat_eos uninstall standalone
   ```

   ```bash
   sudo ./eac-openrc/uninstall.sh
   ```

3. Remove the firmware entry. `eac-entry show` prints its number; use it in place of `XXXX`.

   ```bash
   ./eac-boot/eac-entry show
   ```

   ```bash
   sudo efibootmgr -b XXXX -B
   ```

4. Remove the boot files and the EAC kernel (adjust `/boot/efi` if your EFI partition is elsewhere, and leave out the remount commands if it is not mounted read-only).

   ```bash
   sudo mount -o remount,rw /boot/efi && sudo rm -rf /boot/efi/EFI/cachyos-eac /boot/efi/loader/entries/gentoo-eac.conf && sudo mount -o remount,ro /boot/efi
   ```

   ```bash
   sudo rm -rf /usr/lib/modules/*-cachyos-eac /boot/bzImage-9999-eac-* /usr/share/cachyos-eac /var/lib/eac-gentoo
   ```

5. Remove the Portage entries you added (`/etc/portage/package.mask/eac-nvidia`, `/etc/portage/package.accept_keywords/eac`), and `/etc/xdg/eclean-kernel.rc` if its first line says it was added by `install-eac-boot`. If you installed the files from `gamepad/`, remove `/etc/udev/rules.d/60-xpadneo.rules` and `/etc/modprobe.d/zz-xbox-fallback.conf` as well. If you used the window, run `./gui/eac-gui --remove-launcher` and delete `~/.local/state/eac-gui`.

## What was tested

One machine, on 2026-12-04:

- ASUS ROG MAXIMUS Z790 HERO, Intel Core i9-14900K, NVIDIA GeForce RTX 4090.
- Gentoo with OpenRC 0.64.1 and elogind 255.24, GRUB 2.16 as the main boot loader, EFI partition at `/boot/efi`, dracut 112.
- `linux-cachyos-eac` 7.3.7-2 with `linux-cachyos-eac-nvidia-open`, and `x11-drivers/nvidia-drivers` 620.85.02 on Gentoo.
- `sbctl` 0.18, Epic's anti-cheat service 0.1.7, Epic Games Launcher 0.127.0, which fetched GE-Proton10-34.

What was observed there: `eac-check` reported all checks passed with Secure Boot on; Epic's `verify-installation` returned exit code 0 through the adapter; the launcher's own anti-cheat readiness check reported nothing failing; Fortnite started, ran, and the session ended with exit code 0.

Not tested: AMD or Intel graphics, a systemd-based Gentoo, other boot loaders or EFI partition layouts, other board vendors, an update of Epic's service, and tournaments (which Epic says are not supported on Linux). The tested installation of Epic's service used an earlier version of the `systemctl` stand-in, which was corrected afterwards; a fresh installation with the current version has not been run from start to finish. The steps under "Removing it" have not been run at all, including Epic's own uninstall through the stand-in.

The window (`gui/eac-gui`) was added on 2026-12-08. Every button was exercised against stand-in scripts, with PyQt6 and with PySide6. On the tested machine, in Plasma 6 on Wayland, the window was then used for a real update from 7.3.7-2 to 7.3.7-3: check, download, and install with the password prompt. After a restart into 7.3.7-3, its full check reported all checks passed with Secure Boot on, and Fortnite ran on that kernel. The restart button was first used on 2026-12-17, for the update to 7.3.9-1 described below.

### Reported by a user

None of this was run here. In [issue #1](https://github.com/firesand/Gentoo-EAC-v2-Fortnite/issues/1), a user reported on 2026-12-10 that Fortnite runs on a Gentoo set up differently: OpenRC without elogind (turnstile and seatd), with `libsystemd` from the benzene-overlay; `doas` in place of `sudo`; the EFI partition at `/efi`; and a dracut that is set up to build unified kernel images. `eac-check` passed there with Secure Boot on, apart from the check for kernel clean-up tools. The game was installed with the Epic Games Launcher and then also started from Faugus Launcher.

Three changes to `install-eac-boot` followed from that report on 2026-12-11: it tells dracut to build a plain initramfs, it finds the EFI partition at `/efi` or `/boot` by itself, and it no longer forces `eclean-kernel` onto the standard layout where the EFI partition holds unified kernel images. What was checked on the tested machine: `--dry-run` prints the same steps as before, apart from the new dracut option; dracut, run by hand with `uefi="yes"` in its settings, wrote a unified kernel image with the old command and a plain initramfs with the new one; the search for the EFI partition was tried with a stand-in for `findmnt`; and the handling of `eclean-kernel` was tried with `eclean-kernel --pretend` on test folders. A real installation with the changed script has not been run on any machine.

### Changed after a review of the code

On 2026-12-12 the scripts were changed after a review of the code. The download and the installer now work beside the files in use, as described under "Keeping it working". The kernel kept for going back is the installed one. The firmware entry is matched by its partition as well as by its file name, so that the same file name on another partition is not taken for it. `eac-check` also covers the initramfs, the boot entry and the firmware entry, and lists the boot files under "Installed files". The download and the installer no longer stop without a word on a system that has no `x11-drivers` package. The window no longer reports "ready" while checks were skipped. The adapter sets the socket's blocking mode at every start of Epic's service, its `--check` no longer passes unit files with settings missing, and `uninstall.sh` keeps a settings file that was changed.

These changes were tried with three self-tests, which run the scripts against stand-ins for the system's tools in a folder of their own: `eac-boot/tests/selftest.py` (58 checks then, 74 now), `eac-openrc/tests/selftest.py` (61 checks) and `gui/tests/selftest.py` (36 checks then, 37 now, with each of PyQt6 and PySide6). Run against the scripts, the window and the adapter as they were before, the same tests fail at the faults the review named in them. On the tested machine, what changes nothing was run for real: `fetch-cachyos-eac --list`, `install-eac-boot --dry-run`, `eac-entry show`, and `eac-check` with and without root. The full check reported all checks passed in the Fortnite boot, the new ones on the EFI partition included. The changed installer was then run for real once, from the window, as a repair of the installed kernel 7.3.7-3: it wrote the new boot files beside the old ones, checked them and renamed them, and the machine started the Fortnite boot from them, where the full check again reported all checks passed. The changed adapter was installed and its service restarted the same day, and Fortnite then ran in that boot. A real download and an update to a different kernel followed on 2026-12-17, described in the next part. Going back to the kept kernel has not been run for real.

### A second repository for the download

On 2026-12-17 CachyOS's generic repository still listed EAC kernel 7.3.7-3, and no kernel listed there had been built since 2026-12-04, although its index had been changed that same day. The repositories for x86-64-v3 and x86-64-v4 listed 7.3.9-1, the same plain x86_64 file in both, built for the same NVIDIA driver. `fetch-cachyos-eac` read only the generic repository and so reported that there was nothing to update. It now reads the x86-64-v3 repository as well, as described in step 3. Why the generic repository was behind is not known.

The boot manager and the signing key are listed in the generic repository only, so both are read. This was tried with sixteen more checks in `eac-boot/tests/selftest.py`, and `fetch-cachyos-eac --list` was run for real on the tested machine, where it then offered 7.3.9-1. The same day the update was done on the tested machine, through the window: 7.3.9-1 and its NVIDIA modules were downloaded from the x86-64-v3 repository, the certificate fingerprint and the signatures were confirmed, and the files of 7.3.7-3 were kept for going back. The installer wrote the new boot files beside the old ones, checked them and renamed them. The machine was restarted into 7.3.9-1 with the window's restart button, the checks that need no root passed there, and Fortnite ran. The full check has not been run from the window since that update.

## Credits and sources

- The CachyOS team, for the EAC kernel, the signed systemd-boot, the certificate and [their guide](https://wiki.cachyos.org/configuration/easy_anti_cheat/). This guide only carries their work over to Gentoo.
- [Epic's EAC Linux v2 setup guide](https://www.easy.ac/support/articles#linux-setup) and [Epic's eBPF sources](https://github.com/EpicGames/eac-ebpf).
- [EACv2-Void-Linux](https://github.com/kawaiiepic/EACv2-Void-Linux), for the idea of giving Epic's service socket activation on a non-systemd init. No code was taken from it.
- [cachy-arch](https://github.com/vylness/cachy-arch), the same approach on Arch Linux, and the NixOS work in [chaotic-cx/nyx](https://github.com/chaotic-cx/nyx/pull/4034).
- The r/Gentoo user who first reported Fortnite running on Gentoo with OpenRC.

## Licence

The scripts and this guide are released under the MIT License; see `LICENSE`. The files the scripts download from Epic and CachyOS are not part of this project and keep their own terms.

This project is unofficial and is not affiliated with Gentoo, CachyOS or Epic Games.
