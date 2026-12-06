from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

DEFAULT_REDIRECT_URI = "http://127.0.0.1:8765/callback"
DEFAULT_SCOPES = (
    "tweet.read tweet.write users.read media.write offline.access"
)
AUTHORIZE_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"


@dataclass
class OAuthTokens:
    access_token: str
    refresh_token: str | None
    expires_in: int | None
    scope: str | None
    token_type: str | None


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_pkce_pair() -> tuple[str, str]:
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def build_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    scope: str,
    state: str,
    code_challenge: str,
) -> str:
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": scope,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return AUTHORIZE_URL + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def exchange_code(
    *,
    client_id: str,
    client_secret: str | None,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    timeout: float = 30.0,
) -> OAuthTokens:
    body = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
            "client_id": client_id,
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if client_secret:
        basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
        headers["Authorization"] = f"Basic {basic}"
    req = urllib.request.Request(TOKEN_URL, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"token exchange failed HTTP {e.code}: {detail}") from e
    access = payload.get("access_token")
    if not access:
        raise RuntimeError(f"token response missing access_token: {payload!r}")
    return OAuthTokens(
        access_token=access,
        refresh_token=payload.get("refresh_token"),
        expires_in=payload.get("expires_in"),
        scope=payload.get("scope"),
        token_type=payload.get("token_type"),
    )


class _CallbackServer(HTTPServer):
    def __init__(self, server_address: tuple[str, int], expected_state: str):
        super().__init__(server_address, _CallbackHandler)
        self.expected_state = expected_state
        self.result: dict[str, str] | None = None
        self.error: str | None = None
        self._event = threading.Event()

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)


class _CallbackHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def do_GET(self) -> None:  # noqa: N802
        server: _CallbackServer = self.server  # type: ignore[assignment]
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")
            return
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("error"):
            server.error = qs.get("error_description", qs.get("error", ["unknown"]))[0]
            body = b"<html><body><h1>Authorization failed</h1><p>You can close this tab.</p></body></html>"
            self.send_response(400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            server._event.set()
            return
        state = (qs.get("state") or [""])[0]
        code = (qs.get("code") or [""])[0]
        if state != server.expected_state:
            server.error = "state mismatch"
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"state mismatch")
            server._event.set()
            return
        if not code:
            server.error = "missing code"
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"missing code")
            server._event.set()
            return
        server.result = {"code": code, "state": state}
        body = (
            b"<html><body><h1>Authorization OK</h1>"
            b"<p>You can close this tab and return to the terminal.</p></body></html>"
        )
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        server._event.set()


def run_local_oauth(
    *,
    client_id: str,
    client_secret: str | None,
    redirect_uri: str = DEFAULT_REDIRECT_URI,
    scope: str = DEFAULT_SCOPES,
    open_browser: bool = True,
    wait_timeout: float = 300.0,
) -> OAuthTokens:
    parsed = urllib.parse.urlparse(redirect_uri)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 8765
    verifier, challenge = make_pkce_pair()
    state = secrets.token_urlsafe(16)
    url = build_authorize_url(
        client_id=client_id,
        redirect_uri=redirect_uri,
        scope=scope,
        state=state,
        code_challenge=challenge,
    )

    server = _CallbackServer((host, port), expected_state=state)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        print("Open this URL in a browser (logged in as @HE611luck):\n")
        print(url)
        print()
        if open_browser:
            webbrowser.open(url)
        if not server.wait(wait_timeout):
            raise RuntimeError("timed out waiting for OAuth callback")
        if server.error:
            raise RuntimeError(f"authorization failed: {server.error}")
        assert server.result is not None
        return exchange_code(
            client_id=client_id,
            client_secret=client_secret,
            code=server.result["code"],
            redirect_uri=redirect_uri,
            code_verifier=verifier,
        )
    finally:
        server.shutdown()


def save_token_files(
    tokens: OAuthTokens,
    *,
    token_path: Path,
    env_path: Path | None = None,
) -> None:
    payload = {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "expires_in": tokens.expires_in,
        "scope": tokens.scope,
        "token_type": tokens.token_type,
    }
    token_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.chmod(token_path, 0o600)
    if env_path is not None:
        lines = [f"export X_BEARER_TOKEN={tokens.access_token!r}\n"]
        if tokens.refresh_token:
            lines.append(f"export X_REFRESH_TOKEN={tokens.refresh_token!r}\n")
        env_path.write_text("".join(lines), encoding="utf-8")
        os.chmod(env_path, 0o600)


def _package_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_oauth_client_credentials() -> tuple[str | None, str | None]:
    """Client id/secret from env, else gitignored .x_oauth_client.json."""
    cid = (os.environ.get("X_CLIENT_ID") or "").strip() or None
    secret = (os.environ.get("X_CLIENT_SECRET") or "").strip() or None
    if cid:
        return cid, secret
    path = _package_root() / ".x_oauth_client.json"
    if not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None
    cid = str(data.get("client_id") or "").strip() or None
    secret = str(data.get("client_secret") or "").strip() or None
    return cid, secret


def refresh_user_token_if_stale(*, max_age_seconds: float = 6500) -> bool:
    """
    Exchange the stored refresh_token when the access token file is old.
    Returns True when a new access token was saved.
    """
    root = _package_root()
    token_path = root / ".x_oauth_tokens.json"
    env_path = root / ".x_bearer.env"
    if not token_path.is_file():
        return False
    if time.time() - token_path.stat().st_mtime < max_age_seconds:
        return False
    data = json.loads(token_path.read_text(encoding="utf-8"))
    refresh_token = (data.get("refresh_token") or "").strip()
    if not refresh_token:
        raise RuntimeError("X access token is stale and .x_oauth_tokens.json has no refresh_token")
    client_id, client_secret = load_oauth_client_credentials()
    if not client_id:
        raise RuntimeError(
            "X access token is stale. Set X_CLIENT_ID/X_CLIENT_SECRET "
            "or write x-publish/.x_oauth_client.json"
        )
    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
        }
    ).encode()
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if client_secret:
        basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
        headers["Authorization"] = f"Basic {basic}"
    req = urllib.request.Request(TOKEN_URL, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"X token refresh failed HTTP {e.code}: {detail}") from e
    access = payload.get("access_token")
    if not access:
        raise RuntimeError("X token refresh response missing access_token")
    save_token_files(
        OAuthTokens(
            access_token=access,
            refresh_token=payload.get("refresh_token") or refresh_token,
            expires_in=payload.get("expires_in"),
            scope=payload.get("scope"),
            token_type=payload.get("token_type"),
        ),
        token_path=token_path,
        env_path=env_path,
    )
    return True


def resolve_client_credentials(
    client_id: str | None = None,
    client_secret: str | None = None,
) -> tuple[str, str | None]:
    cid = (client_id or os.environ.get("X_CLIENT_ID") or "").strip()
    secret = (client_secret or os.environ.get("X_CLIENT_SECRET") or "").strip() or None
    if not cid:
        raise RuntimeError(
            "Missing X OAuth Client ID. Pass --client-id or set env X_CLIENT_ID."
        )
    return cid, secret
