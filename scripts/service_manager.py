from __future__ import annotations

import argparse
import ctypes
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.settings import LOCAL_DIR, PROJECT_ROOT
from backend.storage import connect_db, get_service_heartbeats, initialize_database, upsert_service_heartbeat


@dataclass(frozen=True)
class Service:
    name: str
    command: tuple[str, ...]
    heartbeat_name: str | None = None

    @property
    def pid_path(self) -> Path:
        return LOCAL_DIR / f"{self.name}.pid"

    @property
    def log_path(self) -> Path:
        return LOCAL_DIR / f"{self.name}.log"

    @property
    def err_path(self) -> Path:
        return LOCAL_DIR / f"{self.name}.err.log"


def service_definitions() -> dict[str, Service]:
    python = sys.executable
    dashboard_host = os.getenv("DASHBOARD_HOST", "127.0.0.1")
    dashboard_port = os.getenv("DASHBOARD_PORT", "8000")
    return {
        "dashboard_server": Service(
            name="dashboard_server",
            heartbeat_name=None,
            command=(
                python,
                "scripts/dashboard_server.py",
                "--host",
                dashboard_host,
                "--port",
                dashboard_port,
            ),
        ),
        "x_poll_loop": Service(
            name="x_poll_loop",
            heartbeat_name="x_poll_loop",
            command=(
                python,
                "scripts/x_poll_loop.py",
                "--interval-seconds",
                os.getenv("X_POLL_INTERVAL_SECONDS", "180"),
                "--max-results",
                os.getenv("X_POLL_MAX_RESULTS", "10"),
            ),
        ),
        "asset_resolution_loop": Service(
            name="asset_resolution_loop",
            heartbeat_name="asset_resolution_loop",
            command=(
                python,
                "scripts/asset_resolution_loop.py",
                "--cycles",
                "0",
                "--limit",
                os.getenv("ASSET_RESOLUTION_LIMIT", "5"),
                "--sleep-seconds",
                os.getenv("ASSET_RESOLUTION_SLEEP_SECONDS", "5"),
                "--interval-seconds",
                os.getenv("ASSET_RESOLUTION_INTERVAL_SECONDS", "1800"),
            ),
        ),
        "market_price_loop": Service(
            name="market_price_loop",
            heartbeat_name="market_price_loop",
            command=(
                python,
                "scripts/market_price_loop.py",
                "--cycles",
                "0",
                "--reference-limit",
                os.getenv("MARKET_REFERENCE_LIMIT", "3"),
                "--current-limit",
                os.getenv("MARKET_CURRENT_LIMIT", "3"),
                "--sleep-seconds",
                os.getenv("MARKET_SLEEP_SECONDS", "15"),
                "--interval-seconds",
                os.getenv("MARKET_INTERVAL_SECONDS", "900"),
                "--failure-retry-hours",
                os.getenv("MARKET_FAILURE_RETRY_HOURS", "24"),
            ),
        ),
        "thesis_update_loop": Service(
            name="thesis_update_loop",
            heartbeat_name="thesis_update_loop",
            command=(
                python,
                "scripts/thesis_update_loop.py",
                "--cycles",
                "0",
                "--limit",
                os.getenv("THESIS_LIMIT", "20"),
                "--candidate-limit",
                os.getenv("THESIS_CANDIDATE_LIMIT", "150"),
                "--evidence-limit",
                os.getenv("THESIS_EVIDENCE_LIMIT", "25"),
                "--interval-seconds",
                os.getenv("THESIS_INTERVAL_SECONDS", "900"),
            ),
        ),
    }


def pid_is_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        process_query_limited_information = 0x1000
        still_active = 259
        handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == still_active
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (FileNotFoundError, ValueError):
        return None


def start_service(service: Service) -> str:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    existing_pid = read_pid(service.pid_path)
    if existing_pid and pid_is_running(existing_pid):
        return f"{service.name}: already running pid={existing_pid}"

    stdout = service.log_path.open("a", encoding="utf-8")
    stderr = service.err_path.open("a", encoding="utf-8")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen(
        service.command,
        cwd=PROJECT_ROOT,
        stdout=stdout,
        stderr=stderr,
        stdin=subprocess.DEVNULL,
        start_new_session=os.name != "nt",
        creationflags=creationflags,
    )
    stdout.close()
    stderr.close()
    service.pid_path.write_text(str(process.pid), encoding="utf-8")
    return f"{service.name}: started pid={process.pid}"


def stop_service(service: Service, *, timeout_seconds: float = 8.0) -> str:
    pid = read_pid(service.pid_path)
    if not pid:
        return f"{service.name}: no pid file"
    if not pid_is_running(pid):
        service.pid_path.unlink(missing_ok=True)
        return f"{service.name}: stale pid removed"

    try:
        if os.name == "nt":
            os.kill(pid, signal.SIGTERM)
        else:
            os.kill(pid, signal.SIGTERM)
    except OSError as error:
        if os.name != "nt":
            return f"{service.name}: stop failed pid={pid}: {error}"
        result = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return f"{service.name}: stop failed pid={pid}: {error}; taskkill={result.stderr.strip() or result.stdout.strip()}"

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if not pid_is_running(pid):
            service.pid_path.unlink(missing_ok=True)
            return f"{service.name}: stopped pid={pid}"
        time.sleep(0.2)

    try:
        os.kill(pid, signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM)
    except OSError:
        pass
    service.pid_path.unlink(missing_ok=True)
    return f"{service.name}: killed pid={pid}"


def heartbeat_map() -> dict[str, dict[str, object]]:
    with connect_db() as connection:
        initialize_database(connection)
        return {
            str(row["name"]): {key: row[key] for key in row.keys()}
            for row in get_service_heartbeats(connection)
        }


def mark_heartbeat(service: Service, status: str, *, last_error: str | None = None) -> None:
    if not service.heartbeat_name:
        return
    with connect_db() as connection:
        initialize_database(connection)
        upsert_service_heartbeat(
            connection,
            name=service.heartbeat_name,
            status=status,
            last_error=last_error,
            metadata={"managed_by": "service_manager"},
        )
        connection.commit()


def status_service(service: Service, heartbeats: dict[str, dict[str, object]]) -> str:
    pid = read_pid(service.pid_path)
    process_state = "running" if pid and pid_is_running(pid) else "stopped"
    heartbeat = heartbeats.get(service.heartbeat_name or "")
    if heartbeat:
        error_suffix = f"; error={heartbeat['last_error']}" if heartbeat["last_error"] else ""
        return (
            f"{service.name}: {process_state}"
            f"{f' pid={pid}' if pid else ''}; heartbeat={heartbeat['status']}"
            f"; last={heartbeat['last_heartbeat_at'] or ''}"
            f"{error_suffix}"
        )
    return f"{service.name}: {process_state}{f' pid={pid}' if pid else ''}"


def selected_services(names: list[str]) -> list[Service]:
    services = service_definitions()
    if not names or "all" in names:
        return list(services.values())
    selected: list[Service] = []
    for name in names:
        if name not in services:
            raise SystemExit(f"Unknown service: {name}. Options: {', '.join(services)}")
        selected.append(services[name])
    return selected


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start, stop, restart, and inspect local dashboard services.")
    parser.add_argument("action", choices=["start", "stop", "restart", "status"])
    parser.add_argument("services", nargs="*", help="Service names, or all. Defaults to all.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    services = selected_services(args.services)

    if args.action == "status":
        heartbeats = heartbeat_map()
        for service in services:
            print(status_service(service, heartbeats))
        return 0

    if args.action == "stop":
        for service in reversed(services):
            result = stop_service(service)
            print(result)
            mark_heartbeat(service, "stopped")
        return 0

    if args.action == "start":
        for service in services:
            print(start_service(service))
        return 0

    if args.action == "restart":
        for service in reversed(services):
            print(stop_service(service))
        for service in services:
            print(start_service(service))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
