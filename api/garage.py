from http.server import BaseHTTPRequestHandler

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root, for the sa3arly package

from sa3arly import garage, push  # noqa: E402
from sa3arly.http_shared import connect, query, read_json, send, user_info  # noqa: E402


def signed_in(h):
    u = user_info(h)
    if not u:
        send(h, 401, {"error": "sign in"})
    return u


def car_id(h):
    try:
        return int(query(h).get("id", ""))
    except ValueError:
        send(h, 400, {"error": "id"})
        return None


def owner_only(f: dict, sc: dict) -> dict:
    """A team member never sets what the owner paid or spent (he may record what a car sold for)."""
    return f if sc["owner"] else {k: v for k, v in f.items() if k not in ("cost", "expenses")}


class handler(BaseHTTPRequestHandler):
    """عربياتي of a showroom: GET (all, or ?id= with photos), POST (add), PUT ?id= (edit), DELETE ?id=.
    The owner and the people he added by email work on the same cars; only the owner sees and sets the buy price.
    ?team: GET the team, POST {email} to add someone, DELETE ?team&email= to remove (owner only)."""

    def do_GET(self):
        u = signed_in(self)
        if not u:
            return
        q = query(self)
        one = "id" in q
        cid = car_id(self) if one else None
        if one and cid is None:
            return
        try:
            with connect() as cx:
                sc = garage.scope(cx, u["id"], u["email"])
                info = {"owner": sc["owner"], "shop": sc["name"],
                        "size": len(garage.team(cx, sc["shop"])) if sc["owner"] else 0}
                if "team" in q:
                    return send(self, 200, dict(info, members=garage.team(cx, sc["shop"]) if sc["owner"] else []))
                if "push" in q:
                    return send(self, 200, {"key": push.public_key(cx), "on": push.subscribed(cx, u["id"]), "owner": sc["owner"]})
                if "ledger" in q:
                    if not sc["owner"]:
                        return send(self, 403, {"error": "owner only"})
                    return send(self, 200, garage.ledger(cx, sc["shop"], q.get("ledger", "")))
                if one:
                    item = garage.get(cx, sc["shop"], cid, sc["owner"])
                    return send(self, 200 if item else 404, {"item": item} if item else {"error": "not found"})
                send(self, 200, {"items": garage.listing(cx, sc["shop"], sc["owner"]), "team": info})
        except Exception as e:
            send(self, 503, {"error": type(e).__name__})

    def do_POST(self):
        u = signed_in(self)
        if not u:
            return
        if "push" in query(self):                       # the daily reminder: the showroom's owner only
            body = read_json(self, 4_000)
            try:
                with connect() as cx:
                    sc = garage.scope(cx, u["id"], u["email"])
                    if not sc["owner"]:
                        return send(self, 403, {"error": "owner only"})
                    if not push.save(cx, u["id"], body.get("subscription") or {}):
                        return send(self, 400, {"error": "subscription"})
                    return send(self, 200, {"on": True})
            except Exception as e:
                return send(self, 503, {"error": type(e).__name__})
        if "team" in query(self):
            body = read_json(self, 4_000)
            try:
                with connect() as cx:
                    sc = garage.scope(cx, u["id"], u["email"])
                    if not sc["owner"]:
                        return send(self, 403, {"error": "owner only"})
                    why = garage.team_add(cx, sc["shop"], u["email"], body.get("email"))
                    if why:
                        return send(self, 400, {"error": why})
                    return send(self, 200, {"members": garage.team(cx, sc["shop"])})
            except Exception as e:
                return send(self, 503, {"error": type(e).__name__})
        f, why = garage.clean(read_json(self, 4_200_000))
        if f is None:
            return send(self, 400, {"error": why})
        try:
            with connect() as cx:
                sc = garage.scope(cx, u["id"], u["email"])
                item = garage.add(cx, sc["shop"], owner_only(f, sc), u["id"], sc["owner"])
                if item == "full":
                    return send(self, 409, {"error": "full"})
                send(self, 200, {"item": item})
        except Exception as e:
            send(self, 503, {"error": type(e).__name__})

    def do_PUT(self):
        u = signed_in(self)
        if not u:
            return
        cid = car_id(self)
        if cid is None:
            return
        f, why = garage.clean(read_json(self, 4_200_000), partial=True)
        if f is None:
            return send(self, 400, {"error": why})
        try:
            with connect() as cx:
                sc = garage.scope(cx, u["id"], u["email"])
                item = garage.update(cx, sc["shop"], cid, owner_only(f, sc), u["id"], sc["owner"])
                send(self, 200 if item else 404, {"item": item} if item else {"error": "not found"})
        except Exception as e:
            send(self, 503, {"error": type(e).__name__})

    def do_DELETE(self):
        u = signed_in(self)
        if not u:
            return
        q = query(self)
        try:
            with connect() as cx:
                sc = garage.scope(cx, u["id"], u["email"])
                if "push" in q:
                    push.drop(cx, u["id"])
                    return send(self, 200, {"on": False})
                if "team" in q:
                    if not sc["owner"]:
                        return send(self, 403, {"error": "owner only"})
                    garage.team_remove(cx, sc["shop"], q.get("email", ""))
                    return send(self, 200, {"members": garage.team(cx, sc["shop"])})
                cid = car_id(self)
                if cid is None:
                    return
                send(self, 200, {"ok": garage.remove(cx, sc["shop"], cid)})
        except Exception as e:
            send(self, 503, {"error": type(e).__name__})
