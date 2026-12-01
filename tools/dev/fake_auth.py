"""Fake Supabase Auth for local testing: just enough of /auth/v1 for supabase-js (password sign-in, sign-up, session
refresh, the user, sign-out) and for the /api functions (GET /auth/v1/user with the token).
Accounts: the two test users in dev_env.py, plus anyone who signs up while it runs (kept in memory only).
    python tools/dev/fake_auth.py"""
import base64
import hashlib
import hmac
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dev_env as E  # noqa: E402

NOW = datetime.now(timezone.utc).isoformat()
USERS = {u["email"]: {"id": u["id"], "email": u["email"], "password": E.PASSWORD, "meta": {"full_name": u["name"]}} for u in E.USERS}
TTL = 3600


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def token(u: dict) -> str:
    now = int(time.time())
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps({"sub": u["id"], "email": u["email"], "role": "authenticated", "aud": "authenticated",
                            "iat": now, "exp": now + TTL, "session_id": str(uuid.uuid4())}).encode())
    sig = _b64(hmac.new(E.JWT_SECRET.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


def check(tok: str) -> dict | None:
    try:
        head, body, sig = tok.split(".")
        good = _b64(hmac.new(E.JWT_SECRET.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest())
        claims = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if not hmac.compare_digest(sig, good) or claims.get("exp", 0) < time.time():
        return None
    return next((u for u in USERS.values() if u["id"] == claims.get("sub")), None)


def public(u: dict) -> dict:
    return {"id": u["id"], "aud": "authenticated", "role": "authenticated", "email": u["email"], "phone": "",
            "email_confirmed_at": NOW, "confirmed_at": NOW, "last_sign_in_at": NOW,
            "app_metadata": {"provider": "email", "providers": ["email"]}, "user_metadata": u["meta"],
            "identities": [], "created_at": NOW, "updated_at": NOW, "is_anonymous": False}


def session(u: dict) -> dict:
    # the refresh token carries the user id, so a session survives a restart of this server
    return {"access_token": token(u), "token_type": "bearer", "expires_in": TTL, "expires_at": int(time.time()) + TTL,
            "refresh_token": f"{u['id']}.{uuid.uuid4().hex}", "user": public(u)}


class Auth(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):     # quiet: one short line per request, never a body
        sys.stderr.write(f"[auth] {self.command} {urlparse(self.path).path}\n")

    def _send(self, status: int, body=None):
        data = b"" if body is None else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin") or "*")
        self.send_header("Access-Control-Allow-Credentials", "true")
        self.send_header("Access-Control-Allow-Headers", "authorization, apikey, content-type, x-client-info, x-supabase-api-version")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        if body is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"{}") if n else {}
        except ValueError:
            return {}

    def _me(self) -> dict | None:
        a = self.headers.get("Authorization", "")
        return check(a[7:]) if a.startswith("Bearer ") else None

    def _bad(self, code: str, msg: str, status: int = 400):
        self._send(status, {"code": status, "error_code": code, "msg": msg, "error": code, "error_description": msg})

    def do_OPTIONS(self):
        self._send(204)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/auth/v1/settings":
            return self._send(200, {"external": {"email": True, "google": False, "phone": False}, "disable_signup": False,
                                    "mailer_autoconfirm": True})
        if path == "/auth/v1/user":
            u = self._me()
            return self._send(200, public(u)) if u else self._bad("bad_jwt", "invalid JWT", 401)
        if path == "/auth/v1/health":
            return self._send(200, {"name": "fake-auth"})
        self._send(404, {"msg": "not here"})

    def do_PUT(self):
        if urlparse(self.path).path != "/auth/v1/user":
            return self._send(404, {"msg": "not here"})
        u = self._me()
        if not u:
            return self._bad("bad_jwt", "invalid JWT", 401)
        b = self._json()
        if b.get("password"):
            u["password"] = b["password"]
        if isinstance(b.get("data"), dict):
            u["meta"].update(b["data"])
        self._send(200, public(u))

    def do_POST(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        b = self._json()
        if url.path == "/auth/v1/token" and q.get("grant_type") == "password":
            u = USERS.get((b.get("email") or "").strip().lower())
            if not u or u["password"] != b.get("password"):
                return self._bad("invalid_credentials", "Invalid login credentials")
            return self._send(200, session(u))
        if url.path == "/auth/v1/token" and q.get("grant_type") == "refresh_token":
            uid = (b.get("refresh_token") or "").split(".")[0]
            u = next((x for x in USERS.values() if x["id"] == uid), None)
            return self._send(200, session(u)) if u else self._bad("refresh_token_not_found", "Invalid Refresh Token")
        if url.path == "/auth/v1/signup":
            email = (b.get("email") or "").strip().lower()
            if not email or len(b.get("password") or "") < 6:
                return self._bad("validation_failed", "email and a 6+ character password are required")
            if email in USERS:
                return self._bad("user_already_exists", "User already registered", 422)
            USERS[email] = {"id": str(uuid.uuid4()), "email": email, "password": b["password"], "meta": dict(b.get("data") or {})}
            return self._send(200, session(USERS[email]))
        if url.path == "/auth/v1/logout":
            return self._send(204)
        if url.path in ("/auth/v1/recover", "/auth/v1/otp"):
            return self._send(200, {})
        self._send(404, {"msg": "not here"})


if __name__ == "__main__":
    print(f"fake auth on {E.AUTH_PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", E.AUTH_PORT), Auth).serve_forever()
