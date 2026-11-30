from http.server import BaseHTTPRequestHandler

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root, for the sa3arly package

from sa3arly import usage  # noqa: E402
from sa3arly.http_shared import connect, send, user_id  # noqa: E402


class handler(BaseHTTPRequestHandler):
    """GET: the usage report, only for accounts in the admins table (checked on the verified token, never on what the app says)."""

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
