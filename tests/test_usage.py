import uuid
import pytest  # noqa: E402

from tests.test_pricing import URL, db  # noqa: F401,E402  (the shared database fixture)

pytestmark = pytest.mark.skipif(not URL, reason="set TEST_DATABASE_URL to run")

from sa3arly import secure, usage


def test_visits_and_report(db):
    secure.migrate(db)
    db.execute("delete from visits; delete from seen_users; delete from admins")
    dev, sid, uid = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    v = usage.clean({"sid": sid, "dev": dev, "ev": "start", "screens": "3", "pwa": True, "mobile": "yes"})
    assert v == {"sid": sid, "dev": dev, "ev": "start", "screens": 3, "pwa": True, "mobile": False}
    assert usage.clean({"sid": "x", "dev": dev, "ev": "start"}) is None and usage.clean({"sid": sid, "dev": dev, "ev": "drop"}) is None
    assert usage.start(db, v, None, None)
    db.execute("update visits set started = now() - interval '90 seconds' where sid = %s", (sid,))
    usage.ping(db, dict(v, ev="ping", screens=7))
    usage.who(db, dict(v, ev="who"), uid, "a@b.co")
    r = usage.report(db)
    assert r["now"] == 1 and r["today"]["visitors"] == 1 and r["today"]["accounts"] == 1 and 85 <= r["today"]["avg_seconds"] <= 100
    assert r["recent"][0]["screens"] == 7 and r["recent"][0]["email"] == "a@b.co" and r["recent"][0]["pwa"] is True
    assert r["users"][0]["email"] == "a@b.co" and r["users"][0]["visits"] == 1 and len(r["days"]) == 14
    assert not usage.is_admin(db, uid)
    db.execute("insert into admins values (%s)", (uid,))
    assert usage.is_admin(db, uid) and not usage.is_admin(db, None)


def test_a_browser_cannot_flood_visits(db):
    secure.migrate(db)
    dev = str(uuid.uuid4())
    for _ in range(60):
        assert usage.start(db, usage.clean({"sid": str(uuid.uuid4()), "dev": dev, "ev": "start"}), None, None)
    assert not usage.start(db, usage.clean({"sid": str(uuid.uuid4()), "dev": dev, "ev": "start"}), None, None)


def test_site_role_reads_admins_but_cannot_add_one(db):
    import psycopg
    import pytest
    secure.migrate(db); secure.lockdown(db); secure.roles(db)
    with db.transaction(force_rollback=True):
        db.execute("set local role sa3_api")
        db.execute("select * from admins")
        db.execute("insert into visits (sid, device) values (gen_random_uuid(), gen_random_uuid())")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with db.transaction():
                db.execute("insert into admins values (gen_random_uuid())")


def test_push_subscriptions_and_the_closed_key(db):
    import psycopg
    import pytest
    from sa3arly import push
    secure.migrate(db); secure.lockdown(db); secure.roles(db)
    uid = str(uuid.uuid4())
    assert not push.save(db, uid, {"endpoint": "http://x", "keys": {"p256dh": "a", "auth": "b"}})
    assert push.save(db, uid, {"endpoint": "https://push.example/1", "keys": {"p256dh": "a", "auth": "b"}}) and push.subscribed(db, uid)
    pem = push.ensure_keys(db)
    assert pem.startswith("-----BEGIN PRIVATE KEY") and push.public_key(db) and push.ensure_keys(db) == pem
    assert "عربية" in push.today_line(db, uid) and "ج" not in push.today_line(db, uid).replace("جديد", "")
    with db.transaction(force_rollback=True):
        db.execute("set local role sa3_api")
        assert db.execute("select value from app_config where key = 'vapid_public'").fetchone()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with db.transaction():
                db.execute("select private_key from push_keys")
    push.drop(db, uid)
    assert not push.subscribed(db, uid)
