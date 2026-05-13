from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.asset_extraction import ExtractedAssetMention
from backend.settings import LOCAL_DIR


DB_PATH = LOCAL_DIR / "research_dashboard.db"


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS tracked_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    x_user_id TEXT NOT NULL UNIQUE,
    handle TEXT NOT NULL,
    display_name TEXT,
    x_account_created_at TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    subscription_status_note TEXT,
    last_seen_x_post_id TEXT,
    last_polled_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS x_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    x_post_id TEXT NOT NULL UNIQUE,
    author_x_user_id TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at_x TEXT,
    fetched_at TEXT NOT NULL,
    post_type TEXT NOT NULL,
    conversation_id TEXT,
    in_reply_to_post_id TEXT,
    in_reply_to_user_id TEXT,
    referenced_post_ids_json TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    visibility TEXT NOT NULL DEFAULT 'unknown',
    availability_status TEXT NOT NULL DEFAULT 'available',
    edit_history_ids_json TEXT NOT NULL DEFAULT '[]'
);

CREATE INDEX IF NOT EXISTS idx_x_posts_author_time ON x_posts(author_x_user_id, created_at_x);
CREATE INDEX IF NOT EXISTS idx_x_posts_type ON x_posts(post_type);

CREATE TABLE IF NOT EXISTS x_post_context (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_x_post_id TEXT NOT NULL,
    parent_x_post_id TEXT NOT NULL,
    context_type TEXT NOT NULL,
    parent_author_x_user_id TEXT,
    parent_author_handle TEXT,
    parent_text TEXT,
    fetched_at TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    availability_status TEXT NOT NULL DEFAULT 'available',
    UNIQUE(child_x_post_id, parent_x_post_id, context_type)
);

CREATE INDEX IF NOT EXISTS idx_x_post_context_child ON x_post_context(child_x_post_id);

CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL UNIQUE,
    canonical_symbol TEXT NOT NULL,
    asset_type TEXT NOT NULL DEFAULT 'unknown',
    exchange TEXT,
    currency TEXT,
    provider_primary TEXT,
    provider_symbol TEXT,
    resolution_status TEXT NOT NULL DEFAULT 'unresolved',
    resolution_source TEXT,
    resolution_confidence REAL,
    figi TEXT,
    composite_figi TEXT,
    share_class_figi TEXT,
    instrument_name TEXT,
    sector TEXT,
    industry TEXT,
    mic_code TEXT,
    country TEXT,
    resolution_raw_json TEXT NOT NULL DEFAULT '{}',
    resolved_at TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS asset_resolution_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id INTEGER NOT NULL,
    candidate_rank INTEGER NOT NULL,
    provider TEXT NOT NULL,
    provider_symbol TEXT NOT NULL,
    asset_type TEXT NOT NULL DEFAULT 'unknown',
    exchange TEXT,
    currency TEXT,
    figi TEXT,
    composite_figi TEXT,
    share_class_figi TEXT,
    instrument_name TEXT,
    mic_code TEXT,
    country TEXT,
    confidence REAL NOT NULL,
    raw_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(asset_id, provider, provider_symbol, exchange, figi),
    FOREIGN KEY(asset_id) REFERENCES assets(id)
);

CREATE INDEX IF NOT EXISTS idx_asset_resolution_candidates_asset ON asset_resolution_candidates(asset_id);

CREATE TABLE IF NOT EXISTS asset_mentions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    x_post_id TEXT NOT NULL,
    tracked_user_id INTEGER NOT NULL,
    asset_id INTEGER NOT NULL,
    mention_text TEXT NOT NULL,
    mention_type TEXT NOT NULL,
    mention_source TEXT NOT NULL,
    confidence REAL NOT NULL,
    created_at_x TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(x_post_id, tracked_user_id, asset_id, mention_text, mention_source),
    FOREIGN KEY(tracked_user_id) REFERENCES tracked_users(id),
    FOREIGN KEY(asset_id) REFERENCES assets(id)
);

CREATE INDEX IF NOT EXISTS idx_asset_mentions_user_asset ON asset_mentions(tracked_user_id, asset_id);
CREATE INDEX IF NOT EXISTS idx_asset_mentions_post ON asset_mentions(x_post_id);

CREATE TABLE IF NOT EXISTS user_asset_reference_prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tracked_user_id INTEGER NOT NULL,
    asset_id INTEGER NOT NULL,
    first_mention_post_id TEXT NOT NULL,
    first_mention_time TEXT NOT NULL,
    reference_price REAL NOT NULL,
    reference_currency TEXT NOT NULL,
    reference_source TEXT NOT NULL,
    reference_precision TEXT NOT NULL,
    reference_observed_at TEXT NOT NULL,
    current_price REAL,
    current_price_source TEXT,
    current_price_updated_at TEXT,
    return_since_reference REAL,
    raw_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(tracked_user_id, asset_id),
    FOREIGN KEY(tracked_user_id) REFERENCES tracked_users(id),
    FOREIGN KEY(asset_id) REFERENCES assets(id)
);

CREATE INDEX IF NOT EXISTS idx_user_asset_reference_prices_user ON user_asset_reference_prices(tracked_user_id);

CREATE TABLE IF NOT EXISTS market_prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    price REAL,
    volume REAL,
    precision TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(asset_id, source, timestamp, precision),
    FOREIGN KEY(asset_id) REFERENCES assets(id)
);

CREATE INDEX IF NOT EXISTS idx_market_prices_asset_time ON market_prices(asset_id, timestamp);

CREATE TABLE IF NOT EXISTS market_data_failures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tracked_user_id INTEGER NOT NULL,
    asset_id INTEGER NOT NULL,
    operation TEXT NOT NULL,
    provider_symbol TEXT,
    error TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 1,
    last_failed_at TEXT NOT NULL,
    retry_after_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(tracked_user_id, asset_id, operation),
    FOREIGN KEY(tracked_user_id) REFERENCES tracked_users(id),
    FOREIGN KEY(asset_id) REFERENCES assets(id)
);

CREATE INDEX IF NOT EXISTS idx_market_data_failures_retry ON market_data_failures(operation, retry_after_at);

CREATE TABLE IF NOT EXISTS user_asset_theses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tracked_user_id INTEGER NOT NULL,
    asset_id INTEGER NOT NULL,
    current_version_id INTEGER,
    stance TEXT NOT NULL DEFAULT 'unclear',
    last_updated TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(tracked_user_id, asset_id),
    FOREIGN KEY(tracked_user_id) REFERENCES tracked_users(id),
    FOREIGN KEY(asset_id) REFERENCES assets(id)
);

CREATE INDEX IF NOT EXISTS idx_user_asset_theses_user ON user_asset_theses(tracked_user_id);

CREATE TABLE IF NOT EXISTS user_asset_thesis_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thesis_id INTEGER NOT NULL,
    version_number INTEGER NOT NULL,
    summary TEXT NOT NULL,
    key_claims_json TEXT NOT NULL DEFAULT '[]',
    catalysts_json TEXT NOT NULL DEFAULT '[]',
    risks_json TEXT NOT NULL DEFAULT '[]',
    valuation_logic TEXT NOT NULL DEFAULT '',
    open_questions_json TEXT NOT NULL DEFAULT '[]',
    evidence_post_ids_json TEXT NOT NULL DEFAULT '[]',
    contradiction_post_ids_json TEXT NOT NULL DEFAULT '[]',
    generated_by_model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(thesis_id, version_number),
    FOREIGN KEY(thesis_id) REFERENCES user_asset_theses(id)
);

CREATE INDEX IF NOT EXISTS idx_user_asset_thesis_versions_thesis ON user_asset_thesis_versions(thesis_id);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    handle TEXT,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    posts_seen INTEGER NOT NULL DEFAULT 0,
    posts_saved INTEGER NOT NULL DEFAULT 0,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS service_heartbeats (
    name TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    last_started_at TEXT,
    last_heartbeat_at TEXT,
    last_error TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
"""


REQUIRED_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "tracked_users": [
        ("x_account_created_at", "TEXT"),
        ("last_seen_x_post_id", "TEXT"),
        ("last_polled_at", "TEXT"),
    ],
    "assets": [
        ("resolution_status", "TEXT NOT NULL DEFAULT 'unresolved'"),
        ("resolution_source", "TEXT"),
        ("resolution_confidence", "REAL"),
        ("figi", "TEXT"),
        ("composite_figi", "TEXT"),
        ("share_class_figi", "TEXT"),
        ("instrument_name", "TEXT"),
        ("sector", "TEXT"),
        ("industry", "TEXT"),
        ("mic_code", "TEXT"),
        ("country", "TEXT"),
        ("resolution_raw_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("resolved_at", "TEXT"),
    ],
}


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def encode_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def connect_db(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA_SQL)
    ensure_required_columns(connection)
    connection.commit()


def ensure_required_columns(connection: sqlite3.Connection) -> None:
    for table, columns in REQUIRED_COLUMNS.items():
        existing = {
            str(row["name"])
            for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for column_name, column_type in columns:
            if column_name not in existing:
                connection.execute(f"ALTER TABLE {table} ADD COLUMN {column_name} {column_type}")


def upsert_tracked_user(connection: sqlite3.Connection, user: dict[str, Any]) -> int:
    now = utc_now()
    x_user_id = str(user["id"])
    handle = str(user.get("username") or "").lstrip("@")
    display_name = str(user.get("name") or "")
    x_account_created_at = user.get("created_at")

    connection.execute(
        """
        INSERT INTO tracked_users (x_user_id, handle, display_name, x_account_created_at, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(x_user_id) DO UPDATE SET
            handle = excluded.handle,
            display_name = excluded.display_name,
            x_account_created_at = COALESCE(excluded.x_account_created_at, tracked_users.x_account_created_at),
            updated_at = excluded.updated_at
        """,
        (x_user_id, handle, display_name, x_account_created_at, now, now),
    )
    row = connection.execute("SELECT id FROM tracked_users WHERE x_user_id = ?", (x_user_id,)).fetchone()
    if row is None:
        raise RuntimeError(f"Failed to upsert tracked user {x_user_id}")
    return int(row["id"])


def get_active_tracked_users(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT *
        FROM tracked_users
        WHERE active = 1
        ORDER BY handle
        """
    ).fetchall()


def update_tracked_user_poll_state(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    newest_x_post_id: str | None,
) -> None:
    connection.execute(
        """
        UPDATE tracked_users
        SET
            last_seen_x_post_id = COALESCE(?, last_seen_x_post_id),
            last_polled_at = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (newest_x_post_id, utc_now(), utc_now(), tracked_user_id),
    )


def upsert_post(connection: sqlite3.Connection, post: dict[str, Any], *, post_type: str, fetched_at: str) -> bool:
    referenced = post.get("referenced_tweets") or []
    referenced_ids = [str(ref.get("id")) for ref in referenced if ref.get("id")]
    in_reply_to_post_id = next((ref.get("id") for ref in referenced if ref.get("type") == "replied_to"), None)

    cursor = connection.execute(
        """
        INSERT INTO x_posts (
            x_post_id,
            author_x_user_id,
            text,
            created_at_x,
            fetched_at,
            post_type,
            conversation_id,
            in_reply_to_post_id,
            in_reply_to_user_id,
            referenced_post_ids_json,
            raw_json,
            edit_history_ids_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(x_post_id) DO UPDATE SET
            text = excluded.text,
            fetched_at = excluded.fetched_at,
            post_type = excluded.post_type,
            conversation_id = excluded.conversation_id,
            in_reply_to_post_id = excluded.in_reply_to_post_id,
            in_reply_to_user_id = excluded.in_reply_to_user_id,
            referenced_post_ids_json = excluded.referenced_post_ids_json,
            raw_json = excluded.raw_json,
            edit_history_ids_json = excluded.edit_history_ids_json,
            availability_status = 'available'
        """,
        (
            str(post["id"]),
            str(post.get("author_id") or ""),
            str(post.get("text") or ""),
            post.get("created_at"),
            fetched_at,
            post_type,
            post.get("conversation_id"),
            in_reply_to_post_id,
            post.get("in_reply_to_user_id"),
            encode_json(referenced_ids),
            encode_json(post),
            encode_json(post.get("edit_history_tweet_ids") or []),
        ),
    )
    return cursor.rowcount > 0


def upsert_post_context(
    connection: sqlite3.Connection,
    *,
    child_x_post_id: str,
    parent: dict[str, Any],
    context_type: str,
    parent_author_handle: str = "",
    fetched_at: str,
) -> None:
    connection.execute(
        """
        INSERT INTO x_post_context (
            child_x_post_id,
            parent_x_post_id,
            context_type,
            parent_author_x_user_id,
            parent_author_handle,
            parent_text,
            fetched_at,
            raw_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(child_x_post_id, parent_x_post_id, context_type) DO UPDATE SET
            parent_author_x_user_id = excluded.parent_author_x_user_id,
            parent_author_handle = excluded.parent_author_handle,
            parent_text = excluded.parent_text,
            fetched_at = excluded.fetched_at,
            raw_json = excluded.raw_json,
            availability_status = 'available'
        """,
        (
            child_x_post_id,
            str(parent["id"]),
            context_type,
            str(parent.get("author_id") or ""),
            parent_author_handle,
            str(parent.get("text") or ""),
            fetched_at,
            encode_json(parent),
        ),
    )


def upsert_asset(connection: sqlite3.Connection, symbol: str) -> int:
    now = utc_now()
    canonical_symbol = symbol.upper()
    connection.execute(
        """
        INSERT INTO assets (symbol, canonical_symbol, created_at, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            canonical_symbol = excluded.canonical_symbol,
            updated_at = excluded.updated_at
        """,
        (canonical_symbol, canonical_symbol, now, now),
    )
    row = connection.execute("SELECT id FROM assets WHERE symbol = ?", (canonical_symbol,)).fetchone()
    if row is None:
        raise RuntimeError(f"Failed to upsert asset {canonical_symbol}")
    return int(row["id"])


def get_assets_needing_resolution(
    connection: sqlite3.Connection,
    *,
    limit: int = 50,
    include_resolved: bool = False,
    include_ambiguous: bool = False,
) -> list[sqlite3.Row]:
    where = "active = 1"
    if not include_resolved:
        statuses = "'unresolved', 'error', 'unknown'"
        if include_ambiguous:
            statuses += ", 'ambiguous'"
        where += """
            AND COALESCE(resolution_status, 'unresolved') IN (
        """ + statuses + ")"
    return connection.execute(
        f"""
        SELECT *
        FROM assets
        WHERE {where}
        ORDER BY updated_at DESC, symbol
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def update_asset_resolution(
    connection: sqlite3.Connection,
    *,
    asset_id: int,
    status: str,
    source: str,
    confidence: float | None,
    asset_type: str | None = None,
    exchange: str | None = None,
    currency: str | None = None,
    provider_primary: str | None = None,
    provider_symbol: str | None = None,
    figi: str | None = None,
    composite_figi: str | None = None,
    share_class_figi: str | None = None,
    instrument_name: str | None = None,
    mic_code: str | None = None,
    country: str | None = None,
    raw_json: Any | None = None,
) -> None:
    now = utc_now()
    connection.execute(
        """
        UPDATE assets
        SET
            asset_type = COALESCE(?, asset_type),
            exchange = ?,
            currency = ?,
            provider_primary = ?,
            provider_symbol = ?,
            resolution_status = ?,
            resolution_source = ?,
            resolution_confidence = ?,
            figi = ?,
            composite_figi = ?,
            share_class_figi = ?,
            instrument_name = ?,
            mic_code = ?,
            country = ?,
            resolution_raw_json = ?,
            resolved_at = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            asset_type,
            exchange,
            currency,
            provider_primary,
            provider_symbol,
            status,
            source,
            confidence,
            figi,
            composite_figi,
            share_class_figi,
            instrument_name,
            mic_code,
            country,
            encode_json(raw_json or {}),
            now,
            now,
            asset_id,
        ),
    )


def replace_asset_resolution_candidates(
    connection: sqlite3.Connection,
    *,
    asset_id: int,
    candidates: list[dict[str, Any]],
) -> None:
    now = utc_now()
    connection.execute("DELETE FROM asset_resolution_candidates WHERE asset_id = ?", (asset_id,))
    for index, candidate in enumerate(candidates, start=1):
        connection.execute(
            """
            INSERT INTO asset_resolution_candidates (
                asset_id,
                candidate_rank,
                provider,
                provider_symbol,
                asset_type,
                exchange,
                currency,
                figi,
                composite_figi,
                share_class_figi,
                instrument_name,
                mic_code,
                country,
                confidence,
                raw_json,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                asset_id,
                index,
                str(candidate.get("provider") or ""),
                str(candidate.get("provider_symbol") or ""),
                str(candidate.get("asset_type") or "unknown"),
                candidate.get("exchange"),
                candidate.get("currency"),
                candidate.get("figi"),
                candidate.get("composite_figi"),
                candidate.get("share_class_figi"),
                candidate.get("instrument_name"),
                candidate.get("mic_code"),
                candidate.get("country"),
                float(candidate.get("confidence") or 0.0),
                encode_json(candidate.get("raw") or {}),
                now,
            ),
        )


def manual_bind_asset(
    connection: sqlite3.Connection,
    *,
    asset_id: int,
    provider_symbol: str,
    asset_type: str,
    exchange: str,
    currency: str,
    provider: str = "manual",
    instrument_name: str = "",
    confidence: float = 1.0,
    note: str = "",
) -> None:
    provider_symbol = provider_symbol.strip().lstrip("$").upper()
    asset_type = asset_type.strip() or "unknown"
    exchange = exchange.strip().upper()
    currency = currency.strip().upper() or "USD"
    provider = provider.strip() or "manual"
    country = "US" if exchange == "US" else ""
    raw = {
        "source": "manual_bind_asset",
        "provider_symbol": provider_symbol,
        "asset_type": asset_type,
        "exchange": exchange,
        "currency": currency,
        "instrument_name": instrument_name,
        "note": note,
    }
    candidate = {
        "provider": provider,
        "provider_symbol": provider_symbol,
        "asset_type": asset_type,
        "exchange": exchange,
        "currency": currency,
        "figi": "",
        "composite_figi": "",
        "share_class_figi": "",
        "instrument_name": instrument_name,
        "mic_code": "",
        "country": country,
        "confidence": confidence,
        "raw": raw,
    }
    replace_asset_resolution_candidates(connection, asset_id=asset_id, candidates=[candidate])
    update_asset_resolution(
        connection,
        asset_id=asset_id,
        status="resolved",
        source=provider,
        confidence=confidence,
        asset_type=asset_type,
        exchange=exchange,
        currency=currency,
        provider_primary=provider,
        provider_symbol=provider_symbol,
        instrument_name=instrument_name,
        country=country,
        raw_json=raw,
    )
    connection.execute(
        """
        UPDATE assets
        SET active = 1, updated_at = ?
        WHERE id = ?
        """,
        (utc_now(), asset_id),
    )


def suppress_asset(connection: sqlite3.Connection, *, asset_id: int, note: str = "") -> None:
    now = utc_now()
    connection.execute(
        """
        UPDATE assets
        SET
            active = 0,
            resolution_status = 'suppressed',
            resolution_source = 'manual',
            resolution_confidence = 1.0,
            resolution_raw_json = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            encode_json({"source": "suppress_asset", "note": note}),
            now,
            asset_id,
        ),
    )


def merge_asset_records(connection: sqlite3.Connection, *, old_asset_id: int, canonical_asset_id: int) -> None:
    if old_asset_id == canonical_asset_id:
        return

    connection.execute(
        """
        INSERT OR IGNORE INTO asset_mentions (
            x_post_id,
            tracked_user_id,
            asset_id,
            mention_text,
            mention_type,
            mention_source,
            confidence,
            created_at_x,
            created_at
        )
        SELECT
            x_post_id,
            tracked_user_id,
            ?,
            mention_text,
            mention_type,
            mention_source,
            confidence,
            created_at_x,
            created_at
        FROM asset_mentions
        WHERE asset_id = ?
        """,
        (canonical_asset_id, old_asset_id),
    )
    connection.execute("DELETE FROM asset_mentions WHERE asset_id = ?", (old_asset_id,))

    thesis_rows = connection.execute(
        "SELECT id, tracked_user_id FROM user_asset_theses WHERE asset_id = ?",
        (old_asset_id,),
    ).fetchall()
    for thesis in thesis_rows:
        existing = connection.execute(
            """
            SELECT id
            FROM user_asset_theses
            WHERE tracked_user_id = ? AND asset_id = ?
            """,
            (thesis["tracked_user_id"], canonical_asset_id),
        ).fetchone()
        if existing:
            connection.execute("DELETE FROM user_asset_thesis_versions WHERE thesis_id = ?", (thesis["id"],))
            connection.execute("DELETE FROM user_asset_theses WHERE id = ?", (thesis["id"],))
        else:
            connection.execute(
                "UPDATE user_asset_theses SET asset_id = ?, updated_at = ? WHERE id = ?",
                (canonical_asset_id, utc_now(), thesis["id"]),
            )

    connection.execute(
        "UPDATE OR IGNORE user_asset_reference_prices SET asset_id = ? WHERE asset_id = ?",
        (canonical_asset_id, old_asset_id),
    )
    connection.execute("DELETE FROM user_asset_reference_prices WHERE asset_id = ?", (old_asset_id,))
    connection.execute("UPDATE OR IGNORE market_prices SET asset_id = ? WHERE asset_id = ?", (canonical_asset_id, old_asset_id))
    connection.execute("DELETE FROM market_prices WHERE asset_id = ?", (old_asset_id,))
    connection.execute(
        "UPDATE OR IGNORE market_data_failures SET asset_id = ? WHERE asset_id = ?",
        (canonical_asset_id, old_asset_id),
    )
    connection.execute("DELETE FROM market_data_failures WHERE asset_id = ?", (old_asset_id,))
    connection.execute(
        "UPDATE OR IGNORE asset_resolution_candidates SET asset_id = ? WHERE asset_id = ?",
        (canonical_asset_id, old_asset_id),
    )
    connection.execute("DELETE FROM asset_resolution_candidates WHERE asset_id = ?", (old_asset_id,))
    connection.execute("DELETE FROM assets WHERE id = ?", (old_asset_id,))


def upsert_asset_mention(
    connection: sqlite3.Connection,
    *,
    x_post_id: str,
    tracked_user_id: int,
    asset_id: int,
    mention: ExtractedAssetMention,
    mention_source: str,
    created_at_x: str | None,
) -> None:
    connection.execute(
        """
        INSERT INTO asset_mentions (
            x_post_id,
            tracked_user_id,
            asset_id,
            mention_text,
            mention_type,
            mention_source,
            confidence,
            created_at_x,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(x_post_id, tracked_user_id, asset_id, mention_text, mention_source) DO UPDATE SET
            confidence = excluded.confidence
        """,
        (
            x_post_id,
            tracked_user_id,
            asset_id,
            mention.mention_text,
            mention.mention_type,
            mention_source,
            mention.confidence,
            created_at_x,
            utc_now(),
        ),
    )


def get_user_asset_pairs_missing_reference(connection: sqlite3.Connection, *, limit: int = 50) -> list[sqlite3.Row]:
    return connection.execute(
        """
        WITH first_mentions AS (
            SELECT
                tracked_user_id,
                asset_id,
                MIN(created_at_x) AS first_mention_time
            FROM asset_mentions
            GROUP BY tracked_user_id, asset_id
        ),
        first_posts AS (
            SELECT
                first_mentions.tracked_user_id,
                first_mentions.asset_id,
                first_mentions.first_mention_time,
                MIN(asset_mentions.x_post_id) AS first_mention_post_id
            FROM first_mentions
            JOIN asset_mentions
                ON asset_mentions.tracked_user_id = first_mentions.tracked_user_id
                AND asset_mentions.asset_id = first_mentions.asset_id
                AND asset_mentions.created_at_x = first_mentions.first_mention_time
            GROUP BY first_mentions.tracked_user_id, first_mentions.asset_id, first_mentions.first_mention_time
        )
        SELECT
            first_posts.tracked_user_id,
            tracked_users.handle,
            first_posts.asset_id,
            assets.symbol,
            assets.asset_type,
            assets.exchange,
            assets.currency,
            assets.provider_primary,
            COALESCE(assets.provider_symbol, assets.symbol) AS provider_symbol,
            assets.resolution_status,
            assets.resolution_source,
            first_posts.first_mention_post_id,
            first_posts.first_mention_time
        FROM first_posts
        JOIN tracked_users ON tracked_users.id = first_posts.tracked_user_id
        JOIN assets ON assets.id = first_posts.asset_id
        LEFT JOIN user_asset_reference_prices
            ON user_asset_reference_prices.tracked_user_id = first_posts.tracked_user_id
            AND user_asset_reference_prices.asset_id = first_posts.asset_id
        LEFT JOIN market_data_failures
            ON market_data_failures.tracked_user_id = first_posts.tracked_user_id
            AND market_data_failures.asset_id = first_posts.asset_id
            AND market_data_failures.operation = 'reference_price'
        WHERE user_asset_reference_prices.id IS NULL
            AND assets.active = 1
            AND (
                market_data_failures.id IS NULL
                OR market_data_failures.retry_after_at IS NULL
                OR market_data_failures.retry_after_at <= ?
            )
        ORDER BY first_posts.first_mention_time DESC
        LIMIT ?
        """,
        (utc_now(), limit),
    ).fetchall()


def get_user_asset_pairs_stale_reference(connection: sqlite3.Connection, *, limit: int = 50) -> list[sqlite3.Row]:
    return connection.execute(
        """
        WITH first_mentions AS (
            SELECT
                tracked_user_id,
                asset_id,
                MIN(created_at_x) AS first_mention_time
            FROM asset_mentions
            GROUP BY tracked_user_id, asset_id
        ),
        first_posts AS (
            SELECT
                first_mentions.tracked_user_id,
                first_mentions.asset_id,
                first_mentions.first_mention_time,
                MIN(asset_mentions.x_post_id) AS first_mention_post_id
            FROM first_mentions
            JOIN asset_mentions
                ON asset_mentions.tracked_user_id = first_mentions.tracked_user_id
                AND asset_mentions.asset_id = first_mentions.asset_id
                AND asset_mentions.created_at_x = first_mentions.first_mention_time
            GROUP BY first_mentions.tracked_user_id, first_mentions.asset_id, first_mentions.first_mention_time
        )
        SELECT
            first_posts.tracked_user_id,
            tracked_users.handle,
            first_posts.asset_id,
            assets.symbol,
            assets.asset_type,
            assets.exchange,
            assets.currency,
            assets.provider_primary,
            COALESCE(assets.provider_symbol, assets.symbol) AS provider_symbol,
            assets.resolution_status,
            assets.resolution_source,
            first_posts.first_mention_post_id,
            first_posts.first_mention_time,
            user_asset_reference_prices.first_mention_time AS stored_first_mention_time
        FROM first_posts
        JOIN tracked_users ON tracked_users.id = first_posts.tracked_user_id
        JOIN assets ON assets.id = first_posts.asset_id
        JOIN user_asset_reference_prices
            ON user_asset_reference_prices.tracked_user_id = first_posts.tracked_user_id
            AND user_asset_reference_prices.asset_id = first_posts.asset_id
        LEFT JOIN market_data_failures
            ON market_data_failures.tracked_user_id = first_posts.tracked_user_id
            AND market_data_failures.asset_id = first_posts.asset_id
            AND market_data_failures.operation = 'reference_price'
        WHERE assets.active = 1
            AND first_posts.first_mention_time < user_asset_reference_prices.first_mention_time
            AND (
                market_data_failures.id IS NULL
                OR market_data_failures.retry_after_at IS NULL
                OR market_data_failures.retry_after_at <= ?
            )
        ORDER BY first_posts.first_mention_time DESC
        LIMIT ?
        """,
        (utc_now(), limit),
    ).fetchall()


def upsert_reference_price(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    asset_id: int,
    first_mention_post_id: str,
    first_mention_time: str,
    reference_price: float,
    reference_currency: str,
    reference_source: str,
    reference_precision: str,
    reference_observed_at: str,
    raw_json: Any,
    current_price: float | None = None,
    current_price_source: str | None = None,
    current_price_updated_at: str | None = None,
) -> None:
    now = utc_now()
    return_since_reference = None
    if current_price is not None and reference_price:
        return_since_reference = (current_price - reference_price) / reference_price

    connection.execute(
        """
        INSERT INTO user_asset_reference_prices (
            tracked_user_id,
            asset_id,
            first_mention_post_id,
            first_mention_time,
            reference_price,
            reference_currency,
            reference_source,
            reference_precision,
            reference_observed_at,
            current_price,
            current_price_source,
            current_price_updated_at,
            return_since_reference,
            raw_json,
            created_at,
            updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(tracked_user_id, asset_id) DO UPDATE SET
            first_mention_post_id = excluded.first_mention_post_id,
            first_mention_time = excluded.first_mention_time,
            reference_price = excluded.reference_price,
            reference_currency = excluded.reference_currency,
            reference_source = excluded.reference_source,
            reference_precision = excluded.reference_precision,
            reference_observed_at = excluded.reference_observed_at,
            current_price = excluded.current_price,
            current_price_source = excluded.current_price_source,
            current_price_updated_at = excluded.current_price_updated_at,
            return_since_reference = excluded.return_since_reference,
            raw_json = excluded.raw_json,
            updated_at = excluded.updated_at
        """,
        (
            tracked_user_id,
            asset_id,
            first_mention_post_id,
            first_mention_time,
            reference_price,
            reference_currency,
            reference_source,
            reference_precision,
            reference_observed_at,
            current_price,
            current_price_source,
            current_price_updated_at,
            return_since_reference,
            encode_json(raw_json),
            now,
            now,
        ),
    )


def upsert_market_price(
    connection: sqlite3.Connection,
    *,
    asset_id: int,
    source: str,
    timestamp: str,
    precision: str,
    raw_json: Any,
    open_price: float | None = None,
    high: float | None = None,
    low: float | None = None,
    close: float | None = None,
    price: float | None = None,
    volume: float | None = None,
) -> None:
    connection.execute(
        """
        INSERT INTO market_prices (
            asset_id,
            source,
            timestamp,
            open,
            high,
            low,
            close,
            price,
            volume,
            precision,
            raw_json,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(asset_id, source, timestamp, precision) DO UPDATE SET
            open = excluded.open,
            high = excluded.high,
            low = excluded.low,
            close = excluded.close,
            price = excluded.price,
            volume = excluded.volume,
            raw_json = excluded.raw_json
        """,
        (
            asset_id,
            source,
            timestamp,
            open_price,
            high,
            low,
            close,
            price,
            volume,
            precision,
            encode_json(raw_json),
            utc_now(),
        ),
    )


def get_user_asset_reference_prices_for_current_refresh(
    connection: sqlite3.Connection,
    *,
    limit: int = 100,
) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT
            user_asset_reference_prices.tracked_user_id,
            user_asset_reference_prices.asset_id,
            user_asset_reference_prices.reference_price,
            user_asset_reference_prices.reference_currency,
            user_asset_reference_prices.current_price_updated_at,
            tracked_users.handle,
            assets.symbol,
            assets.asset_type,
            assets.exchange,
            assets.currency,
            assets.provider_primary,
            COALESCE(assets.provider_symbol, assets.symbol) AS provider_symbol,
            assets.resolution_status
        FROM user_asset_reference_prices
        JOIN tracked_users ON tracked_users.id = user_asset_reference_prices.tracked_user_id
        JOIN assets ON assets.id = user_asset_reference_prices.asset_id
        LEFT JOIN market_data_failures
            ON market_data_failures.tracked_user_id = user_asset_reference_prices.tracked_user_id
            AND market_data_failures.asset_id = user_asset_reference_prices.asset_id
            AND market_data_failures.operation = 'current_price'
        WHERE
            assets.active = 1
            AND (
                market_data_failures.id IS NULL
                OR market_data_failures.retry_after_at IS NULL
                OR market_data_failures.retry_after_at <= ?
            )
        ORDER BY
            user_asset_reference_prices.current_price_updated_at IS NOT NULL,
            user_asset_reference_prices.current_price_updated_at,
            assets.symbol
        LIMIT ?
        """,
        (utc_now(), limit),
    ).fetchall()


def update_reference_current_price(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    asset_id: int,
    current_price: float,
    current_price_source: str,
    current_price_updated_at: str,
) -> None:
    now = utc_now()
    connection.execute(
        """
        UPDATE user_asset_reference_prices
        SET
            current_price = ?,
            current_price_source = ?,
            current_price_updated_at = ?,
            return_since_reference = CASE
                WHEN reference_price IS NULL OR reference_price = 0 THEN NULL
                ELSE (? - reference_price) / reference_price
            END,
            updated_at = ?
        WHERE tracked_user_id = ? AND asset_id = ?
        """,
        (
            current_price,
            current_price_source,
            current_price_updated_at,
            current_price,
            now,
            tracked_user_id,
            asset_id,
        ),
    )


def record_market_data_failure(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    asset_id: int,
    operation: str,
    provider_symbol: str,
    error: str,
    retry_after_at: str | None,
) -> None:
    now = utc_now()
    connection.execute(
        """
        INSERT INTO market_data_failures (
            tracked_user_id,
            asset_id,
            operation,
            provider_symbol,
            error,
            attempts,
            last_failed_at,
            retry_after_at,
            created_at,
            updated_at
        )
        VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
        ON CONFLICT(tracked_user_id, asset_id, operation) DO UPDATE SET
            provider_symbol = excluded.provider_symbol,
            error = excluded.error,
            attempts = market_data_failures.attempts + 1,
            last_failed_at = excluded.last_failed_at,
            retry_after_at = excluded.retry_after_at,
            updated_at = excluded.updated_at
        """,
        (
            tracked_user_id,
            asset_id,
            operation,
            provider_symbol,
            error[:1000],
            now,
            retry_after_at,
            now,
            now,
        ),
    )


def clear_market_data_failure(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    asset_id: int,
    operation: str,
) -> None:
    connection.execute(
        """
        DELETE FROM market_data_failures
        WHERE tracked_user_id = ? AND asset_id = ? AND operation = ?
        """,
        (tracked_user_id, asset_id, operation),
    )


def get_user_asset_pairs_for_thesis(connection: sqlite3.Connection, *, limit: int = 50) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT
            tracked_users.id AS tracked_user_id,
            tracked_users.handle,
            assets.id AS asset_id,
            assets.symbol,
            COUNT(asset_mentions.id) AS mention_count,
            MIN(asset_mentions.created_at_x) AS first_mentioned_at,
            MAX(asset_mentions.created_at_x) AS last_mentioned_at
        FROM asset_mentions
        JOIN tracked_users ON tracked_users.id = asset_mentions.tracked_user_id
        JOIN assets ON assets.id = asset_mentions.asset_id
        WHERE assets.active = 1
        GROUP BY tracked_users.id, assets.id
        ORDER BY mention_count DESC, last_mentioned_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def get_user_asset_pairs_needing_thesis(connection: sqlite3.Connection, *, limit: int = 50) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT
            tracked_users.id AS tracked_user_id,
            tracked_users.handle,
            assets.id AS asset_id,
            assets.symbol,
            assets.asset_type,
            assets.resolution_status,
            COUNT(asset_mentions.id) AS mention_count,
            MIN(asset_mentions.created_at_x) AS first_mentioned_at,
            MAX(asset_mentions.created_at_x) AS last_mentioned_at,
            user_asset_theses.last_updated AS thesis_last_updated,
            user_asset_thesis_versions.generated_by_model
        FROM asset_mentions
        JOIN tracked_users ON tracked_users.id = asset_mentions.tracked_user_id
        JOIN assets ON assets.id = asset_mentions.asset_id
        LEFT JOIN user_asset_theses
            ON user_asset_theses.tracked_user_id = tracked_users.id
            AND user_asset_theses.asset_id = assets.id
        LEFT JOIN user_asset_thesis_versions
            ON user_asset_thesis_versions.id = user_asset_theses.current_version_id
        WHERE assets.active = 1
        GROUP BY tracked_users.id, assets.id
        ORDER BY
            CASE WHEN user_asset_theses.id IS NULL THEN 0 ELSE 1 END,
            last_mentioned_at DESC,
            mention_count DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def get_evidence_post_ids(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    asset_id: int,
    limit: int = 25,
) -> list[str]:
    rows = connection.execute(
        """
        SELECT DISTINCT asset_mentions.x_post_id, asset_mentions.created_at_x
        FROM asset_mentions
        WHERE asset_mentions.tracked_user_id = ?
            AND asset_mentions.asset_id = ?
        ORDER BY asset_mentions.created_at_x DESC
        LIMIT ?
        """,
        (tracked_user_id, asset_id, limit),
    ).fetchall()
    return [str(row["x_post_id"]) for row in rows]


def get_thesis_evidence_posts(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    asset_id: int,
    limit: int = 25,
) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT
            x_posts.x_post_id,
            x_posts.text,
            x_posts.created_at_x,
            x_posts.post_type,
            GROUP_CONCAT(
                DISTINCT x_post_context.context_type || ': ' ||
                COALESCE(x_post_context.parent_author_handle, '') || ' ' ||
                COALESCE(x_post_context.parent_text, '')
            ) AS context_text,
            GROUP_CONCAT(DISTINCT asset_mentions.mention_source) AS mention_sources
        FROM asset_mentions
        JOIN x_posts ON x_posts.x_post_id = asset_mentions.x_post_id
        LEFT JOIN x_post_context ON x_post_context.child_x_post_id = x_posts.x_post_id
        WHERE asset_mentions.tracked_user_id = ?
            AND asset_mentions.asset_id = ?
        GROUP BY x_posts.x_post_id
        ORDER BY x_posts.created_at_x DESC
        LIMIT ?
        """,
        (tracked_user_id, asset_id, limit),
    ).fetchall()


def upsert_thesis_version(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int,
    asset_id: int,
    stance: str,
    summary: str,
    key_claims: Any,
    catalysts: Any,
    risks: Any,
    valuation_logic: str,
    open_questions: Any,
    evidence_post_ids: Any,
    contradiction_post_ids: Any,
    generated_by_model: str,
    prompt_version: str,
) -> int:
    now = utc_now()
    connection.execute(
        """
        INSERT INTO user_asset_theses (
            tracked_user_id,
            asset_id,
            stance,
            last_updated,
            created_at,
            updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(tracked_user_id, asset_id) DO UPDATE SET
            stance = excluded.stance,
            last_updated = excluded.last_updated,
            updated_at = excluded.updated_at
        """,
        (tracked_user_id, asset_id, stance, now, now, now),
    )
    thesis_row = connection.execute(
        """
        SELECT id
        FROM user_asset_theses
        WHERE tracked_user_id = ? AND asset_id = ?
        """,
        (tracked_user_id, asset_id),
    ).fetchone()
    if thesis_row is None:
        raise RuntimeError("Failed to create thesis")
    thesis_id = int(thesis_row["id"])

    version_row = connection.execute(
        """
        SELECT COALESCE(MAX(version_number), 0) + 1 AS next_version
        FROM user_asset_thesis_versions
        WHERE thesis_id = ?
        """,
        (thesis_id,),
    ).fetchone()
    version_number = int(version_row["next_version"])

    cursor = connection.execute(
        """
        INSERT INTO user_asset_thesis_versions (
            thesis_id,
            version_number,
            summary,
            key_claims_json,
            catalysts_json,
            risks_json,
            valuation_logic,
            open_questions_json,
            evidence_post_ids_json,
            contradiction_post_ids_json,
            generated_by_model,
            prompt_version,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            thesis_id,
            version_number,
            summary,
            encode_json(key_claims),
            encode_json(catalysts),
            encode_json(risks),
            valuation_logic,
            encode_json(open_questions),
            encode_json(evidence_post_ids),
            encode_json(contradiction_post_ids),
            generated_by_model,
            prompt_version,
            now,
        ),
    )
    version_id = int(cursor.lastrowid)
    connection.execute(
        """
        UPDATE user_asset_theses
        SET current_version_id = ?
        WHERE id = ?
        """,
        (version_id, thesis_id),
    )
    return version_id


def start_ingestion_run(connection: sqlite3.Connection, *, source: str, handle: str) -> int:
    cursor = connection.execute(
        """
        INSERT INTO ingestion_runs (source, handle, status, started_at)
        VALUES (?, ?, 'running', ?)
        """,
        (source, handle, utc_now()),
    )
    return int(cursor.lastrowid)


def finish_ingestion_run(
    connection: sqlite3.Connection,
    *,
    run_id: int,
    status: str,
    posts_seen: int,
    posts_saved: int,
    notes: str = "",
) -> None:
    connection.execute(
        """
        UPDATE ingestion_runs
        SET status = ?, finished_at = ?, posts_seen = ?, posts_saved = ?, notes = ?
        WHERE id = ?
        """,
        (status, utc_now(), posts_seen, posts_saved, notes, run_id),
    )


def upsert_service_heartbeat(
    connection: sqlite3.Connection,
    *,
    name: str,
    status: str,
    last_started_at: str | None = None,
    last_error: str = "",
    metadata: Any | None = None,
) -> None:
    now = utc_now()
    connection.execute(
        """
        INSERT INTO service_heartbeats (
            name,
            status,
            last_started_at,
            last_heartbeat_at,
            last_error,
            metadata_json,
            updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(name) DO UPDATE SET
            status = excluded.status,
            last_started_at = COALESCE(excluded.last_started_at, service_heartbeats.last_started_at),
            last_heartbeat_at = excluded.last_heartbeat_at,
            last_error = excluded.last_error,
            metadata_json = excluded.metadata_json,
            updated_at = excluded.updated_at
        """,
        (
            name,
            status,
            last_started_at,
            now,
            last_error,
            encode_json(metadata or {}),
            now,
        ),
    )


def get_service_heartbeats(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT
            name,
            status,
            last_started_at,
            last_heartbeat_at,
            last_error,
            metadata_json,
            updated_at
        FROM service_heartbeats
        ORDER BY name
        """
    ).fetchall()


def summarize_database(connection: sqlite3.Connection) -> dict[str, int]:
    tables = [
        "tracked_users",
        "x_posts",
        "x_post_context",
        "assets",
        "asset_resolution_candidates",
        "asset_mentions",
        "user_asset_reference_prices",
        "market_prices",
        "market_data_failures",
        "user_asset_theses",
        "user_asset_thesis_versions",
        "ingestion_runs",
        "service_heartbeats",
    ]
    summary: dict[str, int] = {}
    for table in tables:
        row = connection.execute(f"SELECT COUNT(*) AS count FROM {table}").fetchone()
        summary[table] = int(row["count"])
    return summary
