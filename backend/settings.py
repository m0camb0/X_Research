from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOCAL_DIR = PROJECT_ROOT / ".local"
TOKEN_PATH = LOCAL_DIR / "x_tokens.json"


def env_bool(name: str, *, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_optional_bool(name: str) -> bool | None:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return None
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    x_api_key: str
    x_api_key_secret: str
    x_client_id: str
    x_client_secret: str
    x_redirect_uri: str
    x_bearer_token: str
    x_tracked_handles: tuple[str, ...]
    x_subscriber_test_post_id: str
    openfigi_api_key: str
    polygon_api_key: str
    alpaca_api_key: str
    alpaca_api_secret: str
    marketstack_api_key: str
    alpha_vantage_api_key: str
    eodhd_api_key: str
    twelve_data_api_key: str
    dashboard_auth_username: str
    dashboard_auth_password: str
    dashboard_public_mode: bool
    dashboard_allow_mutations: bool | None


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")

    handles = tuple(
        handle.strip().lstrip("@")
        for handle in os.getenv("X_TRACKED_HANDLES", "jrouldz,aleabitoreddit").split(",")
        if handle.strip()
    )

    return Settings(
        x_api_key=os.getenv("X_API_KEY", "").strip(),
        x_api_key_secret=os.getenv("X_API_KEY_SECRET", "").strip(),
        x_client_id=os.getenv("X_CLIENT_ID", "").strip(),
        x_client_secret=os.getenv("X_CLIENT_SECRET", "").strip(),
        x_redirect_uri=os.getenv("X_REDIRECT_URI", "http://127.0.0.1:8000/auth/x/callback").strip(),
        x_bearer_token=os.getenv("X_BEARER_TOKEN", "").strip(),
        x_tracked_handles=handles,
        x_subscriber_test_post_id=os.getenv("X_SUBSCRIBER_TEST_POST_ID", "").strip(),
        openfigi_api_key=os.getenv("OPENFIGI_API_KEY", "").strip(),
        polygon_api_key=os.getenv("POLYGON_API_KEY", "").strip(),
        alpaca_api_key=os.getenv("ALPACA_API_KEY", "").strip(),
        alpaca_api_secret=os.getenv("ALPACA_API_SECRET", "").strip(),
        marketstack_api_key=os.getenv("MARKETSTACK_API_KEY", "").strip(),
        alpha_vantage_api_key=os.getenv("ALPHA_VANTAGE_API_KEY", "").strip(),
        eodhd_api_key=os.getenv("EODHD_API_KEY", "").strip(),
        twelve_data_api_key=os.getenv("TWELVE_DATA_API_KEY", "").strip(),
        dashboard_auth_username=os.getenv("DASHBOARD_AUTH_USERNAME", "admin").strip() or "admin",
        dashboard_auth_password=os.getenv("DASHBOARD_AUTH_PASSWORD", "").strip(),
        dashboard_public_mode=env_bool("DASHBOARD_PUBLIC_MODE", default=False),
        dashboard_allow_mutations=env_optional_bool("DASHBOARD_ALLOW_MUTATIONS"),
    )
