from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from scripts.service_manager import heartbeat_map, pid_is_running, read_pid, selected_services, start_service, status_service


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Keep local dashboard services running.")
    parser.add_argument("--interval-seconds", type=float, default=60.0)
    parser.add_argument("--cycles", type=int, default=0, help="Number of supervisor checks. 0 means forever.")
    parser.add_argument("services", nargs="*", help="Service names, or all. Defaults to all.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    services = selected_services(args.services)
    cycle = 0
    print("Starting service supervisor.", flush=True)
    try:
        while args.cycles == 0 or cycle < args.cycles:
            cycle += 1
            print(f"\nSupervisor cycle {cycle}", flush=True)
            for service in services:
                pid = read_pid(service.pid_path)
                if pid and pid_is_running(pid):
                    print(f"  ok: {service.name} pid={pid}", flush=True)
                    continue
                print(f"  restarting: {service.name}", flush=True)
                print(f"  {start_service(service)}", flush=True)

            heartbeats = heartbeat_map()
            for service in services:
                print(f"  {status_service(service, heartbeats)}", flush=True)

            if args.cycles == 0 or cycle < args.cycles:
                time.sleep(max(args.interval_seconds, 5.0))
    except KeyboardInterrupt:
        print("\nSupervisor stopped.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
