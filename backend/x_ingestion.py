from __future__ import annotations

import sqlite3
from typing import Any

from backend.asset_extraction import extract_cashtags
from backend.storage import (
    upsert_asset,
    upsert_asset_mention,
    upsert_post,
    upsert_post_context,
    utc_now,
)


def classify_post(post: dict[str, Any]) -> str:
    refs = post.get("referenced_tweets") or []
    ref_types = {ref.get("type") for ref in refs}
    if "retweeted" in ref_types:
        return "retweet"
    if "replied_to" in ref_types:
        return "reply"
    if "quoted" in ref_types:
        return "quote"
    return "original"


def included_tweets_by_id(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    included = payload.get("includes", {}).get("tweets", [])
    return {str(tweet["id"]): tweet for tweet in included if "id" in tweet}


def included_users_by_id(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    included = payload.get("includes", {}).get("users", [])
    return {str(user["id"]): user for user in included if "id" in user}


def _parent_author_handle(parent: dict[str, Any], users_by_id: dict[str, dict[str, Any]]) -> str:
    author_id = str(parent.get("author_id") or "")
    if not author_id:
        return ""
    user = users_by_id.get(author_id) or {}
    return str(user.get("username") or "")


def store_asset_mentions_for_text(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    x_post_id: str,
    created_at_x: str | None,
    text: str,
    mention_source: str,
    confidence: float,
) -> int:
    count = 0
    for mention in extract_cashtags(text, confidence=confidence):
        asset_id = upsert_asset(connection, mention.symbol)
        upsert_asset_mention(
            connection,
            x_post_id=x_post_id,
            tracked_user_id=tracked_user_id,
            asset_id=asset_id,
            mention=mention,
            mention_source=mention_source,
            created_at_x=created_at_x,
        )
        count += 1
    return count


def store_timeline_payload(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    payload: dict[str, Any],
    include_context_mentions: bool = True,
) -> tuple[int, int, int]:
    posts = payload.get("data") or []
    tweets_by_id = included_tweets_by_id(payload)
    users_by_id = included_users_by_id(payload)
    fetched_at = utc_now()

    posts_saved = 0
    mentions_saved = 0

    for post in posts:
        post_type = classify_post(post)
        if post_type == "retweet":
            continue

        x_post_id = str(post["id"])
        upsert_post(connection, post, post_type=post_type, fetched_at=fetched_at)
        posts_saved += 1

        mentions_saved += store_asset_mentions_for_text(
            connection,
            tracked_user_id=tracked_user_id,
            x_post_id=x_post_id,
            created_at_x=post.get("created_at"),
            text=str(post.get("text") or ""),
            mention_source="author_text",
            confidence=0.95,
        )

        for ref in post.get("referenced_tweets") or []:
            context_type = str(ref.get("type") or "")
            if context_type not in {"replied_to", "quoted"}:
                continue

            parent_id = str(ref.get("id") or "")
            parent = tweets_by_id.get(parent_id)
            if not parent:
                continue

            upsert_post_context(
                connection,
                child_x_post_id=x_post_id,
                parent=parent,
                context_type=context_type,
                parent_author_handle=_parent_author_handle(parent, users_by_id),
                fetched_at=fetched_at,
            )

            if include_context_mentions:
                mentions_saved += store_asset_mentions_for_text(
                    connection,
                    tracked_user_id=tracked_user_id,
                    x_post_id=x_post_id,
                    created_at_x=post.get("created_at"),
                    text=str(parent.get("text") or ""),
                    mention_source=f"{context_type}_context",
                    confidence=0.70,
                )

    return len(posts), posts_saved, mentions_saved

