from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.settings import LOCAL_DIR, TOKEN_PATH, load_settings
from backend.x_auth import TOKEN_URL, build_authorization_url, build_code_challenge, generate_code_verifier, generate_state


class OAuthCallbackHandler(BaseHTTPRequestHandler):
    server_version = "XOAuthCallback/0.1"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        self.server.authorization_code = query.get("code", [""])[0]  # type: ignore[attr-defined]
        self.server.authorization_state = query.get("state", [""])[0]  # type: ignore[attr-defined]
        self.server.authorization_error = query.get("error", [""])[0]  # type: ignore[attr-defined]

        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"X authorization received. You can return to the terminal.")

    def log_message(self, format: str, *args: object) -> None:
        return


def exchange_code(*, client_id: str, client_secret: str, redirect_uri: str, code: str, code_verifier: str) -> dict[str, object]:
    data = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
    }
    auth = (client_id, client_secret) if client_secret else None
    response = httpx.post(TOKEN_URL, data=data, auth=auth, timeout=30.0)
    if response.status_code >= 400:
        raise RuntimeError(f"Token exchange failed: {response.status_code}\n{response.text}")
    return response.json()


def main() -> int:
    settings = load_settings()
    if not settings.x_client_id:
        print("Missing X_CLIENT_ID in .env")
        return 1

    verifier = generate_code_verifier()
    challenge = build_code_challenge(verifier)
    state = generate_state()
    authorization_url = build_authorization_url(
        client_id=settings.x_client_id,
        redirect_uri=settings.x_redirect_uri,
        code_challenge=challenge,
        state=state,
    )

    parsed_redirect = urlparse(settings.x_redirect_uri)
    host = parsed_redirect.hostname or "127.0.0.1"
    port = parsed_redirect.port or 8000
    path = parsed_redirect.path

    print("\nOpen this URL in your browser to authorize the local app:\n")
    print(authorization_url)
    print(f"\nWaiting for callback on {settings.x_redirect_uri}\n")

    server = HTTPServer((host, port), OAuthCallbackHandler)
    server.authorization_code = ""  # type: ignore[attr-defined]
    server.authorization_state = ""  # type: ignore[attr-defined]
    server.authorization_error = ""  # type: ignore[attr-defined]

    while not server.authorization_code and not server.authorization_error:  # type: ignore[attr-defined]
        server.handle_request()

    if server.authorization_error:  # type: ignore[attr-defined]
        print(f"Authorization failed: {server.authorization_error}")  # type: ignore[attr-defined]
        return 1

    if server.authorization_state != state:  # type: ignore[attr-defined]
        print("Authorization failed: state mismatch.")
        return 1

    if path and not path.startswith("/auth/x/callback"):
        print(f"Warning: callback path is {path}; make sure it matches the X portal exactly.")

    tokens = exchange_code(
        client_id=settings.x_client_id,
        client_secret=settings.x_client_secret,
        redirect_uri=settings.x_redirect_uri,
        code=server.authorization_code,  # type: ignore[attr-defined]
        code_verifier=verifier,
    )

    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
    print(f"Saved OAuth user token response to {TOKEN_PATH}")
    print("Next: run python scripts/x_access_test.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

