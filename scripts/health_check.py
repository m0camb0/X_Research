from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.dashboard_repository import get_asset_review_queue
from backend.storage import connect_db, initialize_database, summarize_database
from scripts.service_manager import heartbeat_map, pid_is_running, read_pid, selected_services, status_service


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check dashboard service and data health.")
    parser.add_argument("--dashboard-url", default="http://127.0.0.1:8000/")
    parser.add_argument("--review-warning-threshold", type=int, default=25)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    ok = True
    services = selected_services(["all"])
    heartbeats = heartbeat_map()

    print("Services:")
    for service in services:
        pid = read_pid(service.pid_path)
        running = bool(pid and pid_is_running(pid))
        ok = ok and running
        print(f"  {status_service(service, heartbeats)}")

    print("\nDashboard:")
    try:
        response = httpx.get(args.dashboard_url, timeout=5.0)
        print(f"  {args.dashboard_url} -> {response.status_code}")
        ok = ok and response.status_code == 200
    except httpx.HTTPError as error:
        print(f"  {args.dashboard_url} -> {error}")
        ok = False

    with connect_db() as connection:
        initialize_database(connection)
        summary = summarize_database(connection)
        review_queue = get_asset_review_queue(connection, limit=max(args.review_warning_threshold + 1, 1000))

    print("\nData:")
    for key in ["tracked_users", "x_posts", "x_post_context", "assets", "asset_mentions", "user_asset_reference_prices"]:
        print(f"  {key}: {summary[key]}")
    print(f"  review_queue: {len(review_queue)}")
    if len(review_queue) > args.review_warning_threshold:
        print(f"  warning: review queue is above threshold {args.review_warning_threshold}")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
