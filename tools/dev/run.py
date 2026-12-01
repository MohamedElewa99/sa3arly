"""The whole site on this machine, with made-up data: Postgres (Docker), fake Supabase Auth, fake Gemini, the real
/api handlers and the vite dev server. Ctrl+C stops everything except the database container.
    python tools/dev/run.py            start (fills the database the first time)
    python tools/dev/run.py --seed     start with a fresh copy of the sample data
    python tools/dev/run.py --no-web   everything but vite (when it runs somewhere else)
    python tools/dev/run.py --stop     stop the database container"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import dev_env as E  # noqa: E402


def docker(*args, check=True, quiet=False):
    return subprocess.run(["docker", *args], check=check, text=True,
                          stdout=subprocess.PIPE if quiet else None, stderr=subprocess.PIPE if quiet else None)


def database():
    if not shutil.which("docker"):
        sys.exit("Docker is needed for the local database: install Docker Desktop and start it.")
    if docker("info", check=False, quiet=True).returncode:
        sys.exit("Docker isn't running: start Docker Desktop, then run this again.")
    state = docker("inspect", "-f", "{{.State.Running}}", E.PG_CONTAINER, check=False, quiet=True)
    if state.returncode:
        print("[dev] creating the database container", flush=True)
        docker("run", "-d", "--name", E.PG_CONTAINER, "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
               "-p", f"127.0.0.1:{E.PG_PORT}:5432", E.PG_IMAGE, quiet=True)
    elif state.stdout.strip() != "true":
        docker("start", E.PG_CONTAINER, quiet=True)
    import psycopg
    for _ in range(60):
        try:
            with psycopg.connect(E.DB_URL, connect_timeout=2) as cx:
                return cx.execute("select to_regclass('public.listings') is not null").fetchone()[0]
        except psycopg.OperationalError:
            time.sleep(1)
    sys.exit("the database didn't start: see `docker logs " + E.PG_CONTAINER + "`")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", action="store_true")
    ap.add_argument("--no-web", action="store_true")
    ap.add_argument("--stop", action="store_true")
    a = ap.parse_args()
    if a.stop:
        docker("stop", E.PG_CONTAINER, check=False)
        return
    filled = database()
    env = {**os.environ, **E.env()}
    if a.seed or not filled:
        subprocess.run([sys.executable, str(HERE / "seed.py")], check=True, env=env)
    procs = [
        subprocess.Popen([sys.executable, str(HERE / "fake_auth.py")], env=env),
        subprocess.Popen([sys.executable, str(HERE / "fake_gemini.py")], env=env),
        subprocess.Popen([sys.executable, str(ROOT / "tools" / "api_dev.py"), str(E.API_PORT)], env=env, cwd=ROOT),
    ]
    if not a.no_web:
        npm = shutil.which("npm") or sys.exit("npm not found: install Node.js")
        procs.append(subprocess.Popen([npm, "run", "dev", "--", "--port", str(E.WEB_PORT), "--strictPort"],
                                      env={**env, "API_PROXY": f"http://localhost:{E.API_PORT}"}, cwd=ROOT / "web"))
    print(f"\n[dev] site: http://localhost:{E.WEB_PORT}   sign in with the test accounts in tools/dev/dev_env.py\n", flush=True)
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        print("[dev] a server stopped; stopping the rest", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
