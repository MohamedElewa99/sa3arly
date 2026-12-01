"""Phone screenshots of the local site (run.py must be running), signed in as a test account, dark theme, 390x844.
Needs Playwright with Chromium (pip install playwright && python -m playwright install chromium).
    python tools/dev/shots.py OUT_DIR [--staff] [--light]
Writes home.png, garage.png, car.png, sold.png and zero-byd.png to OUT_DIR. The Corolla is marked sold for
sold.png and put back to available after; `run.py --seed` resets all the sample data anyway."""
import argparse
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dev_env as E  # noqa: E402

SITE = f"http://localhost:{E.WEB_PORT}"


def session(user: dict) -> dict:
    req = urllib.request.Request(f"http://localhost:{E.AUTH_PORT}/auth/v1/token?grant_type=password",
                                 data=json.dumps({"email": user["email"], "password": E.PASSWORD}).encode(),
                                 headers={"Content-Type": "application/json", "apikey": E.ANON_KEY})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


def open_page(p, user: dict, dark: bool):
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                        color_scheme="dark" if dark else "light", locale="ar-EG")
    s = session(user)
    # signed in, intro seen, tutorial done: the app opens straight on the home page
    ctx.add_init_script(f"""try {{
        localStorage.setItem('sb-localhost-auth-token', {json.dumps(json.dumps(s))});
        localStorage.setItem('sa3.seen', '1'); localStorage.setItem('sa3.tour', '1');
    }} catch (e) {{}}""")
    page = ctx.new_page()
    page.goto(SITE + "/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2500)
    return b, page


def settle(page, ms: int = 1200):
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(ms)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--staff", action="store_true")
    ap.add_argument("--light", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, page = open_page(p, E.STAFF if a.staff else E.OWNER, not a.light)
        page.screenshot(path=out / "home.png")
        page.get_by_role("button", name="عربياتي").first.click()
        settle(page)
        page.screenshot(path=out / "garage.png")
        page.get_by_text("Corolla", exact=False).first.click()
        settle(page)
        page.locator("img[src^='data:image']").last.wait_for(timeout=8000)     # the car's photos load after the sheet opens
        settle(page, 1500)
        page.screenshot(path=out / "car.png")
        page.get_by_role("radio", name="اتباعت").click()                       # the car's status, not the list's filter
        settle(page, 1800)
        page.screenshot(path=out / "sold.png")
        page.get_by_role("button", name="بعدين").last.click()                   # put the Corolla back as it was
        settle(page, 800)
        page.get_by_role("radio", name="متاحة").click()
        settle(page)
        b.close()
        b, page = open_page(p, E.OWNER, not a.light)
        page.get_by_role("button", name="سعر الزيرو").first.click()
        settle(page)
        page.get_by_text("Byd", exact=False).or_(page.get_by_text("BYD", exact=False)).or_(page.get_by_text("بي واي دي")).first.click()
        settle(page)
        page.screenshot(path=out / "zero-byd.png")
        b.close()
    print("[shots] saved in", out)


if __name__ == "__main__":
    main()
