"""Fresh sample database for local testing (drops everything in the local container's public schema first).
Same tables, roles and row level security as production (the steps of the owner's `lockdown` job), then made-up data:
  - used ads for a few makes and models, two of them cheap enough to show as deals on the home page
  - zero prices of every kind: the agent's current price (with recent changes), an old agent price, a model priced
    from 0 km ads (BYD Song Plus) and one estimated from low-km ads (BYD Seal)
  - the owner's stock (available / reserved / sold) with photos, costs and a team member
No real ads, people, emails or phone numbers.
    python tools/dev/seed.py"""
import datetime as dt
import json
import random
import struct
import sys
import zlib
from base64 import b64encode
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import dev_env as E  # noqa: E402
import psycopg  # noqa: E402

from sa3arly.common import Listing, ZeroPrice  # noqa: E402
from sa3arly.secure import lockdown, migrate, roles  # noqa: E402
from sa3arly.store import PgStore  # noqa: E402

TODAY = dt.date.today()
rnd = random.Random(42)

# make, model, body, trims, used years, middle price of a 2022 car at 60,000 km
USED = [
    ("Toyota", "Corolla", "sedan", ["Standard", "Comfort", "Elite"], range(2018, 2024), 1_180_000),
    ("Hyundai", "Elantra", "sedan", ["Baseline", "Smart", "Top Line"], range(2018, 2024), 900_000),
    ("Kia", "Sportage", "suv", ["LX", "EX", "GT Line"], range(2019, 2024), 1_450_000),
    ("Nissan", "Sunny", "sedan", ["Baseline", "Super Saloon"], range(2017, 2023), 560_000),
    ("BYD", "F3", "sedan", ["GLX-i"], range(2016, 2022), 430_000),
]
CITIES = ["القاهرة", "الجيزة", "الإسكندرية", "القليوبية"]
WORDS = ["فبريكا بالكامل", "رش رفرف", "صيانات توكيل", "كاوتش جديد", "مالك أول", ""]


def price_of(mid: int, year: int, km: int) -> int:
    p = mid * 1.07 ** (year - 2022) * 0.992 ** ((km - 60_000) / 10_000) * rnd.uniform(0.95, 1.07)
    return int(round(p / 5000) * 5000)


def reset(cx):
    cx.execute("drop schema if exists public cascade")
    cx.execute("create schema public")
    cx.execute("grant usage on schema public to public")
    cx.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
    migrate(cx)


def market(store: PgStore):
    n = 0
    for mk, mo, body, trims, years, mid in USED:
        store.catalog_model(mk, mo, "hatla2ee")
        for y in years:
            for i in range(8):
                km = max(5_000, int((TODAY.year - y) * rnd.uniform(11_000, 19_000) / 1000) * 1000)
                n += 1
                store.listing(Listing(source="hatla2ee", source_id=f"dev{n}", url=f"https://example.test/ad/{n}",
                                      make_raw=mk, model_raw=mo, trim_raw=rnd.choice(trims), year=y, km=km,
                                      transmission="automatic", body_type=body, city=rnd.choice(CITIES),
                                      price_egp=price_of(mid, y, km), description=rnd.choice(WORDS), photo_count=8))
    # two deals: new today and well under the median of their model year
    for sid, mk, mo, trim, y, km, cut in (("deal1", "Kia", "Sportage", "EX", 2021, 78_000, 0.84),
                                          ("deal2", "Nissan", "Sunny", "Baseline", 2019, 96_000, 0.86)):
        mid = next(m for a, b, *_, m in USED if (a, b) == (mk, mo))
        store.listing(Listing(source="hatla2ee", source_id=sid, url=f"https://example.test/ad/{sid}", make_raw=mk,
                              model_raw=mo, trim_raw=trim, year=y, km=km, transmission="automatic", city="القاهرة",
                              price_egp=int(round(mid * 1.07 ** (y - 2022) * cut / 5000) * 5000), description="فبريكا بالكامل"))
    # BYD Song Plus: not sold by the agent, priced from 0 km ads; BYD Seal: only low-km ads, an estimate
    for i, p in enumerate([2_150_000, 2_190_000, 2_120_000, 2_175_000, 2_210_000, 2_160_000]):
        store.listing(Listing(source="hatla2ee", source_id=f"song{i}", url=f"https://example.test/ad/song{i}", make_raw="BYD",
                              model_raw="Song Plus", trim_raw="Flagship", year=TODAY.year, km=0, body_type="suv",
                              city=rnd.choice(CITIES), price_egp=p, description="زيرو كيلو"))
    for i, (km, p) in enumerate([(6_000, 2_640_000), (9_000, 2_590_000), (12_000, 2_560_000), (15_000, 2_520_000), (18_000, 2_490_000)]):
        store.listing(Listing(source="hatla2ee", source_id=f"seal{i}", url=f"https://example.test/ad/seal{i}", make_raw="BYD",
                              model_raw="Seal", trim_raw="Premium", year=TODAY.year - 1, km=km, body_type="sedan",
                              city=rnd.choice(CITIES), price_egp=p, description="استعمال خفيف"))
    store.flush()


def zero(store: PgStore):
    d = lambda days: (TODAY - dt.timedelta(days=days)).isoformat()          # noqa: E731
    y = TODAY.year
    for mk, mo in (("Toyota", "Corolla"), ("Hyundai", "Elantra"), ("Kia", "Sportage"), ("BYD", "Atto 3"), ("BYD", "F3"), ("Nissan", "Sunny")):
        store.catalog_model(mk, mo, "hatla2ee")
    rows = [
        # the agent's current prices, with their history; the latest change shows on the home page
        ("Toyota", "Corolla", "Standard", y, [(60, 1_260_000), (5, 1_290_000)]),
        ("Toyota", "Corolla", "Comfort", y, [(60, 1_350_000), (5, 1_380_000)]),
        ("Toyota", "Corolla", "Elite", y, [(60, 1_450_000), (3, 1_485_000)]),
        ("Hyundai", "Elantra", "Smart", y, [(40, 1_250_000), (6, 1_230_000)]),
        ("Hyundai", "Elantra", "Top Line", y, [(40, 1_390_000)]),
        ("Kia", "Sportage", "LX", y, [(20, 1_850_000)]),
        ("Kia", "Sportage", "GT Line", y, [(80, 2_190_000), (9, 2_150_000)]),
        ("BYD", "Atto 3", "Standard Range", y, [(10, 1_950_000)]),
        ("BYD", "Atto 3", "Extended Range", y, [(10, 2_150_000)]),
        # the agent stopped updating these: "last zero price was ..."
        ("BYD", "F3", "GLX-i", y - 3, [(900, 520_000), (700, 560_000)]),
        ("Nissan", "Sunny", "Baseline", y - 2, [(400, 720_000)]),
        ("Nissan", "Sunny", "Super Saloon", y - 2, [(400, 790_000)]),
    ]
    for mk, mo, trim, year, hist in rows:
        old = None
        for days, p in hist:
            store.zero(ZeroPrice(source="hatla2ee", make_raw=mk, full_name=f"{mk} {mo} A/T / {trim} {year}", model_year=year,
                                 price_egp=p, effective_on=d(days), old_price_egp=old, source_url="https://example.test/new-cars"))
            old = p
    store.flush()


# ---------------------------------------------------------------- made-up car photos (plain PNGs, no real cars)
def png(w: int, h: int, sky, body, seed: int) -> bytes:
    r = random.Random(seed)
    rows = []
    cx, top, bot = w // 2, int(h * 0.42), int(h * 0.72)
    wheels = [(int(w * 0.28), bot, int(h * 0.11)), (int(w * 0.72), bot, int(h * 0.11))]
    for y in range(h):
        k = y / h
        bg = tuple(int(sky[i] * (1 - k) + 40 * k) for i in range(3))
        line = bytearray()
        for x in range(w):
            c = bg
            if top <= y <= bot and int(w * 0.12) <= x <= int(w * 0.88):
                c = body
            elif int(h * 0.27) <= y < top and abs(x - cx) <= int(w * 0.22) - (top - y):
                c = tuple(min(255, v + 60) for v in body) if abs(x - cx) > 6 else body
            for wx, wy, rr in wheels:
                if (x - wx) ** 2 + (y - wy) ** 2 <= rr * rr:
                    c = (25, 25, 28) if (x - wx) ** 2 + (y - wy) ** 2 > (rr * 0.45) ** 2 else (150, 150, 155)
            line += bytes(c)
        rows.append(b"\x00" + bytes(line))
    r.random()
    chunk = lambda t, data: struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def data_url(b: bytes) -> str:
    return "data:image/png;base64," + b64encode(b).decode()


def garage(cx):
    o, s = E.OWNER["id"], E.STAFF["id"]
    cx.execute("insert into profiles (user_id, name, showroom, city, role) values (%s, %s, %s, 'القاهرة', 'dealer'), (%s, %s, null, 'القاهرة', 'dealer')",
               (o, E.OWNER["name"], E.OWNER["showroom"], s, E.STAFF["name"]))
    cx.execute("insert into team_members (owner_id, email, member_id) values (%s, %s, %s)", (o, E.STAFF["email"], s))
    now = dt.datetime.now(dt.timezone.utc)
    cars = [
        # make, model, year, trim, km, price, status, cost, expenses, colour, body colour, added by, days ago, notes
        ("Toyota", "Corolla", 2021, "Elite", 78_000, 1_150_000, "available", 1_020_000, 15_000, (150, 185, 225), (200, 200, 205), o, 12, "فبريكا بالكامل، صيانات توكيل"),
        ("Hyundai", "Elantra", 2020, "Smart", 95_000, 820_000, "reserved", 740_000, 8_000, (230, 190, 150), (25, 45, 90), o, 20, "رش باب خلفي"),
        ("Kia", "Sportage", 2022, "GT Line", 52_000, 1_590_000, "sold", 1_430_000, 20_000, (170, 210, 200), (140, 20, 25), s, 30, "مالك أول"),
        ("Nissan", "Sunny", 2019, "Baseline", 110_000, 470_000, "available", 400_000, 12_000, (210, 200, 230), (235, 235, 235), s, 4, ""),
    ]
    for i, (mk, mo, y, trim, km, price, st, cost, exp, sky, body, by, ago, notes) in enumerate(cars):
        shots = [data_url(png(480, 300, sky, body, i * 10 + j)) for j in range(3)]
        cover = data_url(png(160, 100, sky, body, i * 10))
        at = now - dt.timedelta(days=ago)
        sold = (now - dt.timedelta(days=2), 1_560_000) if st == "sold" else (None, None)
        cx.execute("""insert into my_cars (user_id, created_at, updated_at, make, model, year, trim, km, price, status, notes,
                                           details, cover, photos, cost, expenses, added_by, edited_by, sold_at, sold_price)
                      values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, '{}'::jsonb, %s, %s, %s, %s, %s, %s, %s, %s)""",
                   (o, at, at, mk, mo, y, trim, km, price, st, notes, cover, json.dumps(shots), cost, exp, by, by, *sold))


def main():
    with psycopg.connect(E.DB_URL, autocommit=True) as cx:
        reset(cx)
    store = PgStore(E.DB_URL)
    store._trims_ready()
    market(store)
    zero(store)
    # most ads are older; only the two deals and the BYD ads are new
    store.cx.execute("""update listings set first_seen = now() - make_interval(days => 5 + (id % 40)::int),
                                            last_seen = now() - make_interval(days => (id % 5)::int)
                        where source_id like 'dev%'""")
    store.close()
    with psycopg.connect(E.DB_URL, autocommit=True) as cx:
        garage(cx)
        left = lockdown(cx)
        roles(cx)
        counts = {t: cx.execute(f"select count(*) from {t}").fetchone()[0]
                  for t in ("listings", "zero_prices", "zero_price_changes", "my_cars", "team_members")}
    print(f"[seed] {counts}; tables without row level security: {left}")


if __name__ == "__main__":
    main()
