from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from backend.settings import TOKEN_PATH, Settings
from backend.storage import (
    finish_ingestion_run,
    get_active_tracked_users,
    initialize_database,
    start_ingestion_run,
    summarize_database,
    update_tracked_user_poll_state,
    upsert_tracked_user,
)
from backend.x_client import XApiError, XClient
from backend.x_ingestion import store_timeline_payload


@dataclass(frozen=True)
class UserPollResult:
    handle: str
    status: str
    posts_seen: int
    posts_saved: int
    mentions_saved: int
    notes: str


@dataclass(frozen=True)
class PollRunResult:
    users: list[UserPollResult]
    summary: dict[str, int]


def load_user_access_token() -> str:
    if not TOKEN_PATH.exists():
        return ""
    tokens = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    return str(tokens.get("access_token", "")).strip()


def get_x_access_token(settings: Settings) -> str:
    return load_user_access_token() or settings.x_bearer_token


def parse_handles(value: str) -> tuple[str, ...]:
    return tuple(handle.strip().lstrip("@") for handle in value.split(",") if handle.strip())


def ensure_configured_users(connection: sqlite3.Connection, client: XClient, handles: tuple[str, ...]) -> None:
    existing_handles = {
        str(row["handle"]).lower()
        for row in get_active_tracked_users(connection)
    }
    for handle in handles:
        if handle.lower() in existing_handles:
            continue
        resolved = client.resolve_username(handle)
        user = resolved.get("data") or {}
        if user.get("id"):
            upsert_tracked_user(connection, user)


def poll_once(
    connection: sqlite3.Connection,
    *,
    client: XClient,
    handles: tuple[str, ...],
    max_results: int,
    ignore_since_id: bool = False,
) -> PollRunResult:
    initialize_database(connection)
    ensure_configured_users(connection, client, handles)
    connection.commit()

    users = get_active_tracked_users(connection)
    results: list[UserPollResult] = []

    for user in users:
        handle = str(user["handle"])
        run_id = start_ingestion_run(connection, source="x_timeline_poll", handle=handle)
        posts_seen = 0
        posts_saved = 0
        mentions_saved = 0
        status = "completed"
        notes = ""

        try:
            since_id = None if ignore_since_id else user["last_seen_x_post_id"]
            payload = client.fetch_user_timeline(
                str(user["x_user_id"]),
                max_results=max_results,
                since_id=since_id,
            )
            posts_seen, posts_saved, mentions_saved = store_timeline_payload(
                connection,
                tracked_user_id=int(user["id"]),
                payload=payload,
            )
            meta = payload.get("meta") or {}
            update_tracked_user_poll_state(
                connection,
                tracked_user_id=int(user["id"]),
                newest_x_post_id=meta.get("newest_id"),
            )
            notes = f"asset_mentions_saved={mentions_saved}; since_id={since_id or ''}"
        except XApiError as error:
            status = "failed"
            notes = f"{error}; {error.body[:500]}"
        finally:
            finish_ingestion_run(
                connection,
                run_id=run_id,
                status=status,
                posts_seen=posts_seen,
                posts_saved=posts_saved,
                notes=notes,
            )
            connection.commit()

        results.append(
            UserPollResult(
                handle=handle,
                status=status,
                posts_seen=posts_seen,
                posts_saved=posts_saved,
                mentions_saved=mentions_saved,
                notes=notes,
            )
        )

    return PollRunResult(users=results, summary=summarize_database(connection))
