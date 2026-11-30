"""Who uses the app, when and for how long: one row per opening of the app (a visit), pinged while it is on screen.
Only the owner's admin page reads it. Same as db/migrations/009_usage.sql."""
from __future__ import annotations

import re

MIGRATION = """create table if not exists visits (
  sid        uuid primary key,                      -- one opening of the app or the site
  device     uuid not null,                         -- a random id the browser keeps, so a returning visitor is known
  user_id    uuid,                                  -- set when the visitor is signed in
  started    timestamptz not null default now(),
  last_seen  timestamptz not null default now(),
  screens    int not null default 1,
  pwa        boolean not null default false,        -- opened as the installed app
  mobile     boolean not null default false
);
create index if not exists visits_started on visits (started desc);
create index if not exists visits_device on visits (device, started desc);
create table if not exists seen_users (              -- the email of every account that used the app, for the admin page
  user_id    uuid primary key,
  email      text,
  first_seen timestamptz not null default now(),
  last_seen  timestamptz not null default now()
);
create table if not exists admins (user_id uuid primary key);   -- filled only by the owner's lockdown job
"""

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
MAX_HOURS = 12            # a visit that pings past this is a tab left open: it stops counting


def clean(body: dict) -> dict | None:
    sid, dev = str(body.get("sid") or ""), str(body.get("dev") or "")
    if not UUID.match(sid) or not UUID.match(dev) or body.get("ev") not in ("start", "ping", "who"):
        return None
    try:
        screens = max(1, min(500, int(body.get("screens") or 1)))
    except (TypeError, ValueError):
        screens = 1
    return {"sid": sid, "dev": dev, "ev": body["ev"], "screens": screens, "pwa": body.get("pwa") is True, "mobile": body.get("mobile") is True}


def start(cx, v: dict, uid: str | None, email: str | None) -> bool:
    """A new visit. False when this browser already opened 60 visits in the last hour (someone scripting it)."""
    n, flood = cx.execute("""select count(*) filter (where device = %s and started > now() - interval '1 hour'),
                                    count(*) filter (where started > now() - interval '1 minute')
                             from visits where started > now() - interval '1 hour'""", (v["dev"],)).fetchone()
    if n >= 60 or flood >= 300:          # the device id is the browser's own word, so a cap for everyone too
        return False
    cx.execute("""insert into visits (sid, device, user_id, screens, pwa, mobile) values (%s, %s, %s, %s, %s, %s)
                  on conflict (sid) do nothing""", (v["sid"], v["dev"], uid, v["screens"], v["pwa"], v["mobile"]))
    if uid:
        seen(cx, uid, email)
    return True


def ping(cx, v: dict) -> None:
    cx.execute(f"""update visits set last_seen = now(), screens = greatest(screens, %s)
                   where sid = %s and started > now() - interval '{MAX_HOURS} hours'""", (v["screens"], v["sid"]))


def who(cx, v: dict, uid: str, email: str | None) -> None:
    """Signed in during the visit: the visit (and this browser's other visits today) belong to the account."""
    cx.execute("update visits set user_id = %s where device = %s and user_id is null and started > now() - interval '1 day'", (uid, v["dev"]))
    seen(cx, uid, email)


def seen(cx, uid: str, email: str | None) -> None:
    cx.execute("""insert into seen_users (user_id, email) values (%s, %s)
                  on conflict (user_id) do update set last_seen = now(), email = coalesce(excluded.email, seen_users.email)""",
               (uid, (email or "")[:200] or None))


def is_admin(cx, uid: str | None) -> bool:
    return bool(uid) and bool(cx.execute("select 1 from admins where user_id = %s", (uid,)).fetchone())


def report(cx) -> dict:
    """Everything the admin page shows."""
    dur = "extract(epoch from (last_seen - started))"
    one = lambda q: cx.execute(q).fetchone()
    now = one("select count(*) from visits where last_seen > now() - interval '2 minutes'")[0]
    today = one(f"""select count(distinct device), count(*), coalesce(round(avg({dur})), 0), count(distinct user_id)
                    from visits where started >= date_trunc('day', now() at time zone 'Africa/Cairo') at time zone 'Africa/Cairo'""")
    days = cx.execute(f"""select to_char(d, 'YYYY-MM-DD'),
                            (select count(distinct device) from visits where (started at time zone 'Africa/Cairo')::date = d),
                            (select count(*) from visits where (started at time zone 'Africa/Cairo')::date = d),
                            (select coalesce(round(avg({dur})), 0) from visits where (started at time zone 'Africa/Cairo')::date = d)
                          from generate_series((now() at time zone 'Africa/Cairo')::date - 13, (now() at time zone 'Africa/Cairo')::date, '1 day') d
                          order by d""").fetchall()
    total = one("select count(distinct device), count(*), coalesce(round(sum(" + dur + ")), 0) from visits")
    users = cx.execute(f"""select s.email, p.name, p.showroom, p.role, s.first_seen, s.last_seen,
                             (select count(*) from visits v where v.user_id = s.user_id),
                             (select coalesce(round(sum(extract(epoch from (v.last_seen - v.started)))), 0) from visits v where v.user_id = s.user_id)
                           from seen_users s left join profiles p on p.user_id = s.user_id
                           order by s.last_seen desc limit 300""").fetchall()
    recent = cx.execute(f"""select v.started, round(extract(epoch from (v.last_seen - v.started))), v.screens, v.pwa, v.mobile, s.email, p.name, v.device::text,
                              v.last_seen > now() - interval '2 minutes'
                            from visits v left join seen_users s on s.user_id = v.user_id left join profiles p on p.user_id = v.user_id
                            order by v.started desc limit 100""").fetchall()
    iso = lambda t: t.isoformat() if t else None
    return {
        "now": now,
        "today": {"visitors": today[0], "visits": today[1], "avg_seconds": int(today[2]), "accounts": today[3]},
        "total": {"visitors": total[0], "visits": total[1], "seconds": int(total[2])},
        "days": [{"day": d, "visitors": a, "visits": b, "avg_seconds": int(c)} for d, a, b, c in days],
        "users": [{"email": e, "name": n, "showroom": sh, "role": r, "first": iso(f), "last": iso(l), "visits": c, "seconds": int(t)}
                  for e, n, sh, r, f, l, c, t in users],
        "recent": [{"at": iso(a), "seconds": int(s or 0), "screens": sc, "pwa": pw, "mobile": mo, "email": e, "name": n,
                    "device": dv[:6], "live": lv} for a, s, sc, pw, mo, e, n, dv, lv in recent],
    }
