"""The owner's daily reminder: web push to the phones where he turned it on. The VAPID private key lives only in
push_keys, which no working role can read: the owner's notify job makes it once and signs with it. The public half is
copied to app_config for the site. Same as db/migrations/010_push.sql."""
from __future__ import annotations

import base64
import json

MIGRATION = """create table if not exists push_subs (
  endpoint   text primary key,
  user_id    uuid not null,
  p256dh     text not null,
  auth       text not null,
  created_at timestamptz not null default now()
);
create index if not exists push_subs_user on push_subs (user_id);
create table if not exists push_keys (id int primary key default 1 check (id = 1), public_key text not null, private_key text not null);
create table if not exists app_config (key text primary key, value text not null);
"""


def public_key(cx) -> str | None:
    r = cx.execute("select value from app_config where key = 'vapid_public'").fetchone()
    return r[0] if r else None


def subscribed(cx, uid: str) -> bool:
    return bool(cx.execute("select 1 from push_subs where user_id = %s limit 1", (uid,)).fetchone())


def save(cx, uid: str, sub: dict) -> bool:
    try:
        ep, keys = str(sub["endpoint"]), sub["keys"]
        p, a = str(keys["p256dh"]), str(keys["auth"])
    except (KeyError, TypeError):
        return False
    if not ep.startswith("https://") or len(ep) > 1000 or len(p) > 200 or len(a) > 100:
        return False
    cx.execute("""insert into push_subs (endpoint, user_id, p256dh, auth) values (%s, %s, %s, %s)
                  on conflict (endpoint) do update set user_id = excluded.user_id, p256dh = excluded.p256dh, auth = excluded.auth""", (ep, uid, p, a))
    cx.execute("delete from push_subs where user_id = %s and endpoint not in (select endpoint from push_subs where user_id = %s order by created_at desc limit 5)", (uid, uid))
    return True


def drop(cx, uid: str) -> None:
    cx.execute("delete from push_subs where user_id = %s", (uid,))


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def ensure_keys(cx) -> str:
    """Make the key pair once (owner connection only). Returns the private key (PEM)."""
    r = cx.execute("select public_key, private_key from push_keys where id = 1").fetchone()
    if not r:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        k = ec.generate_private_key(ec.SECP256R1())
        pub = b64u(k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
        pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        cx.execute("insert into push_keys (id, public_key, private_key) values (1, %s, %s) on conflict do nothing", (pub, pem))
        r = cx.execute("select public_key, private_key from push_keys where id = 1").fetchone()
    cx.execute("insert into app_config (key, value) values ('vapid_public', %s) on conflict (key) do update set value = excluded.value", (r[0],))
    return r[1]


def today_line(cx, uid: str) -> str:
    """No money in it: it shows on a locked screen."""
    a, s, n = cx.execute("""select count(*) filter (where (created_at at time zone 'Africa/Cairo')::date = (now() at time zone 'Africa/Cairo')::date),
                                   count(*) filter (where status = 'sold' and (sold_at at time zone 'Africa/Cairo')::date = (now() at time zone 'Africa/Cairo')::date),
                                   count(*) filter (where status <> 'sold' and deleted_at is null)
                            from my_cars where user_id = %s""", (uid,)).fetchone()
    if not a and not s:
        return f"ضيف العربيات اللي دخلت النهارده وعلّم اللي اتباعت. عندك {n} عربية في المعرض."
    return f"النهارده: {a} دخلت و{s} اتباعت. عندك {n} في المعرض. لو في حاجة لسه ماتسجلتش، ضيفها."


def send_all(cx) -> dict:
    """The daily reminder to every owner who turned it on. Subscriptions the push service says are gone are deleted."""
    from pywebpush import WebPushException, webpush
    from py_vapid import Vapid
    pem = ensure_keys(cx)
    vapid = Vapid.from_pem(pem.encode())
    sent = gone = failed = 0
    for ep, uid, p, a in cx.execute("select endpoint, user_id, p256dh, auth from push_subs").fetchall():
        body = json.dumps({"title": "في جديد في معرضك النهارده؟", "body": today_line(cx, uid), "url": "/?go=garage"}, ensure_ascii=False)
        try:
            webpush({"endpoint": ep, "keys": {"p256dh": p, "auth": a}}, body, vapid_private_key=vapid, vapid_claims={"sub": "https://sa3arly-6c4z.vercel.app"}, ttl=6 * 3600)
            sent += 1
        except WebPushException as e:
            code = getattr(e.response, "status_code", 0)
            if code in (404, 410):
                cx.execute("delete from push_subs where endpoint = %s", (ep,))
                gone += 1
            else:
                failed += 1
    return {"sent": sent, "gone": gone, "failed": failed}
