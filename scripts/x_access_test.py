from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.settings import TOKEN_PATH, load_settings
from backend.x_client import XApiError, XClient


def load_user_access_token() -> str:
    if not TOKEN_PATH.exists():
        return ""
    tokens = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    return str(tokens.get("access_token", "")).strip()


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
    return {tweet["id"]: tweet for tweet in included if "id" in tweet}


def print_post_sample(post: dict[str, Any], included_tweets: dict[str, dict[str, Any]]) -> None:
    post_type = classify_post(post)
    text = " ".join((post.get("text") or "").split())
    print(f"    - {post_type} {post.get('id')} at {post.get('created_at')}: {text[:160]}")

    if post_type == "reply":
        parent_ids = [
            ref.get("id")
            for ref in post.get("referenced_tweets", [])
            if ref.get("type") == "replied_to" and ref.get("id")
        ]
        for parent_id in parent_ids:
            parent = included_tweets.get(parent_id)
            if parent:
                parent_text = " ".join((parent.get("text") or "").split())
                print(f"      parent context found: {parent_id}: {parent_text[:140]}")
            else:
                print(f"      parent context missing from expansion: {parent_id}")


def run_for_handle(client: XClient, handle: str) -> None:
    print(f"\nTesting @{handle}")
    resolved = client.resolve_username(handle)
    user = resolved.get("data") or {}
    user_id = user.get("id")
    if not user_id:
        print(f"  Could not resolve @{handle}: {resolved}")
        return

    print(f"  Resolved user id: {user_id}")
    payload = client.fetch_user_timeline(str(user_id), max_results=20)
    posts = payload.get("data") or []
    included = included_tweets_by_id(payload)
    counts = Counter(classify_post(post) for post in posts)

    print(f"  Fetched {len(posts)} recent posts with retweets excluded.")
    print(f"  Type counts: {dict(counts)}")

    if not posts:
        print("  No posts returned. This may be normal for protected/limited access accounts.")
        return

    print("  Samples:")
    for post in posts[:5]:
        print_post_sample(post, included)


def test_subscriber_post(client: XClient, post_id: str) -> None:
    print(f"\nTesting known subscriber-only post id: {post_id}")
    try:
        payload = client.fetch_post(post_id)
    except XApiError as error:
        print(f"  Could not fetch post. Status: {error.status_code}")
        print(f"  Body: {error.body[:500]}")
        print("  Interpretation: this token likely cannot access that post through the official API.")
        return

    post = payload.get("data") or {}
    print(f"  Fetched post {post.get('id')} successfully.")
    print("  Interpretation: this token can access that specific post through the official API.")


def main() -> int:
    settings = load_settings()
    user_access_token = load_user_access_token()
    token = user_access_token or settings.x_bearer_token

    if not token:
        print("Missing token. Add X_BEARER_TOKEN to .env or run scripts/x_oauth_login.py first.")
        return 1

    if user_access_token:
        print("Using OAuth 2.0 user-context access token from .local/x_tokens.json")
    else:
        print("Using app-only bearer token from .env")
        print("Subscriber-only visibility cannot be tested without user-context OAuth.")

    client = XClient(bearer_token=token)

    for handle in settings.x_tracked_handles:
        try:
            run_for_handle(client, handle)
        except XApiError as error:
            print(f"\nTesting @{handle} failed. Status: {error.status_code}")
            print(error.body[:800])

    if settings.x_subscriber_test_post_id:
        test_subscriber_post(client, settings.x_subscriber_test_post_id)
    else:
        print("\nNo X_SUBSCRIBER_TEST_POST_ID set, so direct subscriber-only visibility is still unknown.")

    print("\nPhase 0 note:")
    print("  If timeline results do not include subscriber-only posts you can see in the browser,")
    print("  the official API may not expose them for this app/tier/auth mode.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
