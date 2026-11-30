from http.server import BaseHTTPRequestHandler

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root, for the sa3arly package

from sa3arly import usage  # noqa: E402
from sa3arly.http_shared import connect, read_json, send, user_id, user_info  # noqa: E402


class handler(BaseHTTPRequestHandler):
    """GET: the owner's usage report (admins only, checked on the verified token). One file with tracking, because
    the Vercel plan allows 12 functions.
    POST {sid, dev, ev: start|ping|who, screens, pwa, mobile}. The token is checked on start and who only;
    pings carry nothing but the visit id. Never fails the page: errors are answered 204 like everything else."""

    def do_GET(self):
        uid = user_id(self)
        if not uid:
            return send(self, 401, {"error": "sign in"})
        try:
            with connect() as cx:
                if not usage.is_admin(cx, uid):
                    return send(self, 403, {"error": "not an admin"})
                send(self, 200, usage.report(cx))
        except Exception as e:
            send(self, 503, {"error": type(e).__name__})

    def do_POST(self):
        v = usage.clean(read_json(self, 2_000))
        if not v:
            return send(self, 400, {"error": "bad visit"})
        try:
            u = user_info(self) if v["ev"] in ("start", "who") else None
            with connect() as cx:
                if v["ev"] == "start":
                    if not usage.start(cx, v, u and u["id"], u and u["email"]):
                        return send(self, 429, {"error": "slow down"})
                elif v["ev"] == "who":
                    if u:
                        usage.who(cx, v, u["id"], u["email"])
                else:
                    usage.ping(cx, v)
        except Exception:
            pass
        self.send_response(204)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
