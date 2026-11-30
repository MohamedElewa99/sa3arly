"""Database lockdown. The app's public (anon) key is, by design, visible to every visitor, and Supabase serves every table
of the `public` schema over its REST API to that key unless row level security is on. Our data is read and written only by
the server (/api functions and the scraper, which connect as the owner and are not bound by RLS), so every table gets RLS
with no policies and the public roles lose their grants: nobody can read users' data or plant fake ads to bend the prices.
Same as db/migrations/007_lockdown.sql."""

LOCKDOWN = """-- Every table of ours: row level security on, no policies, and nothing granted to the public API roles.
do $$
declare t record; r text;
begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table public.%I enable row level security', t.tablename);
  end loop;
  foreach r in array array['anon', 'authenticated'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('revoke all on all tables in schema public from %I', r);
      execute format('revoke all on all sequences in schema public from %I', r);
      execute format('revoke all on all functions in schema public from %I', r);
      execute format('alter default privileges in schema public revoke all on tables from %I', r);
      execute format('alter default privileges in schema public revoke all on sequences from %I', r);
      execute format('alter default privileges in schema public revoke all on functions from %I', r);
    end if;
  end loop;
end $$;
"""


# Least privilege: each side of the system gets its own database role with only what it needs.
#   sa3_api     - the website's /api functions: read the market data, read and write the users' own tables. No DDL.
#   sa3_scraper - the scraper and the nightly training: read and write the market data. Cannot see any user table.
# The owner (postgres) is then used only by the lockdown job itself. Roles are created without a password or login;
# the owner turns login on when he gives each one its password. Until then the site connects as the owner and steps
# down into sa3_api at the start of every request (SET LOCAL ROLE), so its queries run with sa3_api's rights only.
# Same as db/migrations/008_roles.sql.
USER_TABLES = ("profiles", "saved_quotes", "my_cars", "phone_logins", "vision_uses", "visits", "seen_users", "team_members", "push_subs")
READ_ONLY = ("admins",)            # the site may check who is an admin, never make one

ROLES = """do $$
declare t record; r text; mine boolean;
begin
  foreach r in array array['sa3_api', 'sa3_scraper'] loop
    if not exists (select 1 from pg_roles where rolname = r) then
      execute format('create role %I nologin noinherit', r);
    end if;
    execute format('revoke all on all tables in schema public from %I', r);
    execute format('revoke all on all sequences in schema public from %I', r);
    execute format('revoke all on all functions in schema public from %I', r);
    execute format('revoke create on schema public from %I', r);
    execute format('grant usage on schema public to %I', r);
    -- the owner's connection may step down into the role (SET ROLE), without inheriting anything from it
    if current_setting('server_version_num')::int >= 160000 then
      execute format('grant %I to %I with set true, inherit false', r, current_user);
    elsif not pg_has_role(current_user, r, 'MEMBER') then
      execute format('grant %I to %I', r, current_user);
    end if;
  end loop;
  for t in select tablename from pg_tables where schemaname = 'public' loop
    mine := t.tablename = any (array['profiles', 'saved_quotes', 'my_cars', 'phone_logins', 'vision_uses', 'visits', 'seen_users', 'team_members', 'push_subs']);
    execute format('drop policy if exists sa3_api on public.%I', t.tablename);
    execute format('drop policy if exists sa3_scraper on public.%I', t.tablename);
    if t.tablename = 'push_keys' then
      null;                                   -- the signing key: no working role may read it
    elsif t.tablename in ('admins', 'app_config') then
      execute format('grant select on public.%I to sa3_api', t.tablename);
      execute format('create policy sa3_api on public.%I for select to sa3_api using (true)', t.tablename);
    elsif mine then
      execute format('grant select, insert, update, delete on public.%I to sa3_api', t.tablename);
      execute format('create policy sa3_api on public.%I for all to sa3_api using (true) with check (true)', t.tablename);
    else
      execute format('grant select on public.%I to sa3_api', t.tablename);
      execute format('create policy sa3_api on public.%I for select to sa3_api using (true)', t.tablename);
      execute format('grant select, insert, update, delete on public.%I to sa3_scraper', t.tablename);
      execute format('create policy sa3_scraper on public.%I for all to sa3_scraper using (true) with check (true)', t.tablename);
    end if;
  end loop;
  -- serial ids: each role only for the tables it may insert into
  for t in select s.relname as seq, c.relname as tab from pg_class s join pg_depend d on d.objid = s.oid and d.deptype in ('a', 'i')
           join pg_class c on c.oid = d.refobjid join pg_namespace n on n.oid = s.relnamespace
           where s.relkind = 'S' and n.nspname = 'public' loop
    mine := t.tab = any (array['profiles', 'saved_quotes', 'my_cars', 'phone_logins', 'vision_uses', 'visits', 'seen_users', 'team_members', 'push_subs']);
    execute format('grant usage, select on sequence public.%I to %I', t.seq, case when mine then 'sa3_api' else 'sa3_scraper' end);
  end loop;
end $$;
"""


def ddl(cx, sql: str) -> None:
    """Create-if-missing statements. Under a least-privilege role they are not allowed and not needed: the owner's
    lockdown job has already made every table."""
    import psycopg
    try:
        with cx.transaction():          # a savepoint inside a request's transaction, so a refusal does not abort it
            cx.execute(sql)
    except psycopg.errors.InsufficientPrivilege:
        pass


def migrate(cx) -> None:
    """Every table the app needs, made by the owner so the working roles never need to create anything."""
    from . import garage, ml, phone_login, profile, saved, usage
    from . import push
    for sql in (push.MIGRATION, usage.MIGRATION, profile.MIGRATION, profile.ROLE_MIGRATION, saved.MIGRATION, garage.MIGRATION, phone_login.MIGRATION, ml.MIGRATION,
                "create table if not exists vision_uses (user_id uuid not null, at timestamptz not null default now())"):
        cx.execute(sql)


# Who may open the admin page: salted SHA-256 of the account's email, so no address sits in this public repo.
# The owner's lockdown job matches them against Supabase's own accounts table; the site can only read the result.
ADMIN_HASHES = ("9b8a3368128c84c294bdf98298d1c74ecf0138f7616dadb25203ff1ee8c71c56",)


def roles(cx) -> None:
    cx.execute(ROLES)
    if cx.execute("select to_regclass('auth.users')").fetchone()[0]:
        cx.execute("""insert into admins (user_id) select id from auth.users
                      where encode(sha256(convert_to('sa3arly-admin:' || lower(email), 'UTF8')), 'hex') = any(%s)
                      on conflict do nothing""", (list(ADMIN_HASHES),))
        cx.execute("""insert into seen_users (user_id, email, first_seen, last_seen)
                      select id, email, created_at, coalesce(last_sign_in_at, created_at) from auth.users
                      on conflict (user_id) do update set email = coalesce(seen_users.email, excluded.email),
                        first_seen = least(seen_users.first_seen, excluded.first_seen),
                        last_seen = greatest(seen_users.last_seen, excluded.last_seen)""")


def lockdown(cx) -> int:
    """Apply it; returns how many public tables are still without RLS (0 is the only good answer)."""
    cx.execute(LOCKDOWN)
    return cx.execute("select count(*) from pg_tables where schemaname = 'public' and not rowsecurity").fetchone()[0]


def rolecheck(cx) -> bool:
    """Live check that the site's role can do its job on every users' table. Prints only table names and results
    (the logs of this public repo are public), and rolls every change back."""
    import psycopg
    import uuid
    ok = True
    users = cx.execute("select count(*) from auth.users").fetchone()[0] if cx.execute("select to_regclass('auth.users')").fetchone()[0] else -1
    named = cx.execute("select count(name), count(role), count(*) from profiles").fetchone()
    print(f"[rolecheck] accounts {users}; profiles rows {named[2]}, with a name {named[0]}, with a role {named[1]}")
    uid = cx.execute("select id from auth.users limit 1").fetchone()[0] if users > 0 else uuid.uuid4()
    tests = {
        "profiles": ["insert into profiles (user_id, name) values (%(u)s, 'x') on conflict (user_id) do update set name = profiles.name",
                     "update profiles set name = name where user_id = %(u)s", "select * from profiles where user_id = %(u)s"],
        "saved_quotes": ["select * from saved_quotes where user_id = %(u)s"],
        "my_cars": ["select * from my_cars where user_id = %(u)s"],
        "vision_uses": ["insert into vision_uses (user_id) values (%(u)s)", "delete from vision_uses where user_id = %(u)s and at > now() - interval '1 minute'"],
        "visits": ["insert into visits (sid, device) values (gen_random_uuid(), gen_random_uuid())", "update visits set screens = screens where false"],
        "seen_users": ["insert into seen_users (user_id) values (gen_random_uuid())", "select count(*) from seen_users"],
        "admins (read)": ["select count(*) from admins"],
    }
    for table, sqls in tests.items():
        try:
            with cx.transaction(force_rollback=True):
                cx.execute("set local role sa3_api")
                for q in sqls:
                    cx.execute(q, {"u": uid})
            print(f"[rolecheck] {table}: ok")
        except psycopg.Error as e:
            ok = False
            print(f"[rolecheck] {table}: FAILED {type(e).__name__}")
    try:
        with cx.transaction(force_rollback=True):
            cx.execute("set local role sa3_api")
            cx.execute("insert into admins values (gen_random_uuid())")
        ok = False
        print("[rolecheck] admins (write): ALLOWED, should be refused")
    except psycopg.errors.InsufficientPrivilege:
        print("[rolecheck] admins (write): refused, ok")
    try:
        with cx.transaction(force_rollback=True):
            cx.execute("set local role sa3_api")
            cx.execute("select count(*) from push_keys")
        ok = False
        print("[rolecheck] push_keys: READABLE by the site, should be closed")
    except psycopg.errors.InsufficientPrivilege:
        print("[rolecheck] push_keys: closed to the site, ok")
    ok = site_check(cx) and ok
    return ok


SITE = "https://sa3arly-6c4z.vercel.app"


def site_check(cx) -> bool:
    """The live site end to end: a visit reaches the database, and the admin report refuses a stranger."""
    import json
    import urllib.error
    import urllib.request
    import uuid
    sid, dev = str(uuid.uuid4()), str(uuid.uuid4())
    ok = True
    try:
        req = urllib.request.Request(SITE + "/api/track", data=json.dumps({"sid": sid, "dev": dev, "ev": "start"}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as r:
            code = r.status
        row = cx.execute("select count(*) from visits where sid = %s", (sid,)).fetchone()[0]
        cx.execute("delete from visits where sid = %s", (sid,))
        print(f"[rolecheck] live /api/track: {code}, visit stored: {bool(row)}")
        ok = code == 204 and row == 1
    except Exception as e:
        ok = False
        print(f"[rolecheck] live /api/track: FAILED {type(e).__name__}")
    try:
        urllib.request.urlopen(SITE + "/api/track", timeout=20)
        print("[rolecheck] live admin report without sign-in: OPEN, should be 401")
        ok = False
    except urllib.error.HTTPError as e:
        print(f"[rolecheck] live admin report without sign-in: {e.code}")
        ok = ok and e.code == 401
    return ok
