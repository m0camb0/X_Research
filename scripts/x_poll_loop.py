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

from backend.settings import load_settings
from backend.storage import connect_db, initialize_database, upsert_service_heartbeat, utc_now
from backend.x_client import XClient
from backend.x_polling import get_x_access_token, parse_handles, poll_once


SERVICE_NAME = "x_poll_loop"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Continuously poll tracked X users.")
    parser.add_argument("--interval-seconds", type=int, default=180, help="Delay between polling cycles.")
    parser.add_argument("--max-results", type=int, default=20, help="Posts per user timeline request.")
    parser.add_argument("--handles", default="", help="Comma-separated handle override.")
    parser.add_argument("--cycles", type=int, default=0, help="Number of cycles to run. 0 means forever.")
    parser.add_argument("--ignore-since-id", action="store_true", help="Fetch latest posts even if a last_seen id is stored.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = load_settings()
    token = get_x_access_token(settings)
    if not token:
        print("Missing token. Add X_BEARER_TOKEN to .env or run scripts/x_oauth_login.py first.")
        return 1

    handles = parse_handles(args.handles or ",".join(settings.x_tracked_handles))
    client = XClient(bearer_token=token)
    started_at = utc_now()
    cycle = 0
    write_heartbeat = args.cycles == 0

    print(f"Starting {SERVICE_NAME}; interval={args.interval_seconds}s; handles={','.join(handles)}")

    with connect_db() as connection:
        initialize_database(connection)
        if write_heartbeat:
            upsert_service_heartbeat(
                connection,
                name=SERVICE_NAME,
                status="running",
                last_started_at=started_at,
                metadata={"interval_seconds": args.interval_seconds, "max_results": args.max_results, "handles": handles},
            )
            connection.commit()

    try:
        while True:
            cycle += 1
            cycle_started = utc_now()
            print(f"\nCycle {cycle} at {cycle_started}")
            try:
                with connect_db() as connection:
                    result = poll_once(
                        connection,
                        client=client,
                        handles=handles,
                        max_results=args.max_results,
                        ignore_since_id=args.ignore_since_id,
                    )
                    if write_heartbeat:
                        upsert_service_heartbeat(
                            connection,
                            name=SERVICE_NAME,
                            status="running",
                            metadata={
                                "interval_seconds": args.interval_seconds,
                                "max_results": args.max_results,
                                "handles": handles,
                                "cycle": cycle,
                                "summary": result.summary,
                            },
                        )
                        connection.commit()

                for user_result in result.users:
                    print(
                        f"  @{user_result.handle}: {user_result.status}; "
                        f"saw {user_result.posts_seen}, saved/updated {user_result.posts_saved}, "
                        f"mentions {user_result.mentions_saved}"
                    )
            except Exception as error:
                print(f"  cycle failed: {error}")
                if write_heartbeat:
                    with connect_db() as connection:
                        initialize_database(connection)
                        upsert_service_heartbeat(
                            connection,
                            name=SERVICE_NAME,
                            status="error",
                            last_error=str(error),
                            metadata={"cycle": cycle},
                        )
                        connection.commit()

            if args.cycles and cycle >= args.cycles:
                break
            time.sleep(max(args.interval_seconds, 5))
    except KeyboardInterrupt:
        print("\nStopping poll loop.")
    finally:
        if write_heartbeat:
            with connect_db() as connection:
                initialize_database(connection)
                upsert_service_heartbeat(
                    connection,
                    name=SERVICE_NAME,
                    status="stopped",
                    metadata={"cycle": cycle},
                )
                connection.commit()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
