import importlib.util
import io
import os
import signal
import socket
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/dev_services.py"
spec = importlib.util.spec_from_file_location("dev_services", SCRIPT)
assert spec and spec.loader
dev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)


def test_environment_and_reload(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "test")
    monkeypatch.setenv("TRUMANWORLD_DATABASE_URL", "local")
    args, cwd, env = dev.command("backend", 18081, 13001, True)
    assert cwd.name == "backend" and "--reload" in args and args[-1] == "18081"
    assert ("--loop" in args) == dev.WINDOWS
    assert "ANTHROPIC_AUTH_TOKEN" not in env
    assert env["TRUMANWORLD_DATABASE_URL"] == "local"
    assert "--reload" not in dev.command("backend", 18081, 13001, False)[0]
    args, cwd, env = dev.command("frontend", 18081, 13001, False)
    assert "13001" in args and cwd.name == "frontend"
    assert env["INTERNAL_API_BASE_URL"] == "http://127.0.0.1:18081/api"
    assert os.environ["ANTHROPIC_AUTH_TOKEN"] == "test"


@pytest.mark.parametrize("action", ["kill-ports", "docker-clean"])
def test_requires_confirmation(action, monkeypatch):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), action])
    monkeypatch.setattr(subprocess, "call", lambda *a, **kw: pytest.fail("unexpected Docker call"))
    monkeypatch.setattr(dev, "request_stop", lambda *a: pytest.fail("unexpected stop"))
    with pytest.raises(SystemExit, match="2"):
        dev.main()


def test_external_listener_and_next_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    lock = tmp_path / "frontend/.next/dev/lock"
    lock.parent.mkdir(parents=True)
    lock.write_bytes(b"locked")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        monkeypatch.setenv("FRONTEND_PORT", str(port))
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), "frontend-clean-port"])
        with pytest.raises(RuntimeError, match=str(port)):
            dev.main()
        with pytest.raises((RuntimeError, dev.psutil.AccessDenied)):
            dev.request_stop([port])
        assert sock.getsockname()[1] == port
    assert dev.main() == 0
    assert lock.read_bytes() == b"locked"


def test_compose_log_routing():
    logs = {role: io.StringIO() for role in ("backend", "frontend")}
    dev.tee(io.StringIO("backend-1 | frontend\nfrontend-1 | backend\n"), logs)
    assert logs["backend"].getvalue() == "backend-1 | frontend\n"
    assert logs["frontend"].getvalue() == "frontend-1 | backend\n"


def test_service_failure_stops_sibling_and_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(dev, "ROOT", tmp_path)

    def command(name, *_):
        code = (
            "import time,os; print(os.getpid(),flush=True); time.sleep(30)"
            if name == "backend"
            else "import time; time.sleep(.5); raise SystemExit(17)"
        )
        return [sys.executable, "-c", code], tmp_path, os.environ.copy()

    monkeypatch.setattr(dev, "command", command)
    assert dev.run(["backend", "frontend"], 1, 2) == 17
    pid = int(next((tmp_path / "logs").glob("*_backend.log")).read_text().splitlines()[0])
    assert not dev.psutil.pid_exists(pid)


def test_interrupt_stops_service(tmp_path, monkeypatch):
    monkeypatch.setattr(dev, "ROOT", tmp_path)

    def command(*_):
        signal.raise_signal(signal.SIGINT)
        return [sys.executable, "-c", "import time; time.sleep(30)"], tmp_path, os.environ.copy()

    monkeypatch.setattr(dev, "command", command)
    assert dev.run(["backend"], 1, 2) == 130


@pytest.mark.skipif(sys.platform == "darwin", reason="system TCP inventory requires root on macOS")
def test_stop_owned_listener(tmp_path):
    # Run the real supervisor with a small local stand-in for uvicorn.
    script = tmp_path / "scripts/dev_services.py"
    script.parent.mkdir()
    script.write_bytes(SCRIPT.read_bytes())
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / "uvicorn.py").write_text(
        "import socket,sys,time\n"
        "s=socket.socket()\n"
        "s.bind(('127.0.0.1', int(sys.argv[-1])))\n"
        "s.listen()\n"
        "print('ready', flush=True)\n"
        "time.sleep(20)\n"
    )
    with socket.socket() as sock, socket.socket() as other:
        sock.bind(("127.0.0.1", 0))
        other.bind(("127.0.0.1", 0))
        env = dict(
            os.environ,
            BACKEND_PORT=str(sock.getsockname()[1]),
            FRONTEND_PORT=str(other.getsockname()[1]),
        )
    with subprocess.Popen(
        [sys.executable, str(script), "backend-dev"],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.PIPE,
        encoding="utf8",
    ) as proc:
        assert proc.stdout
        try:
            assert any(line.strip() == "ready" for line in proc.stdout)
            subprocess.run(
                [sys.executable, str(script), "kill-ports", "--confirm"],
                cwd=tmp_path,
                env=env,
                timeout=18,
                check=True,
            )
            assert proc.wait(timeout=5) == 0
        finally:
            if proc.poll() is None:
                dev.shutdown(proc)
