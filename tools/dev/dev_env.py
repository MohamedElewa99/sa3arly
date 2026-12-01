"""Settings shared by the local test stack (tools/dev). Everything here is made up and works only on this machine:
the Postgres container trusts local connections, and the two accounts exist only in the fake auth server."""

PG_CONTAINER = "sa3arly-dev-db"
PG_IMAGE = "postgres:16"
PG_PORT = 54329
DB_URL = f"postgresql://postgres@127.0.0.1:{PG_PORT}/postgres"

AUTH_PORT = 54321          # fake Supabase Auth
GEMINI_PORT = 54322        # fake Gemini
API_PORT = 8787            # tools/api_dev.py (the real /api handlers)
WEB_PORT = 5173            # vite dev server, proxies /api to API_PORT

ANON_KEY = "dev-anon-key"          # the fake auth server accepts any value; this one is just passed along
GEMINI_KEY = "dev-fake-key"        # only ever sent to the fake Gemini
JWT_SECRET = "sa3arly-local-dev"   # signs the fake auth server's tokens

# test accounts (example.test never receives mail). Same password for both, local only.
PASSWORD = "sa3arly-dev-123"
OWNER = {"id": "11111111-1111-4111-8111-111111111111", "email": "owner@sa3arly.test",
         "name": "صاحب المعرض (تجربة)", "showroom": "معرض التجربة"}
STAFF = {"id": "22222222-2222-4222-8222-222222222222", "email": "staff@sa3arly.test",
         "name": "موظف المعرض (تجربة)"}
USERS = [OWNER, STAFF]


def env() -> dict:
    """What the /api handlers need to talk to the local database and the two fakes."""
    return {
        "DATABASE_URL": DB_URL,
        "SUPABASE_URL": f"http://localhost:{AUTH_PORT}",
        "SUPABASE_ANON_KEY": ANON_KEY,
        "GEMINI_API_KEY": GEMINI_KEY,
        "GEMINI_BASE_URL": f"http://127.0.0.1:{GEMINI_PORT}/v1beta",   # not "localhost": on Windows it tries IPv6 first, +2 s a call
        "PYTHONUTF8": "1",
    }
