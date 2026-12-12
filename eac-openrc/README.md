# eac-openrc

Runs Epic's Easy Anti-Cheat (EAC Linux v2) service on Gentoo with OpenRC.

Epic's service is an ordinary program that systemd starts on demand. This adapter replaces only that starting mechanism. It runs Epic's own unmodified program and changes nothing that Easy Anti-Cheat checks, so it does not help a system pass a check it would otherwise fail.

It is one part of the whole route. The step-by-step instructions, including how to run Epic's setup program, are in `../README.md`, step 1.

## Files

| File | Installed as | What it does |
|---|---|---|
| `eac-activate` | `/usr/local/libexec/eac-openrc/eac-activate` | Listens on the socket the game connects to, starts Epic's service the way systemd would, waits for it to report ready |
| `systemctl` | `/usr/local/libexec/eac-openrc/bin/systemctl` | Answers the `systemctl` commands Epic's setup program uses by driving OpenRC |
| `systemd-run` | `/usr/local/libexec/eac-openrc/bin/systemd-run` | Records the call in the system log and fails; OpenRC has no equivalent |
| `easyanticheat_eos.initd` | `/etc/init.d/easyanticheat_eos` | OpenRC service that keeps `eac-activate` running |
| `easyanticheat_eos.confd` | `/etc/conf.d/easyanticheat_eos` | Settings |
| `install.sh`, `uninstall.sh` | | Copy or remove the files above and the library link |
| `tests/selftest.py` | | Tests the mechanics with a stand-in service |

The two stand-ins are kept off the normal `PATH` on purpose. They are offered only to Epic's setup program (by the command in the procedure) and to Epic's service (by `eac-activate`).

## What Epic's programs need, read from Epic's setup program

Read on 2026-12-04 from the text inside `easyanticheat_eos_setup` version 0.1.7, without running it:

- **Library:** `libsystemd.so.0`, of which it uses three functions (`sd_listen_fds`, `sd_notify` and a socket check). This system has no such library. elogind's library provides all three under the same version tags, so `install.sh` links it into `/usr/local/libexec/eac-openrc/lib/`, a folder used for Epic's programs only. On a system without elogind the library has to come from elsewhere: a package that installs `libsystemd.so.0` for the whole system, in which case `install.sh` makes no link, or a copy placed in that folder. The main README names a package under "What you need".
- **Unit files:** socket `ListenSequentialPacket=@easyanticheat_eos`; service `ExecStart=/usr/local/bin/easyanticheat_eos`, `Type=notify`, `NotifyAccess=main`, `NonBlocking=yes`, `Environment="EAC_MODE_SERVICE=1"`, `TimeoutStartSec=10`, start limit 20 in 10 seconds. The adapter's defaults match these.
- **Commands:** `systemctl --version`, `daemon-reload`, `stop easyanticheat_eos.*`, `enable`, `is-enabled`, and one use of `systemd-run`.
- **Authorization:** each user who plays needs a file named after their user ID in `/var/lib/easyanticheat_eos/authorizedusers/`. Epic's setup program writes it for the user who runs it through `sudo` or `pkexec`, or for the user named with `--uid=`. It knows no other way to find the user, so through `doas` it needs `--uid=`.

## What is tested and what is not

Tested with `./tests/selftest.py` (61 checks, all passing), using a stand-in for Epic's service. The shell scripts are run as copies whose fixed paths point into the test's own folder, with stand-ins for `rc-service`, `rc-update`, `pgrep`, `pkill` and `logger`, so the test reaches neither the real service nor the system log:

- A game connection that arrives before the service runs is handed to it and answered.
- The service receives the socket and environment systemd would give it.
- A second start works, the adapter keeps running between starts, and the service gets the socket in the configured blocking mode each time, whatever the copy before it did to it.
- A service that exits early or never reports ready is ended, logged, and does not cause a restart loop.
- Stopping or killing the adapter also ends the service and frees the socket.
- The `systemctl` stand-in accepts the unit names Epic's setup program uses and refuses everything else. Stopping only Epic's service ends that program and leaves the socket; stopping the socket stops the OpenRC service.
- `eac-activate --check` reports a unit file that lacks a setting, where systemd's default for it differs from what the adapter does.
- `uninstall.sh` removes the settings file only if it is still the one `install.sh` puts there.

With Epic's real service, on one machine: on 2026-12-04 Epic's setup program installed here, its `verify-installation` check returned exit code 0, and Fortnite ran with the service that the adapter starts on demand. On 2026-12-12 the adapter was replaced by the version that sets the socket's blocking mode at every start, the OpenRC service was restarted, and Fortnite ran with it as well.

Not tested yet:

- A second start of Epic's real service by the same adapter, which is the case the blocking-mode change is for. That was tried with the stand-in only; whether it happened during those game sessions was not looked at.
- `systemctl` calls other than the three an install makes (`daemon-reload`, `start easyanticheat_eos.socket`, `--quiet stop easyanticheat_eos.service`, taken from Epic's own log). An update or an uninstall may make others.
- What Epic's program uses `systemd-run` for. If it is needed, the system log will show the call.
- How a game starts its own copy of Epic's setup program from inside the launcher, and whether that copy finds the library and the stand-in.
- The OpenRC service file running as root beyond what you have already done by installing and starting it.

## When something goes wrong

| What you see | Where to look |
|---|---|
| "error while loading shared libraries: libsystemd.so.0" | The program was started without `LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib`, or that folder is empty and no package provides the library |
| "Unable to infer UID from pkexec/sudo" | Epic's setup program was started through `doas` or in a root shell. Add `--uid=` and your user's number to the end of its command |
| The game says the anti-cheat service is missing or unavailable | `/var/log/easyanticheat_eos.log`. Each game start should log "a client connected" |
| Log says "did not report ready" or "before it reported ready" | Lines from Epic's service are in the same log |
| Log says the socket "is already in use" | An earlier copy is still running: `sudo rc-service easyanticheat_eos stop`, then `sudo pkill -f '^/usr/local/bin/easyanticheat_eos'` |
| A game or the launcher reports the service as not installed although phase 1 passed | The game runs its own copy of Epic's setup program, which needs the library and the stand-in too. Start the launcher once with `PATH=/usr/local/libexec/eac-openrc/bin:$PATH LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib` in front of its command, then check the system log as in the next row |
| Epic's setup program fails | Every call it made is in the system log under the tags `eac-openrc-systemctl` and `eac-openrc-systemd-run` (with metalog: `sudo grep eac-openrc- /var/log/everything/current`). Lines with REFUSED are commands the stand-in does not know |

Two things this adapter deliberately does not do, because they would make other software on the system believe systemd is running: it does not put `systemctl` on the normal `PATH`, and it does not create `/run/systemd/system`.

## Remove

Remove Epic's files first, while the adapter is still installed, then the adapter:

```bash
sudo env PATH=/usr/local/libexec/eac-openrc/bin:/usr/sbin:/usr/bin LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib /usr/local/bin/easyanticheat_eos uninstall standalone
```

```bash
sudo ./uninstall.sh
```

`/etc/conf.d/easyanticheat_eos` is kept if you changed it, or if it was there before the adapter was installed; the script says so. The log `/var/log/easyanticheat_eos.log` is kept as well.
