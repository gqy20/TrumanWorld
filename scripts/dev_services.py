"""Run project development services without a Unix shell."""

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import ExitStack, suppress
from datetime import datetime
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
DOCKER = ["docker", "compose"]
SERVICES = ("backend-dev", "frontend-dev", "dev-services")


def check_ports(ports):
    with ExitStack() as stack:
        for port in ports:
            for family, host in [(socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")]:
                if family == socket.AF_INET6 and not socket.has_ipv6:
                    continue
                try:
                    sock = stack.enter_context(socket.socket(family))
                    if family == socket.AF_INET6:
                        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                    if WINDOWS:
                        sock.setsockopt(
                            socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1
                        )
                    else:
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    sock.bind((host, port))
                    sock.listen()
                except OSError as exc:
                    raise RuntimeError(
                        f"端口 {port} 不可用，未停止任何进程。{exc}"
                    ) from exc
            print(f"端口 {port} 可用")


def stop_request(process):
    return ROOT / "logs" / f".stop-{process.pid}-{int(process.create_time() * 1000)}"


def request_stop(ports):
    # Only our supervisor consumes the request. Never send a signal to a listener PID.
    requests = set()
    for conn in psutil.net_connections(kind="tcp"):
        if conn.status != psutil.CONN_LISTEN or conn.laddr.port not in ports:
            continue
        for parent in psutil.Process(conn.pid).parents() if conn.pid else ():
            args = parent.cmdline()
            if (
                len(args) >= 3
                and args[-1] in SERVICES
                and (Path(parent.cwd()) / args[-2]).resolve()
                == Path(__file__).resolve()
            ):
                requests.add(stop_request(parent))
                break
        else:
            raise RuntimeError(
                f"端口 {conn.laddr.port} 不属于当前工作树的开发服务，拒绝停止"
            )
    for path in requests:
        path.touch(exist_ok=False)
    deadline = time.monotonic() + 12
    while any(path.exists() for path in requests) and time.monotonic() < deadline:
        time.sleep(0.1)
    check_ports(ports)


def command(name, backend, frontend, reload):
    env = os.environ.copy()
    if name == "backend":
        for key in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"):
            env.pop(key, None)
        args = [sys.executable, "-m", "uvicorn", "app.main:app"]
        if reload:
            args += [
                "--reload",
                "--reload-dir",
                "app",
                "--reload-exclude",
                "app/cli/**",
            ]
        if WINDOWS:
            args += ["--loop", "app.infra.event_loop:new_event_loop"]
        args += ["--host", "127.0.0.1", "--port", str(backend)]
    elif name == "frontend":
        env["INTERNAL_API_BASE_URL"] = f"http://127.0.0.1:{backend}/api"
        args = [
            shutil.which("pnpm") or "pnpm",
            "dev",
            "--port",
            str(frontend),
            "--hostname",
            "0.0.0.0",
        ]
    else:
        return DOCKER + ["up", "--build", "--no-color"], ROOT, env
    return args, ROOT / name, env


def tee(stream, logs):
    with stream:
        for line in stream:
            print(line, end="", flush=True)
            for name, log in logs.items():
                if len(logs) == 1 or name in line.partition("|")[0]:
                    log.write(line)


def shutdown(proc):
    if proc.poll() is not None:
        return
    with suppress(psutil.NoSuchProcess, ProcessLookupError):
        children = psutil.Process(proc.pid).children(recursive=True)
        with suppress(OSError):
            if WINDOWS:
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(proc.pid, signal.SIGINT)
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
        for child in reversed(children):
            with suppress(psutil.NoSuchProcess):
                child.kill()
    proc.wait()


def run(names, backend, frontend, reload=False):
    docker = names == ["docker"]
    prefix = "docker" if docker else "dev"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    stop = stop_request(psutil.Process())
    stop.parent.mkdir(parents=True, exist_ok=True)
    options = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if WINDOWS
        else {"start_new_session": True}
    )
    processes = []
    interrupted = threading.Event()

    def interrupt(*_):
        interrupted.set()

    with ExitStack() as stack:
        for sig in [signal.SIGINT, signal.SIGTERM] + (
            [signal.SIGBREAK] if WINDOWS else []
        ):
            stack.callback(signal.signal, sig, signal.signal(sig, interrupt))
        stack.callback(stop.unlink, missing_ok=True)
        for name in names:
            args, cwd, env = command(name, backend, frontend, reload)
            logs = {}
            for role in ["backend", "frontend"] if docker else [name]:
                path = stop.parent / f"{prefix}_{stamp}_{role}.log"
                print(f"{role} 日志 {path}", flush=True)
                logs[role] = stack.enter_context(
                    path.open("x", encoding="utf8", buffering=1)
                )
            proc = subprocess.Popen(
                args,
                cwd=cwd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf8",
                errors="replace",
                **options,
            )
            processes.append(proc)
            reader = threading.Thread(target=tee, args=(proc.stdout, logs), daemon=True)
            reader.start()
            stack.callback(reader.join, 2)
            stack.callback(shutdown, proc)
        print("按 Ctrl+C 停止服务", flush=True)
        while not interrupted.wait(0.1):
            for proc in processes:
                if proc.poll() is not None:
                    return proc.returncode
            if stop.exists():
                return 0
        return 130


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            *SERVICES,
            "check-ports",
            "frontend-clean-port",
            "kill-ports",
            "docker-dev",
            "docker-down",
            "docker-clean",
        ),
    )
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    action = args.action
    if action in ("kill-ports", "docker-clean") and not args.confirm:
        parser.error(f"请显式指定 make {action} APPLY=1")
    if action in ("docker-clean", "docker-down"):
        extra = ["-v", "--remove-orphans"] if action == "docker-clean" else []
        return subprocess.call(DOCKER + ["down", *extra], cwd=ROOT)
    if action == "docker-dev":
        return run(["docker"], None, None)
    backend = int(os.getenv("BACKEND_PORT", "18080"))
    frontend = int(os.getenv("FRONTEND_PORT", "13000"))
    ports = {"backend": backend, "frontend": frontend}
    if not all(1 <= port <= 65535 for port in ports.values()):
        parser.error("端口应在 1 到 65535 之间")
    if action == "kill-ports":
        request_stop(ports.values())
        return 0
    names = (
        [action.split("-")[0]]
        if action.startswith(("backend-", "frontend-"))
        else list(ports)
    )
    check_ports([ports[name] for name in names])
    if action in SERVICES:
        return run(names, backend, frontend, reload=action == "backend-dev")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, psutil.Error) as error:
        sys.exit(str(error))
