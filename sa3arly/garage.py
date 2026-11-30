"""عربياتي: a trader's own cars in stock, private to each user (see db/migrations/004_my_cars.sql)."""
from __future__ import annotations

from .secure import ddl

import json
import re

# same as db/migrations/004_my_cars.sql (db/ isn't shipped to Vercel), run once per cold start
MIGRATION = """-- عربياتي: the cars a trader has in stock. Private to each user (no one else ever sees them), written only by the
-- /api/garage function (server side, checks the Supabase Auth token): RLS on, no policies.
create table if not exists my_cars (
  id         bigserial primary key,
  user_id    uuid not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  make       text not null,
  model      text not null,
  year       int  not null,
  trim       text,
  km         int  not null,
  price      bigint,
  status     text not null default 'available' check (status in ('available', 'reserved', 'sold')),
  notes      text,
  details    jsonb not null default '{}'::jsonb,
  cover      text,
  photos     jsonb not null default '[]'::jsonb
);
create index if not exists my_cars_user on my_cars (user_id, updated_at desc);
alter table my_cars enable row level security;
-- the showroom's team: the owner (user_id of the cars) adds people by email; they see and change the cars,
-- never what the owner paid for them. Who added and who last changed each car is kept.
alter table my_cars add column if not exists cost bigint;          -- what the owner paid
alter table my_cars add column if not exists expenses bigint;      -- what he spent on it since (repairs, papers, transport)
alter table my_cars add column if not exists added_by uuid;
alter table my_cars add column if not exists edited_by uuid;
create table if not exists team_members (
  owner_id   uuid not null,
  email      text not null,
  member_id  uuid,                      -- filled the first time that person signs in
  added_at   timestamptz not null default now(),
  primary key (owner_id, email)
);
create unique index if not exists team_members_member on team_members (member_id) where member_id is not null;
alter table team_members enable row level security;
"""
TEAM_MAX = 20
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
LIMIT = 300                   # cars per user
STATUSES = ("available", "reserved", "sold")
PHOTOS_MAX = 20               # per car (the app sends them smaller when there are many)
PHOTO_MAX = 200_000           # chars of one data: URL (the app sends ~800px JPEGs, usually 50-120 KB)
COVER_MAX = 40_000            # the small list thumbnail
DETAILS_MAX = 20_000
_DATA_URL = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")
_COLS = ("c.id, c.created_at, c.updated_at, c.make, c.model, c.year, c.trim, c.km, c.price, c.status, c.notes, c.details, c.cover, "
         "jsonb_array_length(c.photos), c.cost, c.expenses, coalesce(pa.name, sa.email), coalesce(pe.name, se.email), c.added_by = c.edited_by")
_FROM = ("my_cars c left join profiles pa on pa.user_id = c.added_by left join seen_users sa on sa.user_id = c.added_by "
         "left join profiles pe on pe.user_id = c.edited_by left join seen_users se on se.user_id = c.edited_by")
_ready = False


def ensure(cx) -> None:
    global _ready
    if not _ready:
        ddl(cx, MIGRATION)
        _ready = True


def _row(r, photos=None, owner: bool = True) -> dict:
    out = {"id": r[0], "at": r[1].isoformat(), "updated": r[2].isoformat(),
           "car": {"make": r[3], "model": r[4], "year": r[5], "trim": r[6]}, "km": r[7], "price": r[8],
           "status": r[9], "notes": r[10] or "", "details": r[11] or {}, "cover": r[12], "nPhotos": r[13],
           "addedBy": r[16], "editedBy": None if r[18] else r[17]}
    if owner:                                     # what he paid and spent: the owner's eyes only
        out["cost"], out["expenses"] = r[14], r[15]
    if photos is not None:
        out["photos"] = photos
    return out


def _photo(v, cap) -> bool:
    return isinstance(v, str) and len(v) <= cap and bool(_DATA_URL.match(v))


def clean(body: dict, partial: bool = False) -> tuple[dict | None, str]:
    """Validated columns to write, or (None, reason). partial=True (an edit) leaves missing keys as they are."""
    out: dict = {}
    if "car" in body or not partial:
        car = body.get("car") or {}
        try:
            out.update(make=str(car["make"]).strip()[:60], model=str(car["model"]).strip()[:60], year=int(car["year"]),
                       trim=(str(car.get("trim") or "").strip()[:60] or None))
        except (KeyError, TypeError, ValueError):
            return None, "car"
        if not out["make"] or not out["model"] or not 1980 <= out["year"] <= 2030:
            return None, "car"
    if "km" in body or not partial:
        try:
            out["km"] = int(body["km"])
        except (KeyError, TypeError, ValueError):
            return None, "km"
        if not 0 <= out["km"] <= 2_000_000:
            return None, "km"
    if "price" in body:
        v = body["price"]
        if v in (None, ""):
            out["price"] = None
        else:
            try:
                out["price"] = int(v)
            except (TypeError, ValueError):
                return None, "price"
            if not 1_000 <= out["price"] <= 100_000_000:
                return None, "price"
    if "status" in body or not partial:
        v = body.get("status") or "available"
        if v not in STATUSES:
            return None, "status"
        out["status"] = v
    for k in ("cost", "expenses"):
        if k in body:
            v = body[k]
            if v in (None, ""):
                out[k] = None
                continue
            try:
                out[k] = int(v)
            except (TypeError, ValueError):
                return None, k
            if not 0 <= out[k] <= 100_000_000:
                return None, k
    if "notes" in body:
        v = str(body["notes"] or "").strip()
        if len(v) > 2000:
            return None, "notes"
        out["notes"] = v or None
    if "details" in body:
        d = body["details"] if isinstance(body["details"], dict) else {}
        s = json.dumps(d, ensure_ascii=False)
        if len(s) > DETAILS_MAX:
            return None, "details"
        out["details"] = s
    if "photos" in body:
        ph = body["photos"] if isinstance(body["photos"], list) else []
        if len(ph) > PHOTOS_MAX or not all(_photo(p, PHOTO_MAX) for p in ph):
            return None, "photos"
        out["photos"] = json.dumps(ph)
    if "cover" in body:
        v = body["cover"] or None
        if v is not None and not _photo(v, COVER_MAX):
            return None, "cover"
        out["cover"] = v
    return out, ""


def scope(cx, uid: str, email: str | None) -> dict:
    """Whose cars this person works on. A team member works on the owner's; the first sign-in with an invited
    email links that account to the invitation."""
    ensure(cx)
    r = cx.execute("select owner_id from team_members where member_id = %s", (uid,)).fetchone()
    if not r and email:
        r = cx.execute("""update team_members set member_id = %s
                          where ctid = (select ctid from team_members where lower(email) = lower(%s) and member_id is null
                                        order by added_at limit 1) and owner_id <> %s
                          returning owner_id""", (uid, email, uid)).fetchone()
    if not r:
        return {"shop": uid, "owner": True, "name": None}
    n = cx.execute("select coalesce(nullif(showroom, ''), nullif(name, '')) from profiles where user_id = %s", (r[0],)).fetchone()
    return {"shop": str(r[0]), "owner": False, "name": n[0] if n else None}


def team(cx, owner: str) -> list[dict]:
    rows = cx.execute("""select t.email, t.member_id is not null, coalesce(p.name, '') from team_members t
                         left join profiles p on p.user_id = t.member_id where t.owner_id = %s order by t.added_at""", (owner,)).fetchall()
    return [{"email": e, "joined": j, "name": n} for e, j, n in rows]


def team_add(cx, owner: str, owner_email: str | None, email: str) -> str:
    email = (email or "").strip().lower()
    if not _EMAIL.match(email):
        return "email"
    if owner_email and email == owner_email.lower():
        return "self"
    if cx.execute("select count(*) from team_members where owner_id = %s", (owner,)).fetchone()[0] >= TEAM_MAX:
        return "full"
    cx.execute("insert into team_members (owner_id, email) values (%s, %s) on conflict do nothing", (owner, email))
    return ""


def team_remove(cx, owner: str, email: str) -> bool:
    return cx.execute("delete from team_members where owner_id = %s and lower(email) = lower(%s)", (owner, (email or "").strip())).rowcount > 0


def listing(cx, uid: str, owner: bool = True) -> list[dict]:
    """Every car of this showroom, newest change first; photos left out (only the small cover) to keep it light."""
    ensure(cx)
    rows = cx.execute(f"select {_COLS} from {_FROM} where c.user_id = %s order by c.updated_at desc limit %s", (uid, LIMIT)).fetchall()
    return [_row(r, owner=owner) for r in rows]


def get(cx, uid: str, cid: int, owner: bool = True) -> dict | None:
    ensure(cx)
    r = cx.execute(f"select {_COLS}, c.photos from {_FROM} where c.user_id = %s and c.id = %s", (uid, cid)).fetchone()
    return _row(r[:-1], r[-1] or [], owner=owner) if r else None


def add(cx, uid: str, f: dict, by: str | None = None, owner: bool = True) -> dict | str:
    ensure(cx)
    n = cx.execute("select count(*) from my_cars where user_id = %s", (uid,)).fetchone()[0]
    if n >= LIMIT:
        return "full"
    f = dict(f, added_by=by or uid, edited_by=by or uid)
    cols = ["user_id"] + list(f)
    vals = [uid] + list(f.values())
    ph = ", ".join("%s::jsonb" if c in ("details", "photos") else "%s" for c in cols)
    r = cx.execute(f"insert into my_cars ({', '.join(cols)}) values ({ph}) returning id", vals).fetchone()
    return get(cx, uid, r[0], owner)


def update(cx, uid: str, cid: int, f: dict, by: str | None = None, owner: bool = True) -> dict | None:
    ensure(cx)
    if f:
        f = dict(f, edited_by=by or uid)
        sets = ", ".join(f"{c} = %s::jsonb" if c in ("details", "photos") else f"{c} = %s" for c in f)
        n = cx.execute(f"update my_cars set {sets}, updated_at = now() where user_id = %s and id = %s",
                       list(f.values()) + [uid, cid]).rowcount
        if not n:
            return None
    return get(cx, uid, cid, owner)


def remove(cx, uid: str, cid: int) -> bool:
    ensure(cx)
    return cx.execute("delete from my_cars where user_id = %s and id = %s", (uid, cid)).rowcount > 0
