#!/usr/bin/python3 -I
"""Mechanical self-test for the eac-openrc adapter.  Run as a normal user:

    ./tests/selftest.py

It uses a stand-in for Epic's service (tests/stub-daemon) and its own socket
names.  The shell scripts are run as copies whose fixed paths point into the
test's own folder and whose rc-service, rc-update, pgrep, pkill and logger are
stand-ins that only record what they were asked.  So it touches neither the
real service nor the system.  It shows that the mechanics work.  It cannot show
that Epic's real service accepts them, or which systemctl commands Epic's
installer really uses.
"""
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ADAPTER = os.path.join(ROOT, "eac-activate")
SYSTEMCTL = os.path.join(ROOT, "systemctl")
STUB = os.path.join(HERE, "stub-daemon")
results = []


def check(name, condition, detail=""):
    results.append((name, bool(condition)))
    print(("PASS  " if condition else "FAIL  ") + name + (f"   [{detail}]" if detail and not condition else ""))


def wait_for(predicate, timeout=10.0, step=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = predicate()
        if value:
            return value
        time.sleep(step)
    return predicate()


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # a zombie still answers kill(0); look at its state
    try:
        with open(f"/proc/{pid}/stat") as handle:
            return handle.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


class Adapter:
    counter = 0

    @staticmethod
    def _occupy_fd3():
        """Runs in the new process before the adapter starts: make fd 3 something else."""
        fd = os.open("/dev/null", os.O_RDONLY)
        if fd != 3:
            os.dup2(fd, 3)
            os.close(fd)
        os.set_inheritable(3, True)

    def __init__(self, work, mode, extra=(), name=None, occupy_fd3=False):
        Adapter.counter += 1
        self.name = name or f"eac_openrc_selftest_{os.getpid()}_{Adapter.counter}"
        self.log_path = os.path.join(work, f"adapter-{Adapter.counter}.log")
        self.log = open(self.log_path, "w")
        command = [ADAPTER, "--socket-name", self.name, "--daemon", STUB, "--runtime-dir", work,
                   "--unit-dir", os.path.join(work, "no-units"),
                   "--env", "EAC_MODE_SERVICE=1", "--env", f"STUB_MODE={mode}", *extra]
        if occupy_fd3:
            self.proc = subprocess.Popen(command, stdout=self.log, stderr=subprocess.STDOUT,
                                         close_fds=False, preexec_fn=Adapter._occupy_fd3)
        else:
            self.proc = subprocess.Popen(command, stdout=self.log, stderr=subprocess.STDOUT)

    def text(self):
        with open(self.log_path) as handle:
            return handle.read()

    def logged(self, needle, timeout=10.0):
        return wait_for(lambda: needle in self.text(), timeout)

    def connect(self):
        client = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        client.settimeout(20)
        client.connect("\0" + self.name)
        return client

    def ask(self):
        client = self.connect()
        client.send(b"ping")
        data = client.recv(4096)
        client.close()
        return json.loads(data) if data else None

    def stop(self):
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.log.close()


def closed_by_peer(client):
    try:
        return client.recv(4096) == b""
    except (ConnectionResetError, BrokenPipeError):
        return True
    except socket.timeout:
        return False


def name_is_free(name):
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    try:
        probe.bind("\0" + name)
        return True
    except OSError:
        return False
    finally:
        probe.close()


def test_activation(work):
    adapter = Adapter(work, "ok")
    try:
        check("adapter starts and listens", adapter.logged("listening on @"))
        first = adapter.ask()
        check("a waiting connection is handed to the service and answered",
              first is not None and first["request"] == "ping", str(first))
        check("service saw the socket and environment systemd would give it",
              first is not None and first["problems"] == [], str(first and first["problems"]))
        check("adapter saw READY=1", adapter.logged("service reported ready"))
        check("adapter logs the end of the service", adapter.logged("waiting for the next game start"))
        second = adapter.ask()
        check("a second game start activates the service again",
              second is not None and first is not None and second["pid"] != first["pid"], str(second))
        # The first copy switched the shared socket to blocking before it ended.
        check("the second start gets the socket as configured, whatever the first one did to it",
              second is not None and second["problems"] == [], str(second and second["problems"]))
        check("adapter is still running afterwards", adapter.proc.poll() is None)
    finally:
        adapter.stop()
    check("adapter exits cleanly on stop", adapter.proc.returncode == 0, str(adapter.proc.returncode))
    check("blocking mode is passed on when configured", blocking_mode_ok(work))
    check("socket still arrives as descriptor 3 when the adapter starts with 3 taken", fd3_taken_ok(work))


def fd3_taken_ok(work):
    adapter = Adapter(work, "ok", occupy_fd3=True)
    try:
        adapter.logged("listening on @")
        with open(f"/proc/{adapter.proc.pid}/fd/3") as _probe:
            pass                                   # fd 3 really is taken in the adapter
        if os.readlink(f"/proc/{adapter.proc.pid}/fd/3") != "/dev/null":
            return False
        answer = adapter.ask()
        return answer is not None and answer["problems"] == []
    finally:
        adapter.stop()


def blocking_mode_ok(work):
    adapter = Adapter(work, "ok", extra=("--nonblocking", "no", "--env", "STUB_EXPECT_NONBLOCKING=no"))
    try:
        adapter.logged("listening on @")
        answer = adapter.ask()
        return answer is not None and answer["problems"] == []
    finally:
        adapter.stop()


def test_early_exit(work):
    adapter = Adapter(work, "exit_early")
    try:
        adapter.logged("listening on @")
        client = adapter.connect()
        client.send(b"ping")
        check("service that exits before READY: the waiting client is released", closed_by_peer(client))
        client.close()
        check("service that exits before READY: logged as an error",
              adapter.logged("before it reported ready"))
        time.sleep(0.5)
        check("service that exits before READY: adapter keeps running", adapter.proc.poll() is None)
        retry = adapter.connect()
        retry.send(b"ping")
        check("service that exits before READY: socket still accepts the next try", closed_by_peer(retry))
        retry.close()
    finally:
        adapter.stop()


def test_ready_timeout(work):
    adapter = Adapter(work, "never_ready", extra=("--ready-timeout", "2"))
    try:
        adapter.logged("listening on @")
        client = adapter.connect()
        client.send(b"ping")
        check("service that never reports ready: ended after the timeout",
              adapter.logged("did not report ready", 15))
        check("service that never reports ready: the waiting client is released", closed_by_peer(client))
        client.close()
        check("service that never reports ready: adapter keeps running", adapter.proc.poll() is None)
    finally:
        adapter.stop()


def test_stop_takes_service_down(work):
    mark = os.path.join(work, "stub-got-term")
    adapter = Adapter(work, "linger", extra=("--env", f"STUB_MARK={mark}"))
    try:
        adapter.logged("listening on @")
        client = adapter.connect()
        client.send(b"ping")
        answer = json.loads(client.recv(4096))
        check("long-running service: is up", alive(answer["pid"]))
        adapter.proc.send_signal(signal.SIGTERM)
        try:
            code = adapter.proc.wait(15)
        except subprocess.TimeoutExpired:
            code = None
        check("stopping the adapter: it exits cleanly", code == 0, str(code))
        check("stopping the adapter: the service was asked to end", os.path.exists(mark))
        check("stopping the adapter: the service is gone", wait_for(lambda: not alive(answer["pid"]), 5))
        check("stopping the adapter: the socket name is free again", name_is_free(adapter.name))
        client.close()
    finally:
        adapter.stop()


def test_adapter_killed(work):
    adapter = Adapter(work, "linger")
    try:
        adapter.logged("listening on @")
        client = adapter.connect()
        client.send(b"ping")
        answer = json.loads(client.recv(4096))
        adapter.proc.kill()
        adapter.proc.wait(5)
        check("adapter killed outright: the service does not live on",
              wait_for(lambda: not alive(answer["pid"]), 5))
        client.close()
        check("adapter killed outright: the socket name is free again",
              wait_for(lambda: name_is_free(adapter.name), 5))
    finally:
        adapter.stop()


def test_address_in_use(work):
    first = Adapter(work, "ok")
    try:
        first.logged("listening on @")
        second = Adapter(work, "ok", name=first.name)
        try:
            code = second.proc.wait(10)
        except subprocess.TimeoutExpired:
            code = None
        check("second copy on the same socket: refuses with a clear message",
              code == 1 and "already in use" in second.text(), f"exit {code}")
        second.stop()
    finally:
        first.stop()


def run_check(work, units, extra=()):
    unit_dir = os.path.join(work, f"units-{len(os.listdir(work))}")
    os.mkdir(unit_dir)
    for name, text in units.items():
        with open(os.path.join(unit_dir, name), "w") as handle:
            handle.write(text)
    done = subprocess.run([ADAPTER, "--check", "--unit-dir", unit_dir, "--daemon", STUB, *extra],
                          capture_output=True, text=True, timeout=20)
    return done.returncode, done.stdout + done.stderr


def test_unit_comparison(work):
    socket_unit = "[Unit]\nDescription=x\n[Socket]\nListenSequentialPacket=@easyanticheat_eos\n[Install]\nWantedBy=sockets.target\n"
    service_unit = (f"[Service]\nType=notify\nNotifyAccess=main\nNonBlocking=yes\n"
                    f"Environment=EAC_MODE_SERVICE=1\nExecStart={STUB}\n")
    code, out = run_check(work, {})
    check("--check without unit files: says nothing could be compared",
          code == 0 and "could not be compared" in out, out)
    code, out = run_check(work, {"easyanticheat_eos.socket": socket_unit,
                                 "easyanticheat_eos.service": service_unit})
    check("--check with matching unit files: reports agreement", code == 0 and "agree with" in out, out)
    check("--check lists unit settings it does not apply", "NotifyAccess=main" in out, out)
    different = {
        "easyanticheat_eos.socket": "[Socket]\nListenStream=@something_else\nAccept=yes\n",
        "easyanticheat_eos.service": "[Service]\nType=simple\nNonBlocking=no\n"
                                     "Environment=\"OTHER=2\"\nExecStart=-/opt/other/daemon --flag\n",
    }
    code, out = run_check(work, different)
    warnings = out.count("WARNING:")
    check("--check with differing unit files: warns about each difference",
          code == 1 and warnings >= 7, f"exit {code}, {warnings} warnings\n{out}")
    # A setting that is not there has systemd's default, which is not the adapter's.
    incomplete = {
        "easyanticheat_eos.socket": "[Unit]\nDescription=x\n[Socket]\n",
        "easyanticheat_eos.service": "[Service]\nEnvironment=EAC_MODE_SERVICE=1\n",
    }
    code, out = run_check(work, incomplete)
    check("--check with settings missing from the unit files: does not report agreement",
          code == 1 and "agree with" not in out, f"exit {code}\n{out}")
    check("--check names each missing setting",
          all(word in out for word in ("no Listen", "no ExecStart=", "no Type=", "no NonBlocking=")), out)
    code, out = run_check(work, {"easyanticheat_eos.socket": socket_unit,
                                 "easyanticheat_eos.service": f"[Service]\nEnvironment=EAC_MODE_SERVICE=1\nExecStart={STUB}\n"},
                          extra=("--service-type", "simple", "--nonblocking", "no"))
    check("--check accepts missing settings where systemd's default is what the adapter uses",
          code == 0 and "agree with" in out, f"exit {code}\n{out}")


STAND_INS = {
    "rc-service": 'echo "rc-service $*" >> "$LOG"\n'
                  'case "${2:-}" in\n'
                  '    status) [ -e "$STATE/started" ] ;;\n'
                  '    start|restart) : > "$STATE/started" ;;\n'
                  '    stop) rm -f "$STATE/started" ;;\n'
                  'esac\n',
    "rc-update": 'echo "rc-update $*" >> "$LOG"\n'
                 'case "${1:-}" in\n'
                 '    show) if [ -e "$STATE/enabled" ]; then echo " easyanticheat_eos | default"; fi ;;\n'
                 '    add) : > "$STATE/enabled" ;;\n'
                 '    del) rm -f "$STATE/enabled" ;;\n'
                 'esac\n',
    "pgrep": '[ -e "$STATE/daemon" ]\n',
    "pkill": 'echo "pkill $*" >> "$LOG"\nrm -f "$STATE/daemon"\n',
    "logger": 'echo "logger $*" >> "$LOG"\n',
    "id": 'if [ "${1:-}" = -u ]; then echo 0; else exec /usr/bin/id "$@"; fi\n',
}


class Sandbox:
    """A folder with stand-ins for the commands that would reach the system, and copies
    of the shell scripts whose fixed paths point into that folder."""

    def __init__(self, work, name):
        self.root = os.path.join(work, name)
        self.bin, self.state = os.path.join(self.root, "bin"), os.path.join(self.root, "state")
        self.log = os.path.join(self.root, "calls.log")
        for folder in (self.bin, self.state, os.path.join(self.root, "init.d"), os.path.join(self.root, "conf.d")):
            os.makedirs(folder)
        for command, body in STAND_INS.items():
            path = os.path.join(self.bin, command)
            with open(path, "w") as handle:
                handle.write(f"#!/bin/sh\nLOG='{self.log}'\nSTATE='{self.state}'\n{body}")
            os.chmod(path, 0o755)

    def copy(self, script, replacements):
        with open(os.path.join(ROOT, script)) as handle:
            text = handle.read()
        for old, new in replacements:
            if old not in text:
                sys.exit(f"selftest: {script} no longer contains {old!r}; the test has to follow the script")
            text = text.replace(old, new)
        path = os.path.join(self.root, script)
        with open(path, "w") as handle:
            handle.write(text)
        os.chmod(path, 0o755)
        return path

    def flag(self, name, present=True):
        path = os.path.join(self.state, name)
        if present:
            open(path, "w").close()
        elif os.path.exists(path):
            os.remove(path)

    def has(self, name):
        return os.path.exists(os.path.join(self.state, name))

    def calls(self, clear=True):
        try:
            with open(self.log) as handle:
                lines = [line for line in handle.read().splitlines() if not line.startswith("logger ")]
        except FileNotFoundError:
            lines = []
        if clear and os.path.exists(self.log):
            os.remove(self.log)
        return lines


def test_systemctl(work):
    box = Sandbox(work, "systemctl-sandbox")
    init = os.path.join(box.root, "init.d", "easyanticheat_eos")
    socket_unit = os.path.join(box.root, "easyanticheat_eos.socket")
    systemctl = box.copy("systemctl", [
        ("PATH=/usr/sbin:/usr/bin:/sbin:/bin", f"PATH={box.bin}:/usr/bin:/bin"),
        ('[ -x "/etc/init.d/$service" ]', f'[ -x "{box.root}/init.d/$service" ]'),
        ("socket_unit=/usr/lib/systemd/system/easyanticheat_eos.socket", f"socket_unit={socket_unit}"),
    ])

    def call(*args, cwd=None):
        done = subprocess.run([systemctl, *args], capture_output=True, text=True, timeout=20, cwd=cwd)
        return done.returncode, done.stdout.strip()

    unit = "easyanticheat_eos.socket"
    code, out = call("--version")
    check("systemctl stand-in: --version answers in systemctl's format", code == 0 and out.startswith("systemd 249 ("), out)
    check("systemctl stand-in: unknown command is refused", call("isolate", unit)[0] == 2)
    check("systemctl stand-in: other units are refused", call("start", "sshd.service")[0] == 2)
    check("systemctl stand-in: unknown option is refused", call("--user", "start", unit)[0] == 2)
    check("systemctl stand-in: a command without a unit is refused", call("stop")[0] == 2)
    check("systemctl stand-in: refusals reach nothing on the system", box.calls() == [])

    # Before the adapter is installed.
    check("systemctl stand-in: is-active says inactive when not installed", call("is-active", unit) == (3, "inactive"))
    check("systemctl stand-in: is-enabled says disabled when not installed", call("is-enabled", unit) == (1, "disabled"))
    check("systemctl stand-in: start fails clearly when not installed", call("start", unit)[0] == 4)
    check("systemctl stand-in: daemon-reload does nothing when not installed",
          call("daemon-reload")[0] == 0 and not box.has("started"))
    box.calls()

    # Installed. The forms are those read out of Epic's setup program.
    with open(init, "w") as handle:
        handle.write("#!/sbin/openrc-run\n")
    os.chmod(init, 0o755)
    check("systemctl stand-in: daemon-reload without Epic's socket unit starts nothing",
          call("daemon-reload")[0] == 0 and not box.has("started"))
    open(socket_unit, "w").close()
    code = call("daemon-reload")[0]
    check("systemctl stand-in: daemon-reload starts the socket once Epic's socket unit exists",
          code == 0 and box.has("started") and "rc-service easyanticheat_eos start" in box.calls(), str(code))
    check("systemctl stand-in: is-active says active for the started socket", call("is-active", unit) == (0, "active"))
    accepted = all(call("is-enabled", "--quiet", name)[0] in (0, 1)
                   for name in ("easyanticheat_eos.socket", "easyanticheat_eos.service", "easyanticheat_eos.*"))
    check("systemctl stand-in: accepts Epic's unit names, including the easyanticheat_eos.* pattern", accepted)
    with tempfile.TemporaryDirectory() as decoy:
        for name in ("easyanticheat_eos.log", "easyanticheat_eos.old"):
            open(os.path.join(decoy, name), "w").close()
        code = call("is-enabled", "easyanticheat_eos.*", cwd=decoy)[0]
    check("systemctl stand-in: the unit pattern is not expanded to file names", code in (0, 1), str(code))
    box.calls()

    # Stopping only Epic's service must leave the OpenRC service (the listening socket) alone.
    box.flag("daemon")
    code = call("--quiet", "stop", "easyanticheat_eos.service")[0]
    calls = box.calls()
    check("systemctl stand-in: stopping only Epic's service ends that program and nothing else",
          code == 0 and calls == ["pkill -TERM -x -f /usr/local/bin/easyanticheat_eos"] and box.has("started"),
          f"exit {code}, {calls}")
    code = call("stop", "easyanticheat_eos.*")[0]
    check("systemctl stand-in: stopping the socket stops the OpenRC service",
          code == 0 and not box.has("started") and "rc-service easyanticheat_eos stop" in box.calls(), str(code))
    code = call("enable", "--now", unit)[0]
    check("systemctl stand-in: enable --now adds it to the runlevel and starts it",
          code == 0 and box.has("enabled") and box.has("started"), str(code))
    check("systemctl stand-in: is-enabled says enabled afterwards", call("is-enabled", unit) == (0, "enabled"))

    done = subprocess.run([os.path.join(ROOT, "systemd-run"), "--user", "true"], capture_output=True, text=True,
                          env={**os.environ, "PATH": box.bin + ":" + os.environ.get("PATH", "/usr/bin:/bin")})
    check("systemd-run stand-in: refuses and says why", done.returncode == 1 and "not available" in done.stderr)


def test_uninstall(work):
    def uninstall(name, change_settings):
        box = Sandbox(work, name)
        script = box.copy("uninstall.sh", [
            ("base=/usr/local/libexec/eac-openrc", f"base={box.root}/libexec"),
            ("initd=/etc/init.d/easyanticheat_eos", f"initd={box.root}/init.d/easyanticheat_eos"),
            ("confd=/etc/conf.d/easyanticheat_eos", f"confd={box.root}/conf.d/easyanticheat_eos"),
        ])
        shutil.copy(os.path.join(ROOT, "easyanticheat_eos.confd"), box.root)
        os.makedirs(os.path.join(box.root, "libexec", "bin"))
        os.makedirs(os.path.join(box.root, "libexec", "lib"))
        for path in ("libexec/eac-activate", "libexec/bin/systemctl", "libexec/bin/systemd-run"):
            open(os.path.join(box.root, path), "w").close()
        shutil.copy(os.path.join(ROOT, "easyanticheat_eos.initd"), os.path.join(box.root, "init.d", "easyanticheat_eos"))
        os.chmod(os.path.join(box.root, "init.d", "easyanticheat_eos"), 0o755)
        settings = os.path.join(box.root, "conf.d", "easyanticheat_eos")
        shutil.copy(os.path.join(ROOT, "easyanticheat_eos.confd"), settings)
        if change_settings:
            with open(settings, "a") as handle:
                handle.write('EAC_READY_TIMEOUT="120"\n')
        done = subprocess.run(["sh", script], capture_output=True, text=True, timeout=20,
                              env={**os.environ, "PATH": box.bin + ":" + os.environ.get("PATH", "/usr/bin:/bin")})
        return box, settings, done

    box, settings, done = uninstall("uninstall-plain", change_settings=False)
    check("uninstall: removes the adapter and the settings file it installed",
          done.returncode == 0 and not os.path.exists(settings)
          and not os.path.exists(os.path.join(box.root, "init.d", "easyanticheat_eos"))
          and not os.path.exists(os.path.join(box.root, "libexec")), done.stdout + done.stderr)
    box, settings, done = uninstall("uninstall-changed", change_settings=True)
    check("uninstall: keeps a settings file that was changed, and says so",
          done.returncode == 0 and os.path.exists(settings) and "Kept" in done.stdout, done.stdout + done.stderr)
    check("uninstall: stops and disables through OpenRC only",
          box.calls() == ["rc-service easyanticheat_eos stop", "rc-update del easyanticheat_eos default"])


def test_syntax():
    for script in ("systemctl", "systemd-run", "easyanticheat_eos.initd", "install.sh", "uninstall.sh"):
        done = subprocess.run(["sh", "-n", os.path.join(ROOT, script)], capture_output=True, text=True)
        check(f"shell syntax: {script}", done.returncode == 0, done.stderr)


def main():
    if os.geteuid() == 0:
        sys.exit("Run the self-test as a normal user, not as root.")
    # Socket paths must be short, so prefer the user's runtime folder (/run/user/<uid>).
    base = os.environ.get("XDG_RUNTIME_DIR")
    base = base if base and os.path.isdir(base) and os.access(base, os.W_OK) else None
    with tempfile.TemporaryDirectory(prefix="eac-openrc-selftest-", dir=base) as work:
        for test in (test_activation, test_early_exit, test_ready_timeout,
                     test_stop_takes_service_down, test_adapter_killed, test_address_in_use,
                     test_unit_comparison):
            test(work)
        test_systemctl(work)
        test_uninstall(work)
        test_syntax()
    failed = [name for name, ok in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
