from __future__ import annotations

import sqlite3
import json
from typing import Any


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def get_summary(connection: sqlite3.Connection) -> dict[str, int]:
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


def get_users(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            tracked_users.id,
            tracked_users.x_user_id,
            tracked_users.handle,
            tracked_users.display_name,
            tracked_users.last_seen_x_post_id,
            tracked_users.last_polled_at,
            COUNT(DISTINCT x_posts.x_post_id) AS post_count,
            COUNT(DISTINCT asset_mentions.id) AS mention_count
        FROM tracked_users
        LEFT JOIN x_posts ON x_posts.author_x_user_id = tracked_users.x_user_id
        LEFT JOIN asset_mentions ON asset_mentions.tracked_user_id = tracked_users.id
        WHERE tracked_users.active = 1
        GROUP BY tracked_users.id
        ORDER BY tracked_users.handle
        """
    ).fetchall()
    return [row_to_dict(row) for row in rows]


def get_service_status(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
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
    return [row_to_dict(row) for row in rows]


def get_assets(connection: sqlite3.Connection, *, tracked_user_id: int | None = None, limit: int = 100) -> list[dict[str, Any]]:
    params: list[Any] = []
    where_parts = ["assets.active = 1"]
    price_select = """
            NULL AS reference_price,
            NULL AS reference_currency,
            NULL AS reference_observed_at,
            NULL AS current_price,
            NULL AS current_price_source,
            NULL AS current_price_updated_at,
            NULL AS return_since_reference,
            NULL AS reference_precision,
            NULL AS reference_source,
    """
    price_join = ""
    if tracked_user_id:
        where_parts.append("asset_mentions.tracked_user_id = ?")
        params.append(tracked_user_id)
        price_select = """
            user_asset_reference_prices.reference_price,
            user_asset_reference_prices.reference_currency,
            user_asset_reference_prices.reference_observed_at,
            user_asset_reference_prices.current_price,
            user_asset_reference_prices.current_price_source,
            user_asset_reference_prices.current_price_updated_at,
            user_asset_reference_prices.return_since_reference,
            user_asset_reference_prices.reference_precision,
            user_asset_reference_prices.reference_source,
        """
        price_join = """
        LEFT JOIN user_asset_reference_prices
            ON user_asset_reference_prices.asset_id = assets.id
            AND user_asset_reference_prices.tracked_user_id = asset_mentions.tracked_user_id
        """
    where = f"WHERE {' AND '.join(where_parts)}"
    params.append(limit)

    rows = connection.execute(
        f"""
        SELECT
            assets.id,
            assets.symbol,
            assets.asset_type,
            assets.exchange,
            assets.currency,
            assets.provider_primary,
            assets.provider_symbol,
            assets.resolution_status,
            assets.resolution_source,
            assets.resolution_confidence,
            assets.instrument_name,
            assets.sector,
            assets.industry,
            {price_select}
            COUNT(asset_mentions.id) AS mention_count,
            MIN(asset_mentions.created_at_x) AS first_mentioned_at,
            MAX(asset_mentions.created_at_x) AS last_mentioned_at,
            SUM(CASE WHEN asset_mentions.mention_source = 'author_text' THEN 1 ELSE 0 END) AS author_mentions,
            SUM(CASE WHEN asset_mentions.mention_source != 'author_text' THEN 1 ELSE 0 END) AS context_mentions
        FROM assets
        JOIN asset_mentions ON asset_mentions.asset_id = assets.id
        {price_join}
        {where}
        GROUP BY assets.id
        ORDER BY mention_count DESC, last_mentioned_at DESC, assets.symbol
        LIMIT ?
        """,
        params,
    ).fetchall()
    return [row_to_dict(row) for row in rows]


def get_calls(connection: sqlite3.Connection, *, tracked_user_id: int, limit: int = 200) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            tracked_users.id AS tracked_user_id,
            tracked_users.handle,
            assets.id AS id,
            assets.symbol,
            assets.instrument_name,
            assets.sector,
            assets.industry,
            assets.asset_type,
            assets.exchange,
            assets.currency,
            assets.provider_primary,
            assets.provider_symbol,
            assets.resolution_status,
            assets.resolution_source,
            assets.resolution_confidence,
            user_asset_reference_prices.first_mention_post_id,
            MIN(asset_mentions.created_at_x) AS first_mentioned_at,
            user_asset_reference_prices.first_mention_time AS reference_first_mention_time,
            CASE
                WHEN user_asset_reference_prices.first_mention_time IS NOT NULL
                    AND user_asset_reference_prices.first_mention_time != MIN(asset_mentions.created_at_x)
                THEN 1
                ELSE 0
            END AS reference_is_stale,
            MAX(asset_mentions.created_at_x) AS last_mentioned_at,
            CASE
                WHEN user_asset_reference_prices.first_mention_time IS NOT NULL
                    AND user_asset_reference_prices.first_mention_time != MIN(asset_mentions.created_at_x)
                THEN NULL
                ELSE user_asset_reference_prices.reference_price
            END AS reference_price,
            CASE
                WHEN user_asset_reference_prices.first_mention_time IS NOT NULL
                    AND user_asset_reference_prices.first_mention_time != MIN(asset_mentions.created_at_x)
                THEN NULL
                ELSE user_asset_reference_prices.reference_currency
            END AS reference_currency,
            CASE
                WHEN user_asset_reference_prices.first_mention_time IS NOT NULL
                    AND user_asset_reference_prices.first_mention_time != MIN(asset_mentions.created_at_x)
                THEN NULL
                ELSE user_asset_reference_prices.reference_observed_at
            END AS reference_observed_at,
            CASE
                WHEN user_asset_reference_prices.first_mention_time IS NOT NULL
                    AND user_asset_reference_prices.first_mention_time != MIN(asset_mentions.created_at_x)
                THEN NULL
                ELSE user_asset_reference_prices.reference_source
            END AS reference_source,
            CASE
                WHEN user_asset_reference_prices.first_mention_time IS NOT NULL
                    AND user_asset_reference_prices.first_mention_time != MIN(asset_mentions.created_at_x)
                THEN NULL
                ELSE user_asset_reference_prices.reference_precision
            END AS reference_precision,
            user_asset_reference_prices.current_price,
            user_asset_reference_prices.current_price_source,
            user_asset_reference_prices.current_price_updated_at,
            CASE
                WHEN user_asset_reference_prices.first_mention_time IS NOT NULL
                    AND user_asset_reference_prices.first_mention_time != MIN(asset_mentions.created_at_x)
                THEN NULL
                ELSE user_asset_reference_prices.return_since_reference
            END AS return_since_reference,
            COUNT(DISTINCT asset_mentions.id) AS mention_count,
            COUNT(DISTINCT CASE WHEN asset_mentions.mention_source = 'author_text' THEN asset_mentions.id END) AS author_mentions,
            COUNT(DISTINCT CASE WHEN asset_mentions.mention_source != 'author_text' THEN asset_mentions.id END) AS context_mentions,
            user_asset_theses.stance,
            user_asset_theses.last_updated AS thesis_last_updated,
            user_asset_thesis_versions.version_number AS thesis_version,
            user_asset_thesis_versions.summary AS thesis_summary
        FROM asset_mentions
        JOIN tracked_users ON tracked_users.id = asset_mentions.tracked_user_id
        JOIN assets ON assets.id = asset_mentions.asset_id
        LEFT JOIN user_asset_reference_prices
            ON user_asset_reference_prices.tracked_user_id = tracked_users.id
            AND user_asset_reference_prices.asset_id = assets.id
        LEFT JOIN user_asset_theses
            ON user_asset_theses.tracked_user_id = tracked_users.id
            AND user_asset_theses.asset_id = assets.id
        LEFT JOIN user_asset_thesis_versions
            ON user_asset_thesis_versions.id = user_asset_theses.current_version_id
        WHERE assets.active = 1
            AND tracked_users.id = ?
        GROUP BY tracked_users.id, assets.id
        ORDER BY
            reference_price IS NULL,
            return_since_reference DESC,
            mention_count DESC,
            last_mentioned_at DESC,
            assets.symbol
        LIMIT ?
        """,
        (tracked_user_id, limit),
    ).fetchall()
    return [row_to_dict(row) for row in rows]


def get_asset_review_queue(connection: sqlite3.Connection, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            assets.id,
            assets.symbol,
            assets.asset_type,
            assets.exchange,
            assets.currency,
            assets.provider_primary,
            assets.provider_symbol,
            assets.resolution_status,
            assets.resolution_source,
            assets.resolution_confidence,
            assets.instrument_name,
            assets.sector,
            assets.industry,
            COUNT(DISTINCT asset_mentions.id) AS mention_count,
            COUNT(DISTINCT asset_mentions.tracked_user_id) AS user_count,
            MIN(asset_mentions.created_at_x) AS first_mentioned_at,
            MAX(asset_mentions.created_at_x) AS last_mentioned_at,
            COUNT(DISTINCT CASE WHEN asset_mentions.mention_source = 'author_text' THEN asset_mentions.id END) AS author_mentions,
            COUNT(DISTINCT CASE WHEN asset_mentions.mention_source != 'author_text' THEN asset_mentions.id END) AS context_mentions,
            COUNT(DISTINCT asset_resolution_candidates.id) AS candidate_count,
            top_candidate.provider AS top_provider,
            top_candidate.provider_symbol AS top_provider_symbol,
            top_candidate.asset_type AS top_asset_type,
            top_candidate.exchange AS top_exchange,
            top_candidate.currency AS top_currency,
            top_candidate.instrument_name AS top_instrument_name,
            top_candidate.confidence AS top_confidence,
            CASE
                WHEN COALESCE(assets.resolution_status, 'unresolved') IN ('unresolved', 'error', 'unknown') THEN 'needs resolution'
                WHEN COALESCE(assets.resolution_status, 'unresolved') = 'ambiguous' THEN 'ambiguous'
                WHEN assets.symbol LIKE '%-%' THEN 'suspicious symbol'
                WHEN LENGTH(assets.symbol) > 5 THEN 'long symbol'
                WHEN COALESCE(assets.asset_type, 'unknown') = 'unknown' THEN 'unknown type'
                WHEN assets.resolution_confidence IS NOT NULL AND assets.resolution_confidence < 0.75 THEN 'low confidence'
                ELSE 'review'
            END AS review_reason
        FROM assets
        JOIN asset_mentions ON asset_mentions.asset_id = assets.id
        LEFT JOIN asset_resolution_candidates
            ON asset_resolution_candidates.asset_id = assets.id
        LEFT JOIN asset_resolution_candidates top_candidate
            ON top_candidate.asset_id = assets.id
            AND top_candidate.candidate_rank = 1
        WHERE assets.active = 1
            AND (
                COALESCE(assets.resolution_status, 'unresolved') IN ('unresolved', 'error', 'unknown', 'ambiguous')
                OR COALESCE(assets.asset_type, 'unknown') = 'unknown'
                OR assets.symbol LIKE '%-%'
                OR LENGTH(assets.symbol) > 5
                OR (assets.resolution_confidence IS NOT NULL AND assets.resolution_confidence < 0.75)
            )
        GROUP BY assets.id
        ORDER BY
            CASE
                WHEN COALESCE(assets.resolution_status, 'unresolved') IN ('unresolved', 'error', 'unknown') THEN 0
                WHEN COALESCE(assets.resolution_status, 'unresolved') = 'ambiguous' THEN 1
                WHEN assets.symbol LIKE '%-%' THEN 2
                WHEN LENGTH(assets.symbol) > 5 THEN 3
                ELSE 4
            END,
            mention_count DESC,
            last_mentioned_at DESC,
            assets.symbol
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [row_to_dict(row) for row in rows]


def get_asset_candidates(connection: sqlite3.Connection, *, asset_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            id,
            candidate_rank,
            provider,
            provider_symbol,
            asset_type,
            exchange,
            currency,
            instrument_name,
            mic_code,
            country,
            confidence,
            created_at
        FROM asset_resolution_candidates
        WHERE asset_id = ?
        ORDER BY candidate_rank, confidence DESC, id
        """,
        (asset_id,),
    ).fetchall()
    return [row_to_dict(row) for row in rows]


def get_posts(
    connection: sqlite3.Connection,
    *,
    tracked_user_id: int | None = None,
    asset_id: int | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    params: list[Any] = []
    joins = ["JOIN tracked_users ON tracked_users.x_user_id = x_posts.author_x_user_id"]
    where_parts: list[str] = []

    if asset_id:
        joins.append("JOIN asset_mentions ON asset_mentions.x_post_id = x_posts.x_post_id")
        where_parts.append("asset_mentions.asset_id = ?")
        params.append(asset_id)

    if tracked_user_id:
        where_parts.append("tracked_users.id = ?")
        params.append(tracked_user_id)

    where = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
    params.append(limit)

    rows = connection.execute(
        f"""
        SELECT DISTINCT
            x_posts.x_post_id,
            x_posts.text,
            x_posts.created_at_x,
            x_posts.post_type,
            x_posts.conversation_id,
            x_posts.in_reply_to_post_id,
            tracked_users.id AS tracked_user_id,
            tracked_users.handle,
        GROUP_CONCAT(DISTINCT assets.symbol) AS symbols
        FROM x_posts
        {' '.join(joins)}
        LEFT JOIN asset_mentions all_mentions ON all_mentions.x_post_id = x_posts.x_post_id
        LEFT JOIN assets ON assets.id = all_mentions.asset_id AND assets.active = 1
        {where}
        GROUP BY x_posts.x_post_id
        ORDER BY x_posts.created_at_x DESC
        LIMIT ?
        """,
        params,
    ).fetchall()
    return [row_to_dict(row) for row in rows]


def get_post_context(connection: sqlite3.Connection, *, child_x_post_id: str) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            context_type,
            parent_x_post_id,
            parent_author_handle,
            parent_text,
            availability_status
        FROM x_post_context
        WHERE child_x_post_id = ?
        ORDER BY id
        """,
        (child_x_post_id,),
    ).fetchall()
    return [row_to_dict(row) for row in rows]


def _decode_json(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return fallback


def get_thesis(connection: sqlite3.Connection, *, tracked_user_id: int, asset_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            user_asset_theses.id AS thesis_id,
            user_asset_theses.stance,
            user_asset_theses.last_updated,
            user_asset_thesis_versions.version_number,
            user_asset_thesis_versions.summary,
            user_asset_thesis_versions.key_claims_json,
            user_asset_thesis_versions.catalysts_json,
            user_asset_thesis_versions.risks_json,
            user_asset_thesis_versions.valuation_logic,
            user_asset_thesis_versions.open_questions_json,
            user_asset_thesis_versions.evidence_post_ids_json,
            user_asset_thesis_versions.contradiction_post_ids_json,
            user_asset_thesis_versions.generated_by_model,
            user_asset_thesis_versions.prompt_version,
            user_asset_thesis_versions.created_at,
            tracked_users.handle,
            assets.symbol
        FROM user_asset_theses
        JOIN user_asset_thesis_versions
            ON user_asset_thesis_versions.id = user_asset_theses.current_version_id
        JOIN tracked_users ON tracked_users.id = user_asset_theses.tracked_user_id
        JOIN assets ON assets.id = user_asset_theses.asset_id
        WHERE user_asset_theses.tracked_user_id = ?
            AND user_asset_theses.asset_id = ?
        """,
        (tracked_user_id, asset_id),
    ).fetchone()
    if row is None:
        return None

    thesis = row_to_dict(row)
    for key in [
        "key_claims_json",
        "catalysts_json",
        "risks_json",
        "open_questions_json",
        "evidence_post_ids_json",
        "contradiction_post_ids_json",
    ]:
        thesis[key.replace("_json", "")] = _decode_json(thesis.pop(key), [])
    return thesis
