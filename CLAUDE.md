# Sa3arly (سعرلي) — notes for Claude

Used-car pricing PWA + website for Egyptian car traders. Live: https://sa3arly-6c4z.vercel.app (Vercel project `sa3arly-6c4z`; the old project `sa3arly` always shows a failed check — ignore it). Pushing to `main` deploys.

## Working with the owner
- Reply in Egyptian Arabic, Arabic script (not Franco). Short and direct; say plainly what was tested and what was not.
- Change only what he asked. He is a perfectionist about look and feel: simple, smooth, lots of motion, never laggy.
- No placeholder/example text inside input fields.
- Test before you say "done": build, run the tests, look at screenshots of the change (mobile 390×844, dark).
- Commit messages: English, describe the user-visible change.

## Security rules (always)
- The repo and Actions logs are PUBLIC: never print emails, phone numbers, ad texts, tokens or keys in code, logs or commits.
- Never type, store or paste passwords, the DB password, API keys or the Supabase `service_role` key. The owner enters secrets himself in GitHub Secrets / Vercel env.
- Do not send the owner's email or users' data to outside services without his explicit OK.
- Least privilege: site requests run as role `sa3_api` (`SET LOCAL ROLE` in `sa3arly/http_shared.connect()`). New tables need grants in `sa3arly/secure.py` (ROLES / USER_TABLES) and RLS.

## Layout
- `design/sa3arly.dc.html` — the UI master (template with `{{holes}}`, `sc-if`, `sc-for`, one `class Component`, a big `renderVals`). **Edit this, never `web/src/App.jsx`/`app.css` (generated).**
- `web/src/main.jsx`, `auth.js` (all API + Supabase calls), `data.js`, `shell.css` — hand-written.
- `web/public/` — `sw.js` (offline + push), `splash.js` (night intro), `privacy.html`.
- `api/*.py` — Vercel Python functions. **Plan limit is 12 functions** (admin report lives inside `api/track.py`). Don't add a new file; add a query param to an existing one.
- `sa3arly/` — backend package: `garage.py` (عربياتي, team, ledger, sold), `vision.py` (Gemini: car, odo, inspect, ad, trade), `push.py`, `usage.py`, `secure.py`, `pricing.py`/`ml.py`, `scrapers/`, `__main__.py` (CLI jobs).
- `.github/workflows/` — `scrape.yml` (daily/weekly scrape + `lockdown`, dispatch with `inputs[job]`), `train.yml`, `notify.yml` (daily 6 pm Cairo reminder push).

## Build / test
```
cd web && npm run design && npx vite build      # design -> App.jsx, then bundle
python3 -m pytest -q tests                       # DB tests need TEST_DATABASE_URL (local Postgres), otherwise skipped
```
Local full stack used so far: a local Postgres, a fake Supabase auth server, `api` served locally with a fake Gemini, `vite preview`, Playwright (mobile viewport) with a session put in localStorage (`sb-…-auth-token`) and `sa3.tour=1`.

## Database changes (deploy order)
1. Put the DDL in the module's MIGRATION + grants in `secure.py`.
2. Push to a branch, run `scrape.yml` with `job=lockdown` on that branch (owner credentials create tables/grants/RLS).
3. When it is green, merge to `main`, then run `scrape.yml` with `job=rolecheck` (prints only ok/failed).
Workflows share concurrency group `scrape`: a newer dispatch cancels a pending one — wait for the queue.

## Features (what exists)
Pricing by photo/plate + market range, عربياتي (stock list: status متاحة/محجوزة/اتباعت with congrats popup + daily du'a, photos, condition report from photos, cost & expenses visible to owner only, profit/loss), team members by email (see everything except purchase cost), trade-in (بدل) message, AI dealer-style ad, monthly ledger (owner only), daily reminder push, admin usage report, first-run tutorial, password sign-up (buyer/showroom + showroom name + phone).

## Still waiting on the owner
- Rotate the Supabase DB password, then update `DATABASE_URL` in GitHub Secrets and Vercel; then run `rolecheck`.
- Check on his phone: a real AI ad text, a trade message, push on iPhone (installed to home screen), team flow with a second account.
- Optional: contact email for `privacy.html`; WhatsApp login (needs Meta WhatsApp Business + env vars he sets himself).
- Gemini key is on the free tier (shared quota). Paid tier ≈ under 1 US cent per use until end of 2026, about double after; set a budget cap first.
