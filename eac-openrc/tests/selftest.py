#!/usr/bin/python3 -I
"""Mechanical self-test for the eac-openrc adapter.  Run as a normal user:

    ./tests/selftest.py

It uses a stand-in for Epic's service (tests/stub-daemon) and its own socket
names, so it touches neither the real service nor the system.  It shows that
the activation mechanics work.  It cannot show that Epic's real service accepts
them, or which systemctl commands Epic's installer really uses.
"""
import json
import os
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


def test_systemctl():
    def call(*args):
        done = subprocess.run([SYSTEMCTL, *args], capture_output=True, text=True, timeout=20)
        return done.returncode, done.stdout.strip()

    unit = "easyanticheat_eos.socket"
    installed = os.path.exists("/etc/init.d/easyanticheat_eos")
    code, out = call("--version")
    check("systemctl stand-in: --version answers in systemctl's format", code == 0 and out.startswith("systemd 249 ("), out)
    check("systemctl stand-in: daemon-reload succeeds", call("daemon-reload")[0] == 0)
    check("systemctl stand-in: unknown command is refused", call("isolate", unit)[0] == 2)
    check("systemctl stand-in: other units are refused", call("start", "sshd.service")[0] == 2)
    check("systemctl stand-in: unknown option is refused", call("--user", "start", unit)[0] == 2)
    # The forms read out of Epic's setup program. Only commands that change nothing are tried.
    accepted = all(call("is-enabled", "--quiet", name)[0] in (0, 1)
                   for name in ("easyanticheat_eos.socket", "easyanticheat_eos.service", "easyanticheat_eos.*"))
    check("systemctl stand-in: accepts Epic's unit names, including the easyanticheat_eos.* pattern", accepted)
    with tempfile.TemporaryDirectory() as decoy:
        for name in ("easyanticheat_eos.log", "easyanticheat_eos.old"):
            open(os.path.join(decoy, name), "w").close()
        done = subprocess.run([SYSTEMCTL, "is-enabled", "easyanticheat_eos.*"], cwd=decoy,
                              capture_output=True, text=True, timeout=20)
    check("systemctl stand-in: the unit pattern is not expanded to file names", done.returncode in (0, 1),
          done.stderr)
    check("systemctl stand-in: a command without a unit is refused", call("stop")[0] == 2)
    # Stopping only Epic's service must leave the OpenRC service (the listening socket) alone.
    before = subprocess.run(["rc-service", "easyanticheat_eos", "status"], capture_output=True).returncode
    code = call("--quiet", "stop", "easyanticheat_eos.service")[0]
    after = subprocess.run(["rc-service", "easyanticheat_eos", "status"], capture_output=True).returncode
    check("systemctl stand-in: stopping only Epic's service leaves the socket's OpenRC service as it was",
          code == 0 and before == after, f"exit {code}, status {before} -> {after}")
    done = subprocess.run([os.path.join(ROOT, "systemd-run"), "--user", "true"], capture_output=True, text=True)
    check("systemd-run stand-in: refuses and says why", done.returncode == 1 and "not available" in done.stderr)
    if installed:
        print("SKIP  systemctl stand-in: not-installed answers (the service is installed on this system)")
    else:
        check("systemctl stand-in: is-active says inactive when not installed", call("is-active", unit) == (3, "inactive"))
        check("systemctl stand-in: is-enabled says disabled when not installed", call("is-enabled", unit) == (1, "disabled"))
        check("systemctl stand-in: start fails clearly when not installed", call("start", unit)[0] == 4)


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
        test_systemctl()
        test_syntax()
    failed = [name for name, ok in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
