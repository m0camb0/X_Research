from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx


X_API_BASE = "https://api.x.com/2"


class XApiError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, body: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


@dataclass(frozen=True)
class XClient:
    bearer_token: str

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.bearer_token}"}

    def get(self, path: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{X_API_BASE}{path}"
        with httpx.Client(timeout=30.0) as client:
            response = client.get(url, headers=self._headers(), params=params)

        if response.status_code >= 400:
            raise XApiError(
                f"X API request failed: GET {path} returned {response.status_code}",
                status_code=response.status_code,
                body=response.text,
            )

        return response.json()

    def resolve_username(self, username: str) -> dict[str, Any]:
        return self.get(
            f"/users/by/username/{username}",
            params={"user.fields": "id,name,username,protected,verified,created_at"},
        )

    def fetch_user_timeline(
        self,
        user_id: str,
        *,
        max_results: int = 20,
        pagination_token: str | None = None,
        start_time: str | None = None,
        since_id: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "max_results": max_results,
            "exclude": "retweets",
            "tweet.fields": ",".join(
                [
                    "id",
                    "text",
                    "author_id",
                    "created_at",
                    "conversation_id",
                    "entities",
                    "referenced_tweets",
                    "in_reply_to_user_id",
                    "edit_history_tweet_ids",
                ]
            ),
            "expansions": ",".join(
                [
                    "author_id",
                    "in_reply_to_user_id",
                    "referenced_tweets.id",
                    "referenced_tweets.id.author_id",
                ]
            ),
            "user.fields": "id,name,username,protected,verified",
        }
        if pagination_token:
            params["pagination_token"] = pagination_token
        if start_time:
            params["start_time"] = start_time
        if since_id:
            params["since_id"] = since_id

        return self.get(f"/users/{user_id}/tweets", params=params)

    def fetch_post(self, post_id: str) -> dict[str, Any]:
        return self.get(
            f"/tweets/{post_id}",
            params={
                "tweet.fields": "id,text,author_id,created_at,conversation_id,referenced_tweets",
                "expansions": "author_id,referenced_tweets.id,referenced_tweets.id.author_id",
                "user.fields": "id,name,username,protected,verified",
            },
        )

    def search_posts(
        self,
        query: str,
        *,
        endpoint: str = "all",
        max_results: int = 100,
        pagination_token: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> dict[str, Any]:
        if endpoint not in {"all", "recent"}:
            raise ValueError("endpoint must be 'all' or 'recent'")

        params: dict[str, Any] = {
            "query": query,
            "max_results": max_results,
            "tweet.fields": ",".join(
                [
                    "id",
                    "text",
                    "author_id",
                    "created_at",
                    "conversation_id",
                    "entities",
                    "referenced_tweets",
                    "in_reply_to_user_id",
                    "edit_history_tweet_ids",
                ]
            ),
            "expansions": ",".join(
                [
                    "author_id",
                    "in_reply_to_user_id",
                    "referenced_tweets.id",
                    "referenced_tweets.id.author_id",
                ]
            ),
            "user.fields": "id,name,username,protected,verified",
        }
        if pagination_token:
            params["next_token"] = pagination_token
        if start_time:
            params["start_time"] = start_time
        if end_time:
            params["end_time"] = end_time

        return self.get(f"/tweets/search/{endpoint}", params=params)
