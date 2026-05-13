from __future__ import annotations

import argparse
import base64
import binascii
import hmac
import json
import sys
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.dashboard_repository import (
    get_asset_candidates,
    get_asset_review_queue,
    get_assets,
    get_calls,
    get_post_context,
    get_posts,
    get_service_status,
    get_summary,
    get_thesis,
    get_users,
)
from backend.settings import Settings, load_settings
from backend.storage import connect_db, initialize_database, manual_bind_asset, suppress_asset


LOCAL_BIND_HOSTS = {"127.0.0.1", "localhost", "::1", ""}


@dataclass(frozen=True)
class DashboardSecurityConfig:
    auth_enabled: bool
    username: str
    password: str
    public_mode: bool
    allow_mutations: bool


def host_is_local(host: str) -> bool:
    return host.strip().lower() in LOCAL_BIND_HOSTS


def build_security_config(settings: Settings, *, host: str) -> DashboardSecurityConfig:
    public_bind = not host_is_local(host)
    auth_enabled = bool(settings.dashboard_auth_password) or settings.dashboard_public_mode or public_bind
    if auth_enabled and not settings.dashboard_auth_password:
        raise ValueError(
            "DASHBOARD_AUTH_PASSWORD is required when DASHBOARD_PUBLIC_MODE=true "
            "or when binding the dashboard outside localhost."
        )

    if settings.dashboard_allow_mutations is None:
        allow_mutations = not auth_enabled and not public_bind and not settings.dashboard_public_mode
    else:
        allow_mutations = settings.dashboard_allow_mutations

    return DashboardSecurityConfig(
        auth_enabled=auth_enabled,
        username=settings.dashboard_auth_username,
        password=settings.dashboard_auth_password,
        public_mode=settings.dashboard_public_mode or public_bind,
        allow_mutations=allow_mutations,
    )


HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Research Dashboard</title>
  <link rel="preconnect" href="https://rsms.me/">
  <link rel="stylesheet" href="https://rsms.me/inter/inter.css">
  <style>
    :root {
      color-scheme: dark;
      --bg: #07090f;
      --bg-2: #0b0e16;
      --surface: #111522;
      --surface-2: #161b2c;
      --surface-3: #1c2238;
      --line: #1f2740;
      --line-2: #2a3454;
      --text: #e8ecf5;
      --muted: #7a8aa3;
      --muted-2: #525e75;
      --accent: #6691ff;
      --accent-2: #8b6bff;
      --accent-soft: rgba(102, 145, 255, 0.14);
      --pos: #29d391;
      --pos-soft: rgba(41, 211, 145, 0.14);
      --neg: #ff5c7a;
      --neg-soft: rgba(255, 92, 122, 0.14);
      --warn: #f5b54a;
      --warn-soft: rgba(245, 181, 74, 0.14);
      --info: #6691ff;
      --chip: #1a2138;
      --shadow: 0 1px 0 rgba(255, 255, 255, 0.03), 0 8px 24px rgba(0, 0, 0, 0.32);
    }
    * { box-sizing: border-box; }
    html, body { height: 100%; }
    body {
      margin: 0;
      min-width: 320px;
      background:
        radial-gradient(1200px 600px at 80% -10%, rgba(139, 107, 255, 0.07), transparent 60%),
        radial-gradient(900px 500px at 0% 0%, rgba(102, 145, 255, 0.06), transparent 55%),
        var(--bg);
      color: var(--text);
      font-family: 'Inter', ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      font-feature-settings: 'cv11', 'ss01', 'ss03';
      letter-spacing: -0.005em;
      -webkit-font-smoothing: antialiased;
    }
    button { font-family: inherit; }
    a { color: var(--accent); text-decoration: none; }
    .num { font-variant-numeric: tabular-nums; font-feature-settings: 'tnum' 1; }

    /* ---------- Top bar ---------- */
    .topbar {
      position: sticky;
      top: 0;
      z-index: 6;
      backdrop-filter: blur(14px);
      background: rgba(7, 9, 15, 0.72);
      border-bottom: 1px solid var(--line);
    }
    .topbar-inner {
      display: grid;
      grid-template-columns: minmax(220px, auto) 1fr auto;
      align-items: center;
      gap: 16px;
      padding: 14px 22px;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .brand-mark {
      width: 28px;
      height: 28px;
      border-radius: 7px;
      background: linear-gradient(135deg, var(--accent) 0%, var(--accent-2) 100%);
      box-shadow: 0 4px 14px rgba(102, 145, 255, 0.35), inset 0 1px 0 rgba(255,255,255,0.18);
      position: relative;
    }
    .brand-mark::after {
      content: "";
      position: absolute;
      inset: 6px;
      border-radius: 4px;
      background: rgba(7, 9, 15, 0.55);
      box-shadow: inset 0 0 0 1px rgba(255,255,255,0.1);
    }
    .brand-text {
      display: flex;
      flex-direction: column;
      line-height: 1.1;
    }
    .brand-text b { font-size: 14px; font-weight: 700; letter-spacing: -0.01em; }
    .brand-text small { font-size: 11px; color: var(--muted); letter-spacing: 0.06em; text-transform: uppercase; }

    .service-row {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      justify-content: center;
    }
    .svc-pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 6px 10px;
      border-radius: 999px;
      border: 1px solid var(--line);
      background: var(--surface);
      font-size: 11.5px;
      color: var(--muted);
      line-height: 1;
      white-space: nowrap;
    }
    .svc-pill .dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--muted-2);
      box-shadow: 0 0 0 0 transparent;
    }
    .svc-pill.running .dot {
      background: var(--pos);
      box-shadow: 0 0 0 4px var(--pos-soft);
      animation: pulse 2.4s ease-in-out infinite;
    }
    .svc-pill.error .dot { background: var(--neg); box-shadow: 0 0 0 4px var(--neg-soft); }
    .svc-pill.running { color: var(--text); border-color: var(--line-2); }
    .svc-pill.error { color: var(--text); border-color: rgba(255, 92, 122, 0.4); }
    .svc-pill b { color: var(--text); font-weight: 600; }
    @keyframes pulse {
      0%, 100% { box-shadow: 0 0 0 4px var(--pos-soft); }
      50% { box-shadow: 0 0 0 7px rgba(41, 211, 145, 0.05); }
    }

    .top-controls { display: flex; align-items: center; gap: 8px; justify-self: end; }
    .select, .btn {
      height: 36px;
      padding: 0 12px;
      border-radius: 9px;
      border: 1px solid var(--line);
      background: var(--surface);
      color: var(--text);
      font-size: 13px;
      letter-spacing: -0.005em;
      transition: border-color 0.15s, background 0.15s;
    }
    .select { min-width: 220px; padding-right: 32px; appearance: none;
      background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12' fill='none'><path d='M3 4.5l3 3 3-3' stroke='%237a8aa3' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/></svg>");
      background-repeat: no-repeat;
      background-position: right 10px center;
    }
    .select:hover, .btn:hover { border-color: var(--line-2); }
    .btn { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
    .btn:hover { background: var(--surface-2); }
    .btn.primary { background: linear-gradient(180deg, var(--accent) 0%, #4a78ec 100%); border-color: transparent; color: white; font-weight: 600; }
    .btn.primary:hover { filter: brightness(1.08); }
    .btn.ghost { background: transparent; }
    .btn .ico { width: 14px; height: 14px; opacity: 0.85; }

    /* ---------- KPI strip ---------- */
    .kpis {
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 12px;
      padding: 18px 22px 4px;
    }
    .kpi {
      position: relative;
      background: linear-gradient(180deg, var(--surface) 0%, var(--bg-2) 100%);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 16px 18px;
      box-shadow: var(--shadow);
      overflow: hidden;
    }
    .kpi::before {
      content: "";
      position: absolute;
      inset: 0;
      background: radial-gradient(420px 120px at 0% 0%, var(--kpi-glow, transparent), transparent 60%);
      pointer-events: none;
    }
    .kpi label {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 11px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--muted);
    }
    .kpi label .swatch {
      width: 6px; height: 6px; border-radius: 50%;
      background: var(--kpi-color, var(--accent));
    }
    .kpi .value {
      margin-top: 8px;
      font-size: 28px;
      font-weight: 700;
      letter-spacing: -0.02em;
      line-height: 1.05;
    }
    .kpi .sub {
      margin-top: 4px;
      font-size: 12px;
      color: var(--muted);
    }
    .kpi .sub.pos { color: var(--pos); }
    .kpi .sub.neg { color: var(--neg); }

    /* ---------- Main shell ---------- */
    main {
      display: grid;
      grid-template-columns: 360px minmax(0, 1fr);
      gap: 16px;
      padding: 16px 22px 28px;
      min-height: calc(100vh - 240px);
    }
    main.ledger-main {
      grid-template-columns: minmax(520px, 0.85fr) minmax(560px, 1.15fr);
      align-items: start;
    }
    .panel {
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 14px;
      box-shadow: var(--shadow);
      overflow: hidden;
      display: flex;
      flex-direction: column;
      min-width: 0;
    }
    .panel-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 12px 14px;
      border-bottom: 1px solid var(--line);
    }
    .panel-head h2 {
      margin: 0;
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--muted);
      font-weight: 700;
    }
    .panel-meta { color: var(--muted); font-size: 12px; }

    .calls-panel {
      min-height: calc(100vh - 260px);
    }
    .call-toolbar {
      display: grid;
      grid-template-columns: minmax(170px, 1fr) minmax(126px, auto) minmax(118px, auto);
      gap: 8px;
      padding: 10px 12px;
      border-bottom: 1px solid var(--line);
      background: var(--bg-2);
    }
    .table-wrap {
      overflow: auto;
      min-height: 0;
      max-height: calc(100vh - 338px);
    }
    .calls-table {
      width: 100%;
      border-collapse: separate;
      border-spacing: 0;
      min-width: 820px;
    }
    .calls-table th {
      position: sticky;
      top: 0;
      z-index: 2;
      background: var(--surface);
      border-bottom: 1px solid var(--line);
      color: var(--muted);
      font-size: 10.5px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      text-align: left;
      padding: 9px 8px;
      white-space: normal;
    }
    .th-stack {
      display: grid;
      gap: 6px;
      min-width: 88px;
    }
    .calls-table th:first-child .th-stack {
      min-width: 118px;
    }
    .th-stack label {
      color: var(--muted);
      font-size: 10.5px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      font-weight: 700;
    }
    .th-stack input,
    .th-stack select {
      width: 100%;
      min-width: 0;
      height: 28px;
      border-radius: 8px;
      border: 1px solid var(--line);
      background-color: var(--bg-2);
      color: var(--text);
      font-size: 11.5px;
      text-transform: none;
      letter-spacing: 0;
    }
    .th-stack input {
      padding: 0 9px;
    }
    .th-stack select {
      padding: 0 24px 0 9px;
      appearance: none;
      background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12' fill='none'><path d='M3 4.5l3 3 3-3' stroke='%237a8aa3' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/></svg>");
      background-repeat: no-repeat;
      background-position: right 8px center;
    }
    .th-stack input:focus,
    .th-stack select:focus {
      outline: 2px solid var(--accent-soft);
      border-color: var(--accent);
    }
    .calls-table td {
      border-bottom: 1px solid var(--line);
      padding: 10px 8px;
      vertical-align: middle;
      font-size: 12.5px;
    }
    .calls-table tbody tr {
      cursor: pointer;
      transition: background 0.14s;
    }
    .calls-table tbody tr:hover {
      background: var(--surface-2);
    }
    .calls-table tbody tr.active {
      background: linear-gradient(90deg, var(--accent-soft) 0%, rgba(102, 145, 255, 0.03) 100%);
    }
    .ticker-cell {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
    }
    .ticker-mark {
      width: 30px;
      height: 30px;
      border-radius: 8px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      background: var(--surface-3);
      border: 1px solid var(--line-2);
      color: var(--accent);
      font-size: 11px;
      font-weight: 800;
      flex-shrink: 0;
    }
    .ticker-main {
      min-width: 0;
    }
    .ticker-main b {
      display: block;
      font-size: 13px;
      letter-spacing: -0.01em;
    }
    .ticker-main span {
      display: block;
      max-width: 180px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      color: var(--muted);
      font-size: 11.5px;
      margin-top: 2px;
    }
    .sector-pill {
      display: inline-flex;
      align-items: center;
      border-radius: 999px;
      background: var(--surface-3);
      color: var(--muted);
      border: 1px solid var(--line);
      padding: 4px 8px;
      font-size: 11.5px;
      font-weight: 600;
      white-space: nowrap;
    }
    .thesis-dot {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      color: var(--muted);
      white-space: nowrap;
    }
    .thesis-dot::before {
      content: "";
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--muted-2);
    }
    .thesis-dot.fresh::before { background: var(--pos); box-shadow: 0 0 0 4px var(--pos-soft); }
    .thesis-dot.stale::before { background: var(--warn); box-shadow: 0 0 0 4px var(--warn-soft); }

    /* ---------- Sidebar tabs / filters ---------- */
    .seg {
      display: inline-flex;
      background: var(--bg-2);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 3px;
    }
    .seg button {
      border: 0;
      background: transparent;
      color: var(--muted);
      font-size: 12px;
      font-weight: 600;
      padding: 6px 11px;
      border-radius: 7px;
      cursor: pointer;
      letter-spacing: -0.005em;
    }
    .seg button.active {
      background: var(--surface-3);
      color: var(--text);
      box-shadow: inset 0 0 0 1px var(--line-2);
    }
    .seg button .badge {
      display: inline-block;
      margin-left: 6px;
      min-width: 18px;
      height: 16px;
      line-height: 16px;
      padding: 0 5px;
      border-radius: 8px;
      background: var(--warn-soft);
      color: var(--warn);
      font-size: 10px;
      font-weight: 700;
      text-align: center;
    }

    .filter-row {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 10px 14px;
      border-bottom: 1px solid var(--line);
    }
    .filter-row .seg { flex-shrink: 0; }
    .search {
      flex: 1;
      min-width: 0;
      height: 32px;
      border-radius: 8px;
      border: 1px solid var(--line);
      background: var(--bg-2);
      color: var(--text);
      padding: 0 10px 0 30px;
      font-size: 12.5px;
      background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 14 14' fill='none'><circle cx='6' cy='6' r='4' stroke='%237a8aa3' stroke-width='1.4'/><path d='M9 9l3 3' stroke='%237a8aa3' stroke-width='1.4' stroke-linecap='round'/></svg>");
      background-repeat: no-repeat;
      background-position: 9px center;
    }
    .search:focus, .select:focus { outline: 2px solid var(--accent-soft); outline-offset: 0; border-color: var(--accent); }
    .sort-select {
      height: 32px;
      border-radius: 8px;
      border: 1px solid var(--line);
      background: var(--bg-2);
      color: var(--text);
      font-size: 12.5px;
      padding: 0 26px 0 10px;
      appearance: none;
      background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12' fill='none'><path d='M3 4.5l3 3 3-3' stroke='%237a8aa3' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/></svg>");
      background-repeat: no-repeat;
      background-position: right 8px center;
    }

    .list-scroll {
      overflow: auto;
      flex: 1;
      min-height: 0;
    }
    .list-scroll::-webkit-scrollbar { width: 10px; height: 10px; }
    .list-scroll::-webkit-scrollbar-thumb { background: var(--line); border-radius: 8px; }
    .list-scroll::-webkit-scrollbar-thumb:hover { background: var(--line-2); }

    /* ---------- Asset rows ---------- */
    .asset-row {
      width: 100%;
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 12px;
      padding: 13px 14px;
      border: 0;
      border-bottom: 1px solid var(--line);
      background: transparent;
      color: var(--text);
      cursor: pointer;
      text-align: left;
      transition: background 0.15s;
    }
    .asset-row:hover { background: var(--surface-2); }
    .asset-row.active {
      background: linear-gradient(90deg, var(--accent-soft) 0%, transparent 80%);
      border-left: 2px solid var(--accent);
      padding-left: 12px;
    }
    .asset-symbol-row {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
    }
    .asset-symbol {
      font-weight: 700;
      letter-spacing: -0.01em;
      font-size: 14px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .asset-name {
      font-size: 11.5px;
      color: var(--muted);
      margin-top: 2px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .asset-meta {
      margin-top: 6px;
      color: var(--muted-2);
      font-size: 11px;
    }
    .asset-right {
      display: flex;
      flex-direction: column;
      align-items: flex-end;
      gap: 5px;
      min-width: 60px;
    }
    .ret-pill {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 3px 8px;
      border-radius: 7px;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: -0.01em;
    }
    .ret-pill.pos { background: var(--pos-soft); color: var(--pos); }
    .ret-pill.neg { background: var(--neg-soft); color: var(--neg); }
    .ret-pill.flat { background: var(--surface-3); color: var(--muted); }
    .count-pill {
      font-size: 11px;
      color: var(--muted);
      background: var(--surface-3);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 2px 7px;
      font-weight: 600;
    }
    .badges {
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
      margin-top: 7px;
    }
    .badge {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      min-height: 19px;
      border-radius: 999px;
      background: var(--chip);
      color: var(--muted);
      padding: 2px 8px;
      font-size: 10.5px;
      font-weight: 600;
      letter-spacing: 0.01em;
      border: 1px solid transparent;
    }
    .badge.resolved { color: var(--pos); background: var(--pos-soft); }
    .badge.ambiguous { color: var(--warn); background: var(--warn-soft); }
    .badge.unresolved, .badge.error { color: var(--neg); background: var(--neg-soft); }
    .badge.dim { color: var(--muted-2); }

    /* ---------- Detail / right pane ---------- */
    .detail-empty {
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 12px;
      padding: 60px 24px;
      color: var(--muted);
      text-align: center;
    }
    .detail-empty .glyph {
      width: 56px;
      height: 56px;
      border-radius: 16px;
      background: linear-gradient(180deg, var(--surface-3), var(--surface-2));
      border: 1px solid var(--line);
      display: flex;
      align-items: center;
      justify-content: center;
      color: var(--accent);
      font-size: 24px;
      font-weight: 800;
    }
    .detail-empty h3 { margin: 0; color: var(--text); font-weight: 600; font-size: 15px; }
    .detail-empty p { margin: 0; max-width: 360px; font-size: 13px; line-height: 1.5; }

    .detail-head {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 16px;
      padding: 18px 20px;
      border-bottom: 1px solid var(--line);
      background: linear-gradient(180deg, var(--surface) 0%, var(--bg-2) 100%);
    }
    .detail-title { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
    .detail-symbol-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .detail-symbol { font-size: 22px; font-weight: 800; letter-spacing: -0.02em; }
    .detail-name { color: var(--muted); font-size: 13px; }
    .detail-actions { display: flex; gap: 6px; align-items: center; flex-shrink: 0; }
    .price-row {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 1px;
      background: var(--line);
      border-bottom: 1px solid var(--line);
    }
    .price-cell {
      background: var(--surface);
      padding: 14px 20px;
    }
    .price-cell label {
      display: block;
      font-size: 10.5px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--muted);
      margin-bottom: 6px;
    }
    .price-cell .v { font-size: 19px; font-weight: 700; letter-spacing: -0.015em; }
    .price-cell .v.pos { color: var(--pos); }
    .price-cell .v.neg { color: var(--neg); }
    .price-cell .src { font-size: 11px; color: var(--muted-2); margin-top: 4px; }

    .tab-bar {
      display: flex;
      gap: 4px;
      padding: 8px 12px;
      border-bottom: 1px solid var(--line);
      background: var(--bg-2);
    }
    .tab-bar button {
      border: 0;
      background: transparent;
      color: var(--muted);
      font-size: 12.5px;
      font-weight: 600;
      padding: 8px 12px;
      border-radius: 8px;
      cursor: pointer;
      letter-spacing: -0.005em;
    }
    .tab-bar button:hover { background: var(--surface-2); color: var(--text); }
    .tab-bar button.active { background: var(--surface-3); color: var(--text); box-shadow: inset 0 0 0 1px var(--line-2); }
    .tab-content { padding: 0; }

    /* ---------- Thesis card ---------- */
    .thesis-card {
      padding: 18px 20px 20px;
    }
    .thesis-stance {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      background: var(--accent-soft);
      color: var(--accent);
      border: 1px solid rgba(102, 145, 255, 0.25);
    }
    .thesis-stance.bullish { background: var(--pos-soft); color: var(--pos); border-color: rgba(41, 211, 145, 0.25); }
    .thesis-stance.bearish { background: var(--neg-soft); color: var(--neg); border-color: rgba(255, 92, 122, 0.3); }
    .thesis-stance.neutral, .thesis-stance.mixed { background: var(--warn-soft); color: var(--warn); border-color: rgba(245, 181, 74, 0.28); }
    .thesis-summary {
      font-size: 14.5px;
      line-height: 1.55;
      margin: 14px 0 4px;
      color: var(--text);
    }
    .thesis-meta {
      color: var(--muted);
      font-size: 11.5px;
      letter-spacing: -0.005em;
    }
    .thesis-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 12px;
      margin-top: 18px;
    }
    .thesis-section {
      background: var(--bg-2);
      border: 1px solid var(--line);
      border-radius: 11px;
      padding: 12px 14px;
      min-width: 0;
    }
    .thesis-section h3 {
      margin: 0 0 8px;
      color: var(--muted);
      font-size: 10.5px;
      text-transform: uppercase;
      letter-spacing: 0.09em;
      font-weight: 700;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .thesis-section h3 .dot {
      width: 6px; height: 6px; border-radius: 50%; background: var(--accent);
    }
    .thesis-section.claims h3 .dot { background: var(--accent); }
    .thesis-section.catalysts h3 .dot { background: var(--pos); }
    .thesis-section.risks h3 .dot { background: var(--neg); }
    .thesis-section.questions h3 .dot { background: var(--warn); }
    .thesis-section.valuation h3 .dot { background: var(--accent-2); }
    .thesis-section ul {
      margin: 0;
      padding: 0 0 0 16px;
      color: var(--text);
      font-size: 13px;
      line-height: 1.5;
    }
    .thesis-section ul li { margin-bottom: 4px; }
    .thesis-section .text { color: var(--text); font-size: 13px; line-height: 1.5; }

    /* ---------- Posts feed ---------- */
    .feed-list { padding: 8px 0 12px; }
    .post {
      padding: 14px 20px;
      border-bottom: 1px solid var(--line);
      transition: background 0.15s;
    }
    .post:hover { background: var(--surface-2); }
    .post:last-child { border-bottom: 0; }
    .post-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 8px;
    }
    .post-author {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 13px;
    }
    .avatar {
      width: 26px; height: 26px;
      border-radius: 50%;
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      display: flex; align-items: center; justify-content: center;
      font-size: 11px; font-weight: 700;
      color: white;
      letter-spacing: -0.02em;
    }
    .handle { color: var(--text); font-weight: 600; }
    .post-time { color: var(--muted); font-size: 12px; margin-left: 6px; }
    .type-pill {
      font-size: 10px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      font-weight: 700;
      color: var(--muted);
      background: var(--surface-3);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 3px 7px;
    }
    .type-pill.reply { color: var(--accent); border-color: rgba(102, 145, 255, 0.3); background: var(--accent-soft); }
    .type-pill.quote { color: var(--accent-2); border-color: rgba(139, 107, 255, 0.3); background: rgba(139, 107, 255, 0.12); }
    .post-text {
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      line-height: 1.55;
      font-size: 14px;
      color: var(--text);
    }
    .symbols { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
    .symbol-chip {
      border: 1px solid rgba(41, 211, 145, 0.25);
      background: var(--pos-soft);
      color: var(--pos);
      border-radius: 6px;
      padding: 2px 8px;
      font-size: 11.5px;
      font-weight: 700;
      letter-spacing: -0.01em;
    }
    .context {
      margin-top: 10px;
      border-left: 2px solid var(--line-2);
      padding: 6px 10px 6px 12px;
      color: var(--muted);
      font-size: 12.5px;
      line-height: 1.5;
      background: var(--bg-2);
      border-radius: 0 8px 8px 0;
    }
    .context strong { color: var(--text); font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.07em; margin-right: 6px; }

    /* ---------- Review queue ---------- */
    .review-row {
      padding: 12px 14px;
      border-bottom: 1px solid var(--line);
      background: transparent;
    }
    .review-row:hover { background: var(--surface-2); }
    .review-top {
      display: flex;
      justify-content: space-between;
      gap: 10px;
    }
    .review-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      justify-content: flex-end;
    }
    .mini-btn {
      height: 28px;
      border: 1px solid var(--line);
      border-radius: 7px;
      background: var(--surface-2);
      color: var(--text);
      padding: 0 9px;
      font: inherit;
      font-size: 11.5px;
      font-weight: 600;
      line-height: 1;
      cursor: pointer;
      transition: border-color 0.15s, background 0.15s;
    }
    .mini-btn:hover { border-color: var(--accent); }
    .mini-btn.danger { color: var(--neg); }
    .mini-btn.danger:hover { border-color: var(--neg); }
    .mini-btn.go { background: var(--accent-soft); color: var(--accent); border-color: rgba(102, 145, 255, 0.35); }
    .mini-btn.go:hover { background: var(--accent); color: white; border-color: var(--accent); }

    .review-editor {
      margin-top: 10px;
      border-top: 1px dashed var(--line);
      padding-top: 10px;
    }
    .field-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
    .field-grid input, .field-grid select {
      width: 100%;
      min-width: 0;
      height: 32px;
      border: 1px solid var(--line);
      border-radius: 7px;
      background: var(--bg-2);
      color: var(--text);
      padding: 0 10px;
      font: inherit;
      font-size: 12px;
    }
    .field-grid input:focus, .field-grid select:focus { outline: 2px solid var(--accent-soft); border-color: var(--accent); }
    .field-wide { grid-column: 1 / -1; }
    .candidate-list { display: grid; gap: 6px; margin: 10px 0 0; }
    .candidate {
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 8px 10px;
      color: var(--muted);
      font-size: 11.5px;
      line-height: 1.45;
      background: var(--bg-2);
    }
    .candidate strong { color: var(--text); font-size: 12.5px; }

    .empty {
      color: var(--muted);
      padding: 30px 20px;
      text-align: center;
      font-size: 13px;
    }

    /* ---------- Responsive ---------- */
    @media (max-width: 1180px) {
      .kpis { grid-template-columns: repeat(3, 1fr); }
      .kpis .kpi:nth-child(4), .kpis .kpi:nth-child(5) { grid-column: span 1; }
      main.ledger-main {
        grid-template-columns: minmax(440px, 0.82fr) minmax(460px, 1.18fr);
      }
    }
    @media (max-width: 960px) {
      .topbar-inner { grid-template-columns: 1fr; }
      .service-row { justify-content: flex-start; }
      .top-controls { justify-self: start; }
      .kpis { grid-template-columns: repeat(2, 1fr); padding: 14px; }
      main { grid-template-columns: 1fr; padding: 14px; }
      main.ledger-main { grid-template-columns: 1fr; }
      .call-toolbar { grid-template-columns: 1fr; }
      .table-wrap { max-height: 520px; }
      .price-row { grid-template-columns: 1fr; }
      .thesis-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <div class="brand-mark"></div>
        <div class="brand-text">
          <b>Research Dashboard</b>
          <small>X Signal &middot; Asset Theses</small>
        </div>
      </div>
      <div class="service-row" id="serviceRow"></div>
      <div class="top-controls">
        <select class="select" id="userSelect" aria-label="Tracked user"></select>
        <button class="btn ghost" id="refreshBtn" title="Refresh data">
          <svg class="ico" viewBox="0 0 16 16" fill="none"><path d="M2 8a6 6 0 0 1 10.32-4.18M14 8a6 6 0 0 1-10.32 4.18M14 2v4h-4M2 14v-4h4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>
          Refresh
        </button>
      </div>
    </div>
  </header>

  <div class="kpis" id="kpis"></div>

  <main class="ledger-main">
    <section class="panel calls-panel">
      <div class="panel-head">
        <h2>Calls Ledger</h2>
        <span class="panel-meta" id="callsScope"></span>
      </div>
      <div class="call-toolbar">
        <input class="search" id="assetSearch" placeholder="Search ticker, company, sector">
        <select class="sort-select" id="assetSort">
          <option value="best">Best return</option>
          <option value="worst">Worst return</option>
          <option value="mentions">Most mentions</option>
          <option value="recent">Most recent mention</option>
          <option value="first">First captured</option>
          <option value="symbol">Ticker A to Z</option>
        </select>
        <select class="sort-select" id="assetStatus">
          <option value="all">All calls</option>
          <option value="priced">Priced</option>
          <option value="unpriced">Needs price</option>
          <option value="needs">Needs review</option>
        </select>
      </div>
      <div class="table-wrap">
        <table class="calls-table">
          <thead>
            <tr>
              <th>
                <div class="th-stack">
                  <label for="tickerFilter">Ticker</label>
                  <input id="tickerFilter" placeholder="Search">
                </div>
              </th>
              <th>
                <div class="th-stack">
                  <label for="sectorFilter">Sector</label>
                  <select id="sectorFilter"><option value="all">All sectors</option></select>
                </div>
              </th>
              <th>
                <div class="th-stack">
                  <label for="firstFilter">First Captured</label>
                  <select id="firstFilter">
                    <option value="all">All dates</option>
                    <option value="sort:first">Oldest first</option>
                    <option value="sort:recent_first">Newest first</option>
                    <option value="filter:first_30d">Last 30d</option>
                    <option value="filter:first_90d">Last 90d</option>
                    <option value="filter:first_1y">Last year</option>
                  </select>
                </div>
              </th>
              <th>
                <div class="th-stack">
                  <label for="priceFilter">First Price</label>
                  <select id="priceFilter">
                    <option value="all">All prices</option>
                    <option value="filter:priced">Has price</option>
                    <option value="filter:missing_price">Missing</option>
                    <option value="filter:stale_price">Needs rebuild</option>
                    <option value="sort:price_high">High to low</option>
                    <option value="sort:price_low">Low to high</option>
                  </select>
                </div>
              </th>
              <th>
                <div class="th-stack">
                  <label for="currentFilter">Current</label>
                  <select id="currentFilter">
                    <option value="all">All current</option>
                    <option value="filter:has_current">Has current</option>
                    <option value="filter:missing_current">Missing</option>
                    <option value="sort:current_high">High to low</option>
                    <option value="sort:current_low">Low to high</option>
                  </select>
                </div>
              </th>
              <th>
                <div class="th-stack">
                  <label for="gainFilter">% Gain</label>
                  <select id="gainFilter">
                    <option value="sort:best">Highest gain</option>
                    <option value="sort:worst">Worst loss</option>
                    <option value="filter:gainers">Gainers only</option>
                    <option value="filter:losers">Losers only</option>
                    <option value="filter:no_return">No return</option>
                  </select>
                </div>
              </th>
              <th>
                <div class="th-stack">
                  <label for="mentionFilter">Mentions</label>
                  <select id="mentionFilter">
                    <option value="all">All mentions</option>
                    <option value="sort:mentions">Most mentions</option>
                    <option value="sort:mentions_low">Fewest mentions</option>
                    <option value="filter:mentions_5">5+</option>
                    <option value="filter:mentions_25">25+</option>
                    <option value="filter:mentions_100">100+</option>
                  </select>
                </div>
              </th>
              <th>
                <div class="th-stack">
                  <label for="thesisFilter">Thesis</label>
                  <select id="thesisFilter">
                    <option value="all">All theses</option>
                    <option value="filter:thesis_fresh">Fresh</option>
                    <option value="filter:thesis_stale">Stale</option>
                    <option value="filter:thesis_missing">Missing</option>
                  </select>
                </div>
              </th>
            </tr>
          </thead>
          <tbody id="callsBody"></tbody>
        </table>
      </div>
    </section>

    <section class="panel feed" id="rightPanel">
      <div class="detail-empty" id="emptyDetail">
        <div class="glyph">$</div>
        <h3>Select a call to view its thesis</h3>
        <p>The table shows one row per selected user and ticker: first mention price, current price, return, sector, and thesis freshness.</p>
      </div>
    </section>
  </main>

  <script>
    const state = {
      users: [],
      serviceStatus: [],
      reviewQueue: [],
      candidatesByAsset: {},
      assets: [],
      summary: {},
      selectedUserId: "",
      selectedAssetId: "",
      activeReviewId: "",
      sideTab: "assets",
      assetStatus: "all",
      assetSort: "best",
      assetQuery: "",
      sectorFilter: "all",
      firstDateFilter: "all",
      priceFilter: "all",
      currentFilter: "all",
      gainFilter: "all",
      mentionFilter: "all",
      thesisFilter: "all",
      detailTab: "thesis"
    };

    /* ---------- Helpers ---------- */
    async function fetchJson(url, options = {}) {
      const r = await fetch(url, options);
      if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
      return r.json();
    }
    async function postJson(url, body) {
      return fetchJson(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    }
    function escapeHtml(value) {
      return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
    }
    function fmtDate(value) {
      if (!value) return "";
      const d = new Date(value);
      if (Number.isNaN(d.getTime())) return value;
      return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(d);
    }
    function fmtRelative(value) {
      if (!value) return "";
      const d = new Date(value);
      if (Number.isNaN(d.getTime())) return value;
      const sec = (Date.now() - d.getTime()) / 1000;
      if (sec < 60) return `${Math.round(sec)}s ago`;
      if (sec < 3600) return `${Math.round(sec / 60)}m ago`;
      if (sec < 86400) return `${Math.round(sec / 3600)}h ago`;
      return `${Math.round(sec / 86400)}d ago`;
    }
    function fmtMoney(value) {
      const n = finiteNumber(value);
      if (n === null) return "";
      return new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: n < 10 ? 4 : 2 }).format(n);
    }
    function fmtReturn(value) {
      const n = finiteNumber(value);
      if (n === null) return "";
      const pct = n * 100;
      const sign = pct > 0 ? "+" : "";
      return `${sign}${pct.toFixed(2)}%`;
    }
    function fmtConfidence(value) {
      const n = Number(value);
      if (!Number.isFinite(n)) return "";
      return `${Math.round(n * 100)}%`;
    }
    function fmtCompact(value) {
      const n = Number(value);
      if (!Number.isFinite(n)) return "0";
      return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(n);
    }
    function badgeClass(value) {
      const c = String(value || "unresolved").toLowerCase();
      return ["resolved", "ambiguous", "unresolved", "error"].includes(c) ? c : "";
    }
    function returnSign(v) {
      const n = finiteNumber(v);
      if (n === null) return "flat";
      if (n > 0.0005) return "pos";
      if (n < -0.0005) return "neg";
      return "flat";
    }
    function dataQuality(asset) {
      const pieces = [];
      if (Number(asset.reference_is_stale) === 1) pieces.push("reference needs rebuild");
      if (asset.reference_source) pieces.push(asset.reference_source);
      if (asset.reference_precision) pieces.push(asset.reference_precision);
      if (asset.current_price_source) pieces.push(`now ${asset.current_price_source}`);
      return pieces.join(" · ");
    }
    function initials(handle) {
      if (!handle) return "?";
      return handle.replace(/[^a-zA-Z0-9]/g, "").slice(0, 2).toUpperCase() || "?";
    }
    function stanceClass(stance) {
      const s = String(stance || "").toLowerCase();
      if (s.includes("bull")) return "bullish";
      if (s.includes("bear")) return "bearish";
      if (s.includes("neutral") || s.includes("mixed") || s.includes("watch")) return "neutral";
      return "";
    }
    function sectorFor(asset) {
      if (asset.sector) return asset.sector;
      if (asset.industry) return asset.industry;
      const type = String(asset.asset_type || "").toLowerCase();
      if (type === "crypto") return "Crypto";
      if (type === "otc") return "OTC";
      if (type === "global_equity") return "International Equity";
      if (type === "us_stock") return "US Equity";
      return "—";
    }

    function finiteNumber(value) {
      if (value === null || value === undefined || value === "") return null;
      const n = Number(value);
      return Number.isFinite(n) ? n : null;
    }
    function callTimestamp(call, key) {
      const d = new Date(call[key] || "");
      return Number.isNaN(d.getTime()) ? null : d.getTime();
    }
    function filterByAge(call, key, days) {
      const ts = callTimestamp(call, key);
      if (ts === null) return false;
      return ts >= Date.now() - days * 86400000;
    }

    /* ---------- Calls table ---------- */
    function applyCallFilters(calls) {
      let list = calls.slice();
      const q = state.assetQuery.trim().toLowerCase();
      if (q) {
        list = list.filter(call =>
          (call.symbol || "").toLowerCase().includes(q) ||
          (call.instrument_name || "").toLowerCase().includes(q) ||
          (call.sector || "").toLowerCase().includes(q) ||
          (call.industry || "").toLowerCase().includes(q)
        );
      }
      if (state.sectorFilter !== "all") {
        list = list.filter(call => sectorFor(call) === state.sectorFilter);
      }
      if (state.assetStatus === "priced") {
        list = list.filter(call => Number.isFinite(Number(call.reference_price)) && Number.isFinite(Number(call.current_price)));
      } else if (state.assetStatus === "unpriced") {
        list = list.filter(call => !Number.isFinite(Number(call.reference_price)) || !Number.isFinite(Number(call.current_price)));
      } else if (state.assetStatus === "needs") {
        list = list.filter(call => String(call.resolution_status || "").toLowerCase() !== "resolved");
      }
      if (state.firstDateFilter === "first_30d") list = list.filter(call => filterByAge(call, "first_mentioned_at", 30));
      if (state.firstDateFilter === "first_90d") list = list.filter(call => filterByAge(call, "first_mentioned_at", 90));
      if (state.firstDateFilter === "first_1y") list = list.filter(call => filterByAge(call, "first_mentioned_at", 365));

      if (state.priceFilter === "priced") {
        list = list.filter(call => Number(call.reference_is_stale) !== 1 && finiteNumber(call.reference_price) !== null);
      } else if (state.priceFilter === "missing_price") {
        list = list.filter(call => Number(call.reference_is_stale) !== 1 && finiteNumber(call.reference_price) === null);
      } else if (state.priceFilter === "stale_price") {
        list = list.filter(call => Number(call.reference_is_stale) === 1);
      }

      if (state.currentFilter === "has_current") {
        list = list.filter(call => finiteNumber(call.current_price) !== null);
      } else if (state.currentFilter === "missing_current") {
        list = list.filter(call => finiteNumber(call.current_price) === null);
      }

      if (state.gainFilter === "gainers") {
        list = list.filter(call => (finiteNumber(call.return_since_reference) ?? -Infinity) > 0);
      } else if (state.gainFilter === "losers") {
        list = list.filter(call => (finiteNumber(call.return_since_reference) ?? Infinity) < 0);
      } else if (state.gainFilter === "no_return") {
        list = list.filter(call => finiteNumber(call.return_since_reference) === null);
      }

      if (state.mentionFilter === "mentions_5") list = list.filter(call => (call.mention_count || 0) >= 5);
      if (state.mentionFilter === "mentions_25") list = list.filter(call => (call.mention_count || 0) >= 25);
      if (state.mentionFilter === "mentions_100") list = list.filter(call => (call.mention_count || 0) >= 100);

      if (state.thesisFilter !== "all") {
        list = list.filter(call => {
          const freshness = thesisFreshness(call);
          if (state.thesisFilter === "thesis_fresh") return freshness.cls === "fresh";
          if (state.thesisFilter === "thesis_stale") return freshness.cls === "stale";
          if (state.thesisFilter === "thesis_missing") return !call.thesis_last_updated;
          return true;
        });
      }

      const finiteReturn = call => finiteNumber(call.return_since_reference);
      const byNumberDesc = key => (a, b) => (finiteNumber(b[key]) ?? -Infinity) - (finiteNumber(a[key]) ?? -Infinity);
      const byNumberAsc = key => (a, b) => (finiteNumber(a[key]) ?? Infinity) - (finiteNumber(b[key]) ?? Infinity);
      const byReturnDesc = (a, b) => (finiteReturn(b) ?? -999) - (finiteReturn(a) ?? -999);
      const byReturnAsc = (a, b) => (finiteReturn(a) ?? 999) - (finiteReturn(b) ?? 999);
      const comparators = {
        best: byReturnDesc,
        worst: byReturnAsc,
        mentions: (a, b) => (b.mention_count || 0) - (a.mention_count || 0),
        mentions_low: (a, b) => (a.mention_count || 0) - (b.mention_count || 0),
        recent: (a, b) => String(b.last_mentioned_at || "").localeCompare(String(a.last_mentioned_at || "")),
        recent_first: (a, b) => String(b.first_mentioned_at || "").localeCompare(String(a.first_mentioned_at || "")),
        first: (a, b) => String(a.first_mentioned_at || "").localeCompare(String(b.first_mentioned_at || "")),
        price_high: byNumberDesc("reference_price"),
        price_low: byNumberAsc("reference_price"),
        current_high: byNumberDesc("current_price"),
        current_low: byNumberAsc("current_price"),
        symbol: (a, b) => String(a.symbol || "").localeCompare(String(b.symbol || ""))
      };
      list.sort(comparators[state.assetSort] || byReturnDesc);
      return list;
    }

    function thesisFreshness(call) {
      if (!call.thesis_last_updated) return { cls: "", label: "Missing" };
      const updated = new Date(call.thesis_last_updated);
      const latest = new Date(call.last_mentioned_at || "");
      if (!Number.isNaN(updated.getTime()) && !Number.isNaN(latest.getTime()) && updated < latest) {
        return { cls: "stale", label: `Stale ${fmtRelative(call.thesis_last_updated)}` };
      }
      return { cls: "fresh", label: fmtRelative(call.thesis_last_updated) || "Ready" };
    }

    function renderColumnFilters() {
      const sectorSelect = document.getElementById("sectorFilter");
      if (sectorSelect) {
        const sectors = [...new Set((state.assets || []).map(sectorFor).filter(v => v && v !== "â€”"))].sort();
        const current = state.sectorFilter;
        sectorSelect.innerHTML = `<option value="all">All sectors</option>` + sectors.map(sector =>
          `<option value="${escapeHtml(sector)}">${escapeHtml(sector)}</option>`
        ).join("");
        sectorSelect.value = sectors.includes(current) ? current : "all";
        state.sectorFilter = sectorSelect.value;
      }
      const tickerFilter = document.getElementById("tickerFilter");
      if (tickerFilter && tickerFilter.value !== state.assetQuery) tickerFilter.value = state.assetQuery;
      const controls = {
        firstFilter: state.firstDateFilter === "all" && ["first", "recent_first"].includes(state.assetSort) ? `sort:${state.assetSort}` : (state.firstDateFilter === "all" ? "all" : `filter:${state.firstDateFilter}`),
        priceFilter: state.priceFilter === "all" && ["price_high", "price_low"].includes(state.assetSort) ? `sort:${state.assetSort}` : (state.priceFilter === "all" ? "all" : `filter:${state.priceFilter}`),
        currentFilter: state.currentFilter === "all" && ["current_high", "current_low"].includes(state.assetSort) ? `sort:${state.assetSort}` : (state.currentFilter === "all" ? "all" : `filter:${state.currentFilter}`),
        gainFilter: state.gainFilter === "all" && ["best", "worst"].includes(state.assetSort) ? `sort:${state.assetSort}` : (state.gainFilter === "all" ? "sort:best" : `filter:${state.gainFilter}`),
        mentionFilter: state.mentionFilter === "all" && ["mentions", "mentions_low"].includes(state.assetSort) ? `sort:${state.assetSort}` : (state.mentionFilter === "all" ? "all" : `filter:${state.mentionFilter}`),
        thesisFilter: state.thesisFilter === "all" ? "all" : `filter:${state.thesisFilter}`,
      };
      for (const [id, value] of Object.entries(controls)) {
        const el = document.getElementById(id);
        if (el && [...el.options].some(option => option.value === value)) el.value = value;
      }
    }

    function renderCallsTable() {
      const calls = applyCallFilters(state.assets);
      const body = document.getElementById("callsBody");
      const scope = document.getElementById("callsScope");
      if (scope) {
        const user = state.users.find(u => String(u.id) === state.selectedUserId);
        scope.textContent = user ? `${calls.length} calls by @${user.handle}` : "Select a tracked user";
      }
      if (!body) return;
      if (!state.selectedUserId) {
        body.innerHTML = `<tr><td colspan="8"><div class="empty">Select a tracked user to view their calls ledger.</div></td></tr>`;
        return;
      }
      if (!calls.length) {
        body.innerHTML = `<tr><td colspan="8"><div class="empty">No calls match your filters.</div></td></tr>`;
        return;
      }
      body.innerHTML = calls.map(call => {
        const ret = finiteNumber(call.return_since_reference);
        const hasReturn = ret !== null;
        const sign = returnSign(call.return_since_reference);
        const thesis = thesisFreshness(call);
        const stale = Number(call.reference_is_stale) === 1;
        const refDisplay = stale ? "rebuild" : null;
        const ref = finiteNumber(call.reference_price) !== null ? `${fmtMoney(call.reference_price)} ${escapeHtml(call.reference_currency || call.currency || "")}` : "—";
        const current = finiteNumber(call.current_price) !== null ? fmtMoney(call.current_price) : "—";
        return `
          <tr class="${String(call.id) === state.selectedAssetId ? "active" : ""}" data-asset-id="${call.id}">
            <td>
              <div class="ticker-cell">
                <span class="ticker-mark">${escapeHtml(String(call.symbol || "?").slice(0, 3))}</span>
                <span class="ticker-main">
                  <b>$${escapeHtml(call.symbol)}</b>
                  <span>${escapeHtml(call.instrument_name || call.provider_symbol || call.resolution_status || "")}</span>
                </span>
              </div>
            </td>
            <td><span class="sector-pill">${escapeHtml(sectorFor(call))}</span></td>
            <td class="num">${escapeHtml(fmtDate(call.first_mentioned_at) || "—")}</td>
            <td class="num">${refDisplay || ref}</td>
            <td class="num">${current}</td>
            <td><span class="ret-pill ${sign} num">${hasReturn ? fmtReturn(ret) : "—"}</span></td>
            <td class="num">${call.mention_count || 0}</td>
            <td><span class="thesis-dot ${thesis.cls}">${escapeHtml(thesis.label)}</span></td>
          </tr>
        `;
      }).join("");
      body.querySelectorAll("tr[data-asset-id]").forEach(row => {
        row.addEventListener("click", () => {
          state.selectedAssetId = row.dataset.assetId || "";
          state.detailTab = "thesis";
          renderCallsTable();
          renderRightPanel();
        });
      });
    }

    /* ---------- KPI strip ---------- */
    function renderKpis() {
      const s = state.summary || {};
      const assets = state.assets || [];
      const returns = assets.map(a => finiteNumber(a.return_since_reference)).filter(v => v !== null);
      const positives = returns.filter(v => v > 0).length;
      const sortedReturns = returns.slice().sort((a, b) => a - b);
      const mid = Math.floor(sortedReturns.length / 2);
      const median = sortedReturns.length
        ? (sortedReturns.length % 2 ? sortedReturns[mid] : (sortedReturns[mid - 1] + sortedReturns[mid]) / 2)
        : null;
      const resolved = assets.filter(a => String(a.resolution_status).toLowerCase() === "resolved").length;
      const resolvePct = assets.length ? Math.round((resolved / assets.length) * 100) : 0;

      const tiles = [
        { label: "Posts captured", value: fmtCompact(s.x_posts ?? 0), sub: `${fmtCompact(s.x_post_context ?? 0)} parent contexts`, color: "var(--accent)" },
        { label: "Asset mentions", value: fmtCompact(s.asset_mentions ?? 0), sub: `${fmtCompact(s.assets ?? 0)} unique symbols`, color: "var(--accent-2)" },
        { label: "Resolved", value: `${resolvePct}%`, sub: `${resolved} of ${assets.length} in view`, color: resolvePct >= 70 ? "var(--pos)" : "var(--warn)" },
        {
          label: "Median return",
          value: median === null ? "—" : fmtReturn(median),
          sub: returns.length ? `${positives} of ${returns.length} positive` : "Pick a user to compute",
          color: median === null ? "var(--muted)" : (median >= 0 ? "var(--pos)" : "var(--neg)"),
          subClass: median === null ? "" : (median >= 0 ? "pos" : "neg")
        },
        { label: "Theses", value: fmtCompact(s.user_asset_theses ?? 0), sub: `${fmtCompact(s.user_asset_thesis_versions ?? 0)} versions`, color: "var(--info)" }
      ];

      document.getElementById("kpis").innerHTML = tiles.map(t => `
        <div class="kpi" style="--kpi-color:${t.color}; --kpi-glow:${t.color === "var(--accent)" ? "rgba(102,145,255,0.16)" : t.color === "var(--accent-2)" ? "rgba(139,107,255,0.16)" : t.color === "var(--pos)" ? "rgba(41,211,145,0.16)" : t.color === "var(--neg)" ? "rgba(255,92,122,0.16)" : t.color === "var(--warn)" ? "rgba(245,181,74,0.16)" : "rgba(102,145,255,0.10)"};">
          <label><span class="swatch"></span>${escapeHtml(t.label)}</label>
          <div class="value num">${t.value}</div>
          <div class="sub ${t.subClass || ""}">${escapeHtml(t.sub)}</div>
        </div>
      `).join("");
    }

    /* ---------- Service status pills ---------- */
    function renderServiceStatus() {
      const map = {
        x_poll_loop: "X poller",
        market_price_loop: "Prices",
        asset_resolution_loop: "Resolver",
        thesis_update_loop: "Thesis",
        dashboard_server: "Dashboard"
      };
      const pieces = [];
      ["x_poll_loop", "market_price_loop", "asset_resolution_loop", "thesis_update_loop"].forEach(name => {
        const svc = state.serviceStatus.find(s => s.name === name);
        if (!svc) return;
        const cls = svc.status === "running" ? "running" : svc.status === "error" ? "error" : "";
        const last = svc.last_heartbeat_at ? fmtRelative(svc.last_heartbeat_at) : "no heartbeat";
        pieces.push(`<span class="svc-pill ${cls}" title="${escapeHtml(svc.last_error || svc.metadata_json || "")}">
          <span class="dot"></span><b>${escapeHtml(map[name] || name)}</b>
          <span style="color: var(--muted-2);">·</span>
          <span>${escapeHtml(svc.status)}</span>
          <span style="color: var(--muted-2);">·</span>
          <span>${escapeHtml(last)}</span>
        </span>`);
      });
      document.getElementById("serviceRow").innerHTML = pieces.join("");
    }

    /* ---------- User select ---------- */
    function renderUsers() {
      const select = document.getElementById("userSelect");
      select.innerHTML = [
        `<option value="">All tracked users</option>`,
        ...state.users.map(u => `<option value="${u.id}">@${escapeHtml(u.handle)} · ${u.post_count || 0} posts</option>`)
      ].join("");
      select.value = state.selectedUserId;
    }

    /* ---------- Sidebar (assets / review) ---------- */
    function applyAssetFilters(assets) {
      let list = assets.slice();
      const q = state.assetQuery.trim().toLowerCase();
      if (q) {
        list = list.filter(a =>
          (a.symbol || "").toLowerCase().includes(q) ||
          (a.instrument_name || "").toLowerCase().includes(q)
        );
      }
      if (state.assetStatus === "resolved") {
        list = list.filter(a => String(a.resolution_status).toLowerCase() === "resolved");
      } else if (state.assetStatus === "needs") {
        list = list.filter(a => {
          const s = String(a.resolution_status || "unresolved").toLowerCase();
          return s !== "resolved" || (a.asset_type === "unknown") || ((a.symbol || "").length > 5);
        });
      }
      const cmp = {
        mentions: (a, b) => (b.mention_count || 0) - (a.mention_count || 0),
        recent: (a, b) => String(b.last_mentioned_at || "").localeCompare(String(a.last_mentioned_at || "")),
        best: (a, b) => (finiteNumber(b.return_since_reference) ?? -Infinity) - (finiteNumber(a.return_since_reference) ?? -Infinity),
        worst: (a, b) => (finiteNumber(a.return_since_reference) ?? Infinity) - (finiteNumber(b.return_since_reference) ?? Infinity),
        symbol: (a, b) => String(a.symbol).localeCompare(String(b.symbol))
      }[state.assetSort] || ((a, b) => 0);
      list.sort(cmp);
      return list;
    }

    function renderAssetsList() {
      const list = applyAssetFilters(state.assets);
      const el = document.getElementById("sideList");
      document.getElementById("sideScope").textContent =
        state.selectedUserId ? `${list.length} for selected user` : `${list.length} across all users`;
      if (!list.length) {
        el.innerHTML = `<div class="empty">No assets match your filters.</div>`;
        return;
      }
      el.innerHTML = list.map(asset => {
        const sign = returnSign(asset.return_since_reference);
        const ret = (asset.return_since_reference !== null && asset.return_since_reference !== undefined) ? fmtReturn(asset.return_since_reference) : null;
        return `
        <button class="asset-row ${String(asset.id) === state.selectedAssetId ? "active" : ""}" data-asset-id="${asset.id}">
          <span>
            <span class="asset-symbol-row">
              <span class="asset-symbol">$${escapeHtml(asset.symbol)}</span>
              ${asset.asset_type && asset.asset_type !== "unknown" ? `<span class="badge dim">${escapeHtml(asset.asset_type)}</span>` : ""}
            </span>
            ${asset.instrument_name ? `<div class="asset-name">${escapeHtml(asset.instrument_name)}</div>` : ""}
            <div class="asset-meta num">${fmtRelative(asset.last_mentioned_at) || "no recent mention"}${asset.reference_price ? ` · ref ${fmtMoney(asset.reference_price)}` : ""}</div>
            <div class="badges">
              <span class="badge ${badgeClass(asset.resolution_status)}">${escapeHtml(asset.resolution_status || "unresolved")}</span>
              ${asset.exchange ? `<span class="badge dim">${escapeHtml(asset.exchange)}</span>` : ""}
              ${asset.resolution_confidence ? `<span class="badge dim">conf ${fmtConfidence(asset.resolution_confidence)}</span>` : ""}
            </div>
          </span>
          <span class="asset-right">
            ${ret !== null ? `<span class="ret-pill ${sign} num">${ret}</span>` : `<span class="ret-pill flat">—</span>`}
            <span class="count-pill num">${asset.mention_count || 0}×</span>
          </span>
        </button>
      `;
      }).join("");
      el.querySelectorAll(".asset-row").forEach(btn => {
        btn.addEventListener("click", () => {
          const next = btn.dataset.assetId || "";
          state.selectedAssetId = state.selectedAssetId === next ? "" : next;
          renderAssetsList();
          renderRightPanel();
        });
      });
    }

    function renderReviewList() {
      const el = document.getElementById("sideList");
      const list = state.reviewQueue;
      document.getElementById("sideScope").textContent = `${list.length} item${list.length === 1 ? "" : "s"}`;
      if (!list.length) {
        el.innerHTML = `<div class="empty">No review items — your resolver is on top of it.</div>`;
        return;
      }
      el.innerHTML = list.map(asset => `
        <div class="review-row" data-review-asset-id="${asset.id}">
          <div class="review-top">
            <div style="min-width: 0;">
              <div class="asset-symbol-row">
                <span class="asset-symbol">$${escapeHtml(asset.symbol)}</span>
                <span class="badge ${badgeClass(asset.resolution_status)}">${escapeHtml(asset.resolution_status || "unresolved")}</span>
              </div>
              <div class="asset-meta">${escapeHtml(asset.review_reason)} · ${asset.mention_count || 0} mentions${asset.candidate_count ? ` · ${asset.candidate_count} candidates` : ""}</div>
              ${asset.top_provider_symbol ? `<div class="asset-name">Suggested: <strong>${escapeHtml(asset.top_provider_symbol)}</strong>${asset.top_instrument_name ? ` — ${escapeHtml(asset.top_instrument_name)}` : ""}</div>` : ""}
            </div>
          </div>
          <div class="review-actions" style="margin-top: 8px;">
            <button class="mini-btn review-view" data-asset-id="${asset.id}">View</button>
            ${asset.top_provider_symbol ? `<button class="mini-btn go review-accept" data-asset-id="${asset.id}">Accept top</button>` : ""}
            <button class="mini-btn review-bind" data-asset-id="${asset.id}">Bind</button>
            <button class="mini-btn danger review-hide" data-asset-id="${asset.id}">Hide</button>
          </div>
          ${String(asset.id) === state.activeReviewId ? renderReviewEditor(asset) : ""}
        </div>
      `).join("");
      bindReviewActions(el);
    }

    function editorValue(asset, field, fallback = "") {
      const direct = asset[field];
      if (direct !== null && direct !== undefined && direct !== "") return direct;
      const top = asset[`top_${field}`];
      if (top !== null && top !== undefined && top !== "") return top;
      return fallback;
    }

    function renderReviewEditor(asset) {
      const assetId = String(asset.id);
      const candidates = state.candidatesByAsset[assetId] || [];
      const providerSymbol = editorValue(asset, "provider_symbol", asset.symbol);
      const assetType = editorValue(asset, "asset_type", "us_stock");
      const exchange = editorValue(asset, "exchange", "US");
      const currency = editorValue(asset, "currency", "USD");
      const instrumentName = editorValue(asset, "instrument_name", "");
      const candidateHtml = candidates.length ? `
        <div class="candidate-list">
          ${candidates.slice(0, 4).map(c => `
            <div class="candidate">
              <strong>${escapeHtml(c.provider_symbol)}</strong>
              ${c.instrument_name ? ` — ${escapeHtml(c.instrument_name)}` : ""}
              <br>${escapeHtml(c.asset_type || "unknown")} · ${escapeHtml(c.exchange || "")}
              ${c.currency ? ` · ${escapeHtml(c.currency)}` : ""}
              ${c.confidence ? ` · ${fmtConfidence(c.confidence)} confidence` : ""}
            </div>
          `).join("")}
        </div>` : "";
      return `
        <div class="review-editor" data-editor-asset-id="${assetId}">
          <div class="field-grid">
            <input data-field="provider_symbol" value="${escapeHtml(providerSymbol)}" placeholder="Provider symbol">
            <select data-field="asset_type">
              ${["us_stock", "otc", "global_equity", "crypto", "unknown"].map(v => `
                <option value="${v}" ${String(assetType) === v ? "selected" : ""}>${v}</option>
              `).join("")}
            </select>
            <input data-field="exchange" value="${escapeHtml(exchange)}" placeholder="Exchange">
            <input data-field="currency" value="${escapeHtml(currency)}" placeholder="Currency">
            <input class="field-wide" data-field="instrument_name" value="${escapeHtml(instrumentName)}" placeholder="Name">
          </div>
          ${candidateHtml}
          <div class="review-actions" style="margin-top: 8px;">
            <button class="mini-btn go bind-save" data-asset-id="${assetId}">Save bind</button>
            <button class="mini-btn bind-cancel" data-asset-id="${assetId}">Cancel</button>
          </div>
        </div>
      `;
    }

    function bindReviewActions(el) {
      el.querySelectorAll(".review-view").forEach(b => b.addEventListener("click", () => {
        state.selectedAssetId = String(b.dataset.assetId || "");
        state.sideTab = "assets";
        document.querySelectorAll("#sideTabs button").forEach(x => x.classList.toggle("active", x.dataset.side === "assets"));
        document.getElementById("assetFilters").style.display = "";
        document.getElementById("assetChips").style.display = "";
        renderAssetsList();
        renderRightPanel();
      }));
      el.querySelectorAll(".review-bind").forEach(b => b.addEventListener("click", async () => {
        const assetId = String(b.dataset.assetId || "");
        state.activeReviewId = state.activeReviewId === assetId ? "" : assetId;
        if (state.activeReviewId && !state.candidatesByAsset[assetId]) {
          state.candidatesByAsset[assetId] = await fetchJson(`/api/asset-candidates?asset_id=${encodeURIComponent(assetId)}`);
        }
        renderReviewList();
      }));
      el.querySelectorAll(".review-accept").forEach(b => b.addEventListener("click", async () => {
        const assetId = Number(b.dataset.assetId || 0);
        if (!assetId) return;
        await postJson("/api/assets/accept-top-candidate", { asset_id: assetId });
        await refreshData();
      }));
      el.querySelectorAll(".review-hide").forEach(b => b.addEventListener("click", async () => {
        const assetId = Number(b.dataset.assetId || 0);
        if (!assetId) return;
        if (!confirm("Hide this asset from pricing, thesis, and dashboard views?")) return;
        await postJson("/api/assets/suppress", { asset_id: assetId });
        if (state.selectedAssetId === String(assetId)) state.selectedAssetId = "";
        await refreshData();
      }));
      el.querySelectorAll(".bind-cancel").forEach(b => b.addEventListener("click", () => {
        state.activeReviewId = "";
        renderReviewList();
      }));
      el.querySelectorAll(".bind-save").forEach(b => b.addEventListener("click", async () => {
        const assetId = Number(b.dataset.assetId || 0);
        const editor = b.closest(".review-editor");
        if (!assetId || !editor) return;
        const valueFor = f => editor.querySelector(`[data-field="${f}"]`)?.value?.trim() || "";
        const payload = {
          asset_id: assetId,
          provider_symbol: valueFor("provider_symbol"),
          asset_type: valueFor("asset_type"),
          exchange: valueFor("exchange"),
          currency: valueFor("currency"),
          instrument_name: valueFor("instrument_name")
        };
        if (!payload.provider_symbol) return;
        await postJson("/api/assets/manual-bind", payload);
        state.activeReviewId = "";
        await refreshData();
      }));
    }

    function renderSidebar() {
      document.getElementById("reviewBadge").textContent = state.reviewQueue.length;
      const showAssetFilters = state.sideTab === "assets";
      document.getElementById("assetFilters").style.display = showAssetFilters ? "" : "none";
      document.getElementById("assetChips").style.display = showAssetFilters ? "" : "none";
      if (state.sideTab === "assets") renderAssetsList();
      else renderReviewList();
    }

    /* ---------- Right pane ---------- */
    function renderRightPanel() {
      const el = document.getElementById("rightPanel");
      if (!state.selectedAssetId) {
        el.innerHTML = `
          <div class="detail-empty">
            <div class="glyph">$</div>
            <h3>Select an asset to view its thesis and posts</h3>
            <p>Pick a tracked user from the top right, then choose any asset on the left. Theses are versioned per user/asset pair, and the feed will surface every post that mentioned the symbol.</p>
          </div>`;
        return;
      }
      const asset = state.assets.find(a => String(a.id) === state.selectedAssetId);
      if (!asset) {
        el.innerHTML = `<div class="empty">Asset not in current view. Switch user or filter.</div>`;
        return;
      }
      const sign = returnSign(asset.return_since_reference);
      const refPrice = asset.reference_price !== null && asset.reference_price !== undefined ? fmtMoney(asset.reference_price) : null;
      const nowPrice = asset.current_price !== null && asset.current_price !== undefined ? fmtMoney(asset.current_price) : null;
      const ret = asset.return_since_reference !== null && asset.return_since_reference !== undefined ? fmtReturn(asset.return_since_reference) : null;

      el.innerHTML = `
        <div class="detail-head">
          <div class="detail-title">
            <div class="detail-symbol-row">
              <span class="detail-symbol">$${escapeHtml(asset.symbol)}</span>
              <span class="badge ${badgeClass(asset.resolution_status)}">${escapeHtml(asset.resolution_status || "unresolved")}</span>
              ${sectorFor(asset) !== "—" ? `<span class="badge dim">${escapeHtml(sectorFor(asset))}</span>` : ""}
              ${asset.asset_type && asset.asset_type !== "unknown" ? `<span class="badge dim">${escapeHtml(asset.asset_type)}</span>` : ""}
              ${asset.exchange ? `<span class="badge dim">${escapeHtml(asset.exchange)}</span>` : ""}
              ${asset.currency ? `<span class="badge dim">${escapeHtml(asset.currency)}</span>` : ""}
              ${asset.provider_symbol ? `<span class="badge dim">${escapeHtml(asset.provider_symbol)}</span>` : ""}
            </div>
            ${asset.instrument_name ? `<div class="detail-name">${escapeHtml(asset.instrument_name)}</div>` : ""}
            <div class="detail-name num">${asset.mention_count || 0} mentions · ${asset.author_mentions || 0} authored · ${asset.context_mentions || 0} contextual · first ${fmtDate(asset.first_mentioned_at)}</div>
          </div>
          <div class="detail-actions">
            <button class="mini-btn" id="detailHide">Hide asset</button>
          </div>
        </div>
        <div class="price-row">
          <div class="price-cell">
            <label>Reference price</label>
            <div class="v num">${refPrice ? `${refPrice} ${escapeHtml(asset.reference_currency || asset.currency || "")}` : "—"}</div>
            <div class="src">${escapeHtml(dataQuality(asset) || "no source")}</div>
          </div>
          <div class="price-cell">
            <label>Current price</label>
            <div class="v num">${nowPrice ? `${nowPrice}` : "—"}</div>
            <div class="src">${asset.current_price_updated_at ? `updated ${fmtRelative(asset.current_price_updated_at)}` : "no current quote"}</div>
          </div>
          <div class="price-cell">
            <label>Return since reference</label>
            <div class="v num ${sign === "pos" ? "pos" : sign === "neg" ? "neg" : ""}">${ret || "—"}</div>
            <div class="src">${asset.reference_observed_at ? `observed ${fmtDate(asset.reference_observed_at)}` : "select a tracked user to compute"}</div>
          </div>
        </div>
        <div class="tab-bar" id="detailTabs">
          <button data-tab="thesis" class="${state.detailTab === "thesis" ? "active" : ""}">Thesis</button>
          <button data-tab="posts" class="${state.detailTab === "posts" ? "active" : ""}">Posts <span style="color: var(--muted-2); margin-left: 4px;" id="postCountBadge"></span></button>
          <button data-tab="data" class="${state.detailTab === "data" ? "active" : ""}">Data quality</button>
        </div>
        <div class="tab-content list-scroll" id="detailContent" style="max-height: calc(100vh - 380px);"></div>
      `;
      document.getElementById("detailHide").addEventListener("click", async () => {
        if (!confirm("Hide this asset from pricing, thesis, and dashboard views?")) return;
        await postJson("/api/assets/suppress", { asset_id: Number(state.selectedAssetId) });
        state.selectedAssetId = "";
        await refreshData();
      });
      document.querySelectorAll("#detailTabs button").forEach(b => {
        b.addEventListener("click", () => {
          state.detailTab = b.dataset.tab;
          renderDetailTab(asset);
          document.querySelectorAll("#detailTabs button").forEach(x => x.classList.toggle("active", x.dataset.tab === state.detailTab));
        });
      });
      renderDetailTab(asset);
    }

    async function renderDetailTab(asset) {
      const el = document.getElementById("detailContent");
      if (!el) return;
      if (state.detailTab === "thesis") {
        await renderThesisInto(el, asset);
      } else if (state.detailTab === "posts") {
        await renderPostsInto(el, asset);
      } else {
        renderDataQualityInto(el, asset);
      }
    }

    async function renderThesisInto(el, asset) {
      if (!state.selectedUserId) {
        el.innerHTML = `<div class="empty">Select a tracked user above to view this asset's thesis.</div>`;
        return;
      }
      el.innerHTML = `<div class="empty">Loading thesis…</div>`;
      const params = new URLSearchParams({ user_id: state.selectedUserId, asset_id: state.selectedAssetId });
      const thesis = await fetchJson(`/api/thesis?${params.toString()}`);
      if (!thesis) {
        el.innerHTML = `<div class="empty">No thesis yet for this user/asset pair. The thesis worker will produce one once enough evidence is collected.</div>`;
        return;
      }
      const claims = Array.isArray(thesis.key_claims) ? thesis.key_claims : [];
      const catalysts = Array.isArray(thesis.catalysts) ? thesis.catalysts : [];
      const risks = Array.isArray(thesis.risks) ? thesis.risks : [];
      const questions = Array.isArray(thesis.open_questions) ? thesis.open_questions : [];
      const sectionList = (cls, title, values) => values.length ? `
        <div class="thesis-section ${cls}">
          <h3><span class="dot"></span>${escapeHtml(title)}</h3>
          <ul>${values.map(v => `<li>${escapeHtml(v)}</li>`).join("")}</ul>
        </div>` : "";
      el.innerHTML = `
        <div class="thesis-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
            <div>
              <div class="thesis-meta">v${escapeHtml(thesis.version_number)} · ${fmtDate(thesis.last_updated)} · ${escapeHtml(thesis.generated_by_model || "model")}</div>
            </div>
            <span class="thesis-stance ${stanceClass(thesis.stance)}">${escapeHtml(thesis.stance || "no stance")}</span>
          </div>
          <div class="thesis-summary">${escapeHtml(thesis.summary || "No summary recorded for this thesis version.")}</div>
          <div class="thesis-grid">
            ${sectionList("claims", "Claims", claims)}
            ${sectionList("catalysts", "Catalysts", catalysts)}
            ${sectionList("risks", "Risks", risks)}
            ${thesis.valuation_logic ? `
              <div class="thesis-section valuation">
                <h3><span class="dot"></span>Valuation logic</h3>
                <div class="text">${escapeHtml(thesis.valuation_logic)}</div>
              </div>` : ""}
            ${sectionList("questions", "Open questions", questions)}
          </div>
        </div>
      `;
    }

    async function renderPostsInto(el, asset) {
      el.innerHTML = `<div class="empty">Loading posts…</div>`;
      const params = new URLSearchParams({ limit: "80", asset_id: state.selectedAssetId });
      if (state.selectedUserId) params.set("user_id", state.selectedUserId);
      const posts = await fetchJson(`/api/posts?${params.toString()}`);
      const badge = document.getElementById("postCountBadge");
      if (badge) badge.textContent = posts.length ? `${posts.length}` : "";
      if (!posts.length) {
        el.innerHTML = `<div class="empty">No posts yet for this asset within the current scope.</div>`;
        return;
      }
      const contexts = await Promise.all(posts.map(p =>
        fetchJson(`/api/post-context?post_id=${encodeURIComponent(p.x_post_id)}`).catch(() => [])
      ));
      el.innerHTML = `<div class="feed-list">` + posts.map((post, i) => {
        const symbols = String(post.symbols || "").split(",").map(s => s.trim()).filter(Boolean);
        const ctx = contexts[i].map(c => `
          <div class="context">
            <strong>${escapeHtml(c.context_type)}</strong>
            ${c.parent_author_handle ? `<span style="color: var(--accent);">@${escapeHtml(c.parent_author_handle)}</span> ` : ""}
            ${escapeHtml(c.parent_text)}
          </div>`).join("");
        const typeCls = String(post.post_type || "").toLowerCase().includes("reply") ? "reply"
                      : String(post.post_type || "").toLowerCase().includes("quote") ? "quote" : "";
        return `
          <article class="post">
            <div class="post-top">
              <div class="post-author">
                <div class="avatar">${escapeHtml(initials(post.handle))}</div>
                <div>
                  <span class="handle">@${escapeHtml(post.handle)}</span>
                  <span class="post-time num">${fmtDate(post.created_at_x)}</span>
                </div>
              </div>
              <span class="type-pill ${typeCls}">${escapeHtml(post.post_type)}</span>
            </div>
            <div class="post-text">${escapeHtml(post.text)}</div>
            ${symbols.length ? `<div class="symbols">${symbols.map(s => `<span class="symbol-chip">$${escapeHtml(s)}</span>`).join("")}</div>` : ""}
            ${ctx}
          </article>
        `;
      }).join("") + `</div>`;
    }

    function renderDataQualityInto(el, asset) {
      const rows = [
        ["Resolution status", asset.resolution_status || "unresolved"],
        ["Resolution source", asset.resolution_source || "—"],
        ["Resolution confidence", asset.resolution_confidence ? fmtConfidence(asset.resolution_confidence) : "—"],
        ["Provider", asset.provider_primary || "—"],
        ["Provider symbol", asset.provider_symbol || "—"],
        ["Sector", asset.sector || "—"],
        ["Industry", asset.industry || "—"],
        ["Asset type", asset.asset_type || "unknown"],
        ["Exchange", asset.exchange || "—"],
        ["Currency", asset.currency || "—"],
        ["Reference source", asset.reference_source || "—"],
        ["Reference precision", asset.reference_precision || "—"],
        ["Reference observed", asset.reference_observed_at ? fmtDate(asset.reference_observed_at) : "—"],
        ["Current price source", asset.current_price_source || "—"],
        ["Current price updated", asset.current_price_updated_at ? fmtDate(asset.current_price_updated_at) : "—"],
        ["Mention count", asset.mention_count || 0],
        ["Authored mentions", asset.author_mentions || 0],
        ["Contextual mentions", asset.context_mentions || 0],
        ["First mentioned", fmtDate(asset.first_mentioned_at)],
        ["Last mentioned", fmtDate(asset.last_mentioned_at)]
      ];
      el.innerHTML = `
        <div style="padding: 18px 20px;">
          <div style="display:grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 10px;">
            ${rows.map(([k, v]) => `
              <div style="background: var(--bg-2); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px;">
                <div style="font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted);">${escapeHtml(k)}</div>
                <div class="num" style="margin-top: 4px; font-size: 13px; font-weight: 600; word-break: break-word;">${escapeHtml(String(v))}</div>
              </div>
            `).join("")}
          </div>
        </div>
      `;
    }

    /* ---------- Loaders ---------- */
    async function loadAssets() {
      const params = new URLSearchParams({ limit: "200" });
      if (state.selectedUserId) params.set("user_id", state.selectedUserId);
      state.assets = await fetchJson(`/api/calls?${params.toString()}`);
    }
    async function loadReviewQueue() {
      state.reviewQueue = await fetchJson("/api/assets-review?limit=80");
    }
    async function loadCore() {
      const [summary, users, serviceStatus] = await Promise.all([
        fetchJson("/api/summary"),
        fetchJson("/api/users"),
        fetchJson("/api/service-status")
      ]);
      state.summary = summary;
      state.users = users;
      state.serviceStatus = serviceStatus;
    }
    async function refreshData() {
      await Promise.all([loadCore(), loadReviewQueue(), loadAssets()]);
      renderKpis();
      renderServiceStatus();
      renderUsers();
      renderColumnFilters();
      renderCallsTable();
      renderRightPanel();
    }

    /* ---------- Wire up ---------- */
    function handleColumnSelect(select, stateKey) {
      const value = select.value;
      if (value === "all") {
        state[stateKey] = "all";
      } else if (value.startsWith("filter:")) {
        state[stateKey] = value.slice("filter:".length);
      } else if (value.startsWith("sort:")) {
        state[stateKey] = "all";
        state.assetSort = value.slice("sort:".length);
        const sortSelect = document.getElementById("assetSort");
        if (sortSelect && [...sortSelect.options].some(option => option.value === state.assetSort)) {
          sortSelect.value = state.assetSort;
        }
      }
      renderColumnFilters();
      renderCallsTable();
    }

    document.getElementById("userSelect").addEventListener("change", async e => {
      state.selectedUserId = e.target.value;
      state.selectedAssetId = "";
      await loadAssets();
      renderKpis();
      renderColumnFilters();
      renderCallsTable();
      renderRightPanel();
    });
    document.getElementById("refreshBtn").addEventListener("click", () => refreshData());
    document.getElementById("assetSearch").addEventListener("input", e => {
      state.assetQuery = e.target.value;
      const tickerFilter = document.getElementById("tickerFilter");
      if (tickerFilter) tickerFilter.value = state.assetQuery;
      renderCallsTable();
    });
    document.getElementById("assetSort").addEventListener("change", e => {
      state.assetSort = e.target.value;
      renderColumnFilters();
      renderCallsTable();
    });
    document.getElementById("assetStatus").addEventListener("change", e => {
      state.assetStatus = e.target.value;
      renderCallsTable();
    });
    document.getElementById("tickerFilter").addEventListener("input", e => {
      state.assetQuery = e.target.value;
      const assetSearch = document.getElementById("assetSearch");
      if (assetSearch) assetSearch.value = state.assetQuery;
      renderCallsTable();
    });
    document.getElementById("sectorFilter").addEventListener("change", e => {
      state.sectorFilter = e.target.value;
      renderCallsTable();
    });
    document.getElementById("firstFilter").addEventListener("change", e => handleColumnSelect(e.target, "firstDateFilter"));
    document.getElementById("priceFilter").addEventListener("change", e => handleColumnSelect(e.target, "priceFilter"));
    document.getElementById("currentFilter").addEventListener("change", e => handleColumnSelect(e.target, "currentFilter"));
    document.getElementById("gainFilter").addEventListener("change", e => handleColumnSelect(e.target, "gainFilter"));
    document.getElementById("mentionFilter").addEventListener("change", e => handleColumnSelect(e.target, "mentionFilter"));
    document.getElementById("thesisFilter").addEventListener("change", e => handleColumnSelect(e.target, "thesisFilter"));

    (async () => {
      try {
        await loadCore();
        if (!state.selectedUserId && state.users.length) state.selectedUserId = String(state.users[0].id);
        await Promise.all([loadAssets(), loadReviewQueue()]);
        renderKpis();
        renderServiceStatus();
        renderUsers();
        renderColumnFilters();
        renderCallsTable();
        renderRightPanel();
        // Auto refresh service status every 30s
        setInterval(async () => {
          try {
            state.serviceStatus = await fetchJson("/api/service-status");
            renderServiceStatus();
          } catch (e) { /* ignore */ }
        }, 30000);
      } catch (error) {
        document.getElementById("rightPanel").innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
      }
    })();
  </script>
</body>
</html>
"""


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "ResearchDashboard/0.1"
    security_config = DashboardSecurityConfig(
        auth_enabled=False,
        username="admin",
        password="",
        public_mode=False,
        allow_mutations=True,
    )

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; "
            "base-uri 'none'; "
            "frame-ancestors 'none'; "
            "form-action 'self'; "
            "img-src 'self' data:; "
            "font-src 'self' https://rsms.me; "
            "style-src 'self' 'unsafe-inline' https://rsms.me; "
            "script-src 'self' 'unsafe-inline'; "
            "connect-src 'self'",
        )
        super().end_headers()

    def _authorized(self) -> bool:
        config = self.security_config
        if not config.auth_enabled:
            return True

        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "basic" or not token:
            return False
        try:
            decoded = base64.b64decode(token, validate=True).decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            return False
        username, separator, password = decoded.partition(":")
        if not separator:
            return False
        return hmac.compare_digest(username, config.username) and hmac.compare_digest(password, config.password)

    def _require_authorized(self) -> bool:
        if self._authorized():
            return True
        payload = b"Authentication required."
        self.send_response(HTTPStatus.UNAUTHORIZED)
        self.send_header("WWW-Authenticate", 'Basic realm="Research Dashboard", charset="UTF-8"')
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        return False

    def _request_origin_allowed(self) -> bool:
        origin = self.headers.get("Origin") or self.headers.get("Referer")
        if not origin:
            return True
        parsed = urlparse(origin)
        origin_host = parsed.netloc.lower()
        request_host = self.headers.get("Host", "").lower()
        return bool(origin_host) and origin_host == request_host

    def do_GET(self) -> None:
        if not self._require_authorized():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_html(HTML)
            return
        if parsed.path.startswith("/api/"):
            self._handle_api(parsed.path, parse_qs(parsed.query))
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if not self._require_authorized():
            return
        if not self.security_config.allow_mutations:
            self._send_json(
                {"error": "Dashboard write actions are disabled in this deployment."},
                status=HTTPStatus.FORBIDDEN,
            )
            return
        if not self._request_origin_allowed():
            self._send_json({"error": "Cross-origin write request rejected."}, status=HTTPStatus.FORBIDDEN)
            return
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self._handle_post_api(parsed.path)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def _handle_api(self, path: str, query: dict[str, list[str]]) -> None:
        try:
            with connect_db() as connection:
                initialize_database(connection)
                if path == "/api/summary":
                    self._send_json(get_summary(connection))
                elif path == "/api/users":
                    self._send_json(get_users(connection))
                elif path == "/api/service-status":
                    self._send_json(get_service_status(connection))
                elif path == "/api/assets":
                    self._send_json(
                        get_assets(
                            connection,
                            tracked_user_id=_optional_int(query.get("user_id", [""])[0]),
                            limit=_optional_int(query.get("limit", ["100"])[0]) or 100,
                        )
                    )
                elif path == "/api/calls":
                    user_id = _optional_int(query.get("user_id", [""])[0])
                    if not user_id:
                        self._send_json([])
                    else:
                        self._send_json(
                            get_calls(
                                connection,
                                tracked_user_id=user_id,
                                limit=_optional_int(query.get("limit", ["200"])[0]) or 200,
                            )
                        )
                elif path == "/api/assets-review":
                    self._send_json(
                        get_asset_review_queue(
                            connection,
                            limit=_optional_int(query.get("limit", ["50"])[0]) or 50,
                        )
                    )
                elif path == "/api/asset-candidates":
                    asset_id = _optional_int(query.get("asset_id", [""])[0])
                    self._send_json(get_asset_candidates(connection, asset_id=asset_id or 0))
                elif path == "/api/posts":
                    self._send_json(
                        get_posts(
                            connection,
                            tracked_user_id=_optional_int(query.get("user_id", [""])[0]),
                            asset_id=_optional_int(query.get("asset_id", [""])[0]),
                            limit=_optional_int(query.get("limit", ["50"])[0]) or 50,
                        )
                    )
                elif path == "/api/post-context":
                    post_id = query.get("post_id", [""])[0]
                    self._send_json(get_post_context(connection, child_x_post_id=post_id))
                elif path == "/api/thesis":
                    user_id = _optional_int(query.get("user_id", [""])[0])
                    asset_id = _optional_int(query.get("asset_id", [""])[0])
                    if not user_id or not asset_id:
                        self._send_json(None)
                    else:
                        self._send_json(get_thesis(connection, tracked_user_id=user_id, asset_id=asset_id))
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
        except Exception as error:
            self._send_server_error(error)

    def _handle_post_api(self, path: str) -> None:
        try:
            payload = self._read_json_body()
            with connect_db() as connection:
                initialize_database(connection)
                if path == "/api/assets/suppress":
                    asset_id = int(payload.get("asset_id") or 0)
                    if asset_id <= 0:
                        self._send_json({"error": "asset_id is required"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    suppress_asset(connection, asset_id=asset_id, note=str(payload.get("note") or "dashboard"))
                    connection.commit()
                    self._send_json({"ok": True, "asset_id": asset_id})
                elif path == "/api/assets/manual-bind":
                    asset_id = int(payload.get("asset_id") or 0)
                    provider_symbol = str(payload.get("provider_symbol") or "").strip()
                    if asset_id <= 0 or not provider_symbol:
                        self._send_json({"error": "asset_id and provider_symbol are required"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    manual_bind_asset(
                        connection,
                        asset_id=asset_id,
                        provider_symbol=provider_symbol,
                        asset_type=str(payload.get("asset_type") or "unknown"),
                        exchange=str(payload.get("exchange") or ""),
                        currency=str(payload.get("currency") or "USD"),
                        provider=str(payload.get("provider") or "manual"),
                        instrument_name=str(payload.get("instrument_name") or ""),
                        confidence=float(payload.get("confidence") or 1.0),
                        note=str(payload.get("note") or "dashboard"),
                    )
                    connection.commit()
                    self._send_json({"ok": True, "asset_id": asset_id})
                elif path == "/api/assets/accept-top-candidate":
                    asset_id = int(payload.get("asset_id") or 0)
                    if asset_id <= 0:
                        self._send_json({"error": "asset_id is required"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    candidate = connection.execute(
                        """
                        SELECT
                            provider,
                            provider_symbol,
                            asset_type,
                            exchange,
                            currency,
                            instrument_name,
                            confidence
                        FROM asset_resolution_candidates
                        WHERE asset_id = ?
                        ORDER BY candidate_rank, confidence DESC, id
                        LIMIT 1
                        """,
                        (asset_id,),
                    ).fetchone()
                    if candidate is None:
                        self._send_json({"error": "No candidate found for asset"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    manual_bind_asset(
                        connection,
                        asset_id=asset_id,
                        provider_symbol=str(candidate["provider_symbol"] or ""),
                        asset_type=str(candidate["asset_type"] or "unknown"),
                        exchange=str(candidate["exchange"] or ""),
                        currency=str(candidate["currency"] or "USD"),
                        provider=str(candidate["provider"] or "manual"),
                        instrument_name=str(candidate["instrument_name"] or ""),
                        confidence=float(candidate["confidence"] or 1.0),
                        note="accepted top dashboard candidate",
                    )
                    connection.commit()
                    self._send_json({"ok": True, "asset_id": asset_id})
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
        except Exception as error:
            self._send_server_error(error)

    def _read_json_body(self) -> dict[str, object]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 1024 * 64))
        body = json.loads(raw.decode("utf-8"))
        if isinstance(body, dict):
            return body
        return {}

    def _send_html(self, body: str) -> None:
        payload = body.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(self, body: object, *, status: HTTPStatus = HTTPStatus.OK) -> None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_server_error(self, error: Exception) -> None:
        print(f"dashboard error: {type(error).__name__}: {error}", flush=True)
        message = "Internal server error" if self.security_config.public_mode else str(error)
        self._send_json({"error": message}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")


def _optional_int(value: str) -> int | None:
    try:
        return int(value) if value else None
    except ValueError:
        return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve the local research dashboard.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--log-file", default="", help="Optional file path for server logs.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = load_settings()
    try:
        security_config = build_security_config(settings, host=args.host)
    except ValueError as error:
        print(f"Dashboard configuration error: {error}", file=sys.stderr)
        return 2

    DashboardHandler.security_config = security_config

    if args.log_file:
        log_path = Path(args.log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_handle = log_path.open("a", encoding="utf-8")
        sys.stdout = log_handle
        sys.stderr = log_handle

    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(f"Serving dashboard at http://{args.host}:{args.port}", flush=True)
    if security_config.auth_enabled:
        mode = "public" if security_config.public_mode else "authenticated"
        writes = "enabled" if security_config.allow_mutations else "disabled"
        print(f"Dashboard security: {mode} mode; write actions {writes}.", flush=True)
    else:
        print("Dashboard security: local-only unauthenticated mode; write actions enabled.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping dashboard.", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
