from pathlib import Path

import pytest

from sa3arly import garage
from tests.test_pricing import URL, db  # noqa: F401  (fixture)

PIC = "data:image/jpeg;base64,/9j/AAAA"
CAR = {"car": {"make": "Toyota", "model": "Corolla", "year": 2020, "trim": "Elite"}, "km": 80000}


def test_migration_file_matches_code():
    assert Path("db/migrations/004_my_cars.sql").read_text(encoding="utf-8") == garage.MIGRATION


def test_clean():
    f, _ = garage.clean({**CAR, "price": "950000", "notes": " فبريكا ", "photos": [PIC], "cover": PIC})
    assert f["price"] == 950000 and f["status"] == "available" and f["notes"] == "فبريكا" and f["trim"] == "Elite"
    assert garage.clean({**CAR, "status": "gone"})[1] == "status"
    assert garage.clean({**CAR, "price": 5})[1] == "price"
    assert garage.clean({**CAR, "photos": ["http://x"]})[1] == "photos"
    assert garage.clean({**CAR, "photos": [PIC] * 21})[1] == "photos"
    assert garage.clean({"km": 5})[1] == "car"
    f, _ = garage.clean({"status": "sold"}, partial=True)
    assert f == {"status": "sold"}                        # an edit touches only what was sent
    assert garage.clean({"price": None}, partial=True)[0] == {"price": None}


@pytest.mark.skipif(not URL, reason="set TEST_DATABASE_URL to run")
def test_add_list_edit_remove(db):  # noqa: F811
    cx = db
    a, b = "00000000-0000-0000-0000-00000000000a", "00000000-0000-0000-0000-00000000000b"
    f, _ = garage.clean({**CAR, "price": 950000, "photos": [PIC, PIC], "cover": PIC, "details": {"paint": ["كبوت"]}})
    item = garage.add(cx, a, f)
    assert item["price"] == 950000 and item["photos"] == [PIC, PIC] and item["details"] == {"paint": ["كبوت"]}
    lst = garage.listing(cx, a)
    assert [i["id"] for i in lst] == [item["id"]] and "photos" not in lst[0] and lst[0]["nPhotos"] == 2
    assert garage.listing(cx, b) == [] and garage.get(cx, b, item["id"]) is None      # private
    assert garage.update(cx, b, item["id"], {"status": "sold"}) is None
    up = garage.update(cx, a, item["id"], garage.clean({"status": "reserved", "price": 990000}, partial=True)[0])
    assert up["status"] == "reserved" and up["price"] == 990000 and "photos" not in up and up["nPhotos"] == 2   # light answer
    up = garage.update(cx, a, item["id"], garage.clean({"photos": [PIC]}, partial=True)[0])
    assert up["photos"] == [PIC] and garage.get(cx, a, item["id"])["photos"] == [PIC]
    assert not garage.remove(cx, b, item["id"])
    assert garage.remove(cx, a, item["id"]) and garage.listing(cx, a) == []


@pytest.mark.skipif(not URL, reason="set TEST_DATABASE_URL to run")
def test_team_sees_the_cars_but_not_the_buy_price(db):
    import uuid
    from sa3arly import secure
    secure.migrate(db)
    boss, worker, stranger = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    db.execute("insert into profiles (user_id, name, showroom) values (%s, 'طارق', 'معرض التجربة'), (%s, 'سيد', null)", (boss, worker))
    assert garage.team_add(db, boss, "boss@x.co", "Worker@X.co") == ""
    assert garage.team_add(db, boss, "boss@x.co", "boss@x.co") == "self" and garage.team_add(db, boss, None, "nope") == "email"
    sc = garage.scope(db, worker, "worker@x.co")                     # first sign-in claims the invitation
    assert sc == {"shop": boss, "owner": False, "name": "معرض التجربة"}
    assert garage.scope(db, worker, None)["shop"] == boss            # and keeps it
    assert garage.scope(db, stranger, "worker@x.co") == {"shop": stranger, "owner": True, "name": None}
    f, _ = garage.clean({"car": {"make": "Kia", "model": "Cerato", "year": 2020}, "km": 90000, "price": 950000, "cost": 820000, "expenses": 15000})
    item = garage.add(db, boss, f, boss, True)
    assert item["cost"] == 820000 and item["expenses"] == 15000 and item["addedBy"] == "طارق" and item["editedBy"] is None
    seen = garage.listing(db, boss, owner=False)[0]
    assert "cost" not in seen and "expenses" not in seen and seen["price"] == 950000
    changed = garage.update(db, boss, item["id"], {"km": 91000}, worker, False)
    assert changed["editedBy"] == "سيد" and "cost" not in changed
    assert [m["joined"] for m in garage.team(db, boss)] == [True]
    assert garage.team_remove(db, boss, "WORKER@x.co") and garage.scope(db, worker, "worker@x.co")["owner"] is True
    db.execute("delete from my_cars where user_id = %s", (boss,))
    db.execute("delete from profiles where user_id in (%s, %s)", (boss, worker))


@pytest.mark.skipif(not URL, reason="set TEST_DATABASE_URL to run")
def test_month_accounts(db):
    import datetime
    import uuid
    from sa3arly import secure
    secure.migrate(db)
    boss = str(uuid.uuid4())
    mk = lambda price, cost, exp=None: garage.add(db, boss, garage.clean({"car": {"make": "Kia", "model": "Rio", "year": 2019}, "km": 1, "price": price,
                                                                          "cost": cost, "expenses": exp})[0])["id"]
    a, b, c, d = mk(500000, 400000, 20000), mk(300000, 320000), mk(250000, None), mk(900000, 800000)
    for cid in (a, b, c):
        garage.update(db, boss, cid, {"status": "sold"})
    garage.update(db, boss, a, {"sold_price": 520000})                         # it went for more than asked
    assert garage.get(db, boss, a)["soldPrice"] == 520000
    assert garage.remove(db, boss, b) and garage.get(db, boss, b) is None      # hidden, still counted
    month = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=2))).strftime("%Y-%m")
    L = garage.ledger(db, boss, month)
    assert L["count"] == 3 and L["revenue"] == 520000 + 300000 + 250000
    assert L["profit"] == 100000 and L["loss"] == 20000 and L["net"] == 80000 and L["noCost"] == 1
    assert L["stock"] == {"count": 1, "value": 900000, "cost": 800000, "noCost": 0} and L["added"] == 4
    assert [x["deleted"] for x in L["sold"] if x["id"] == b] == [True]
    garage.update(db, boss, c, {"status": "available"})                        # back in stock: no longer a sale
    assert garage.ledger(db, boss, month)["count"] == 2 and garage.ledger(db, boss, "nope") == {}
    assert garage.remove(db, boss, d) and db.execute("select count(*) from my_cars where id = %s", (d,)).fetchone()[0] == 0
    db.execute("delete from my_cars where user_id = %s", (boss,))
