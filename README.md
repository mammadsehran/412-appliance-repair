# 412 Appliance Repair - Pittsburgh appliance repair website (Flask edition)

Fast, SEO-ready, server-rendered website with a secure admin panel, built for **PythonAnywhere** (WSGI).
Stack: Python 3.10+ / Flask 3 / SQLite / Jinja2. No third-party scripts, fonts or trackers.

* Deploy: see `DEPLOY-PythonAnywhere-AZ.md` (Azerbaijani, step by step).
* Local run: `pip install -r requirements.txt && cp .env.example .env` (set `APP_ENV=development`), then `flask --app wsgi run`.
* Tests: `python tests/smoke.py` (88 end-to-end checks: public site, SEO, forms, auth, 2FA, RBAC, CSRF, XSS, lockout).

## Layout
```
wsgi.py            WSGI entry point (PythonAnywhere imports `application`)
app/               config, db, security, seo, analytics, helpers, public + admin blueprints, content
templates/         Jinja2 templates (public, admin)
static/            css, js, img (brand logo, favicon, photos), favicon.ico, site.webmanifest
data/app.db        SQLite database (created on first start; back it up)
scripts/admin.py   owner recovery (reset password / 2FA, unlock)
tests/smoke.py     end-to-end checks
logo-draft/        approved logo set + generator (scripts/make_logo.py)
```

## Editing content
Services, areas and FAQs: `app/content.py`. Business facts and claims: `.env` and `app/config.py`. Styling: `static/css/`.
Real photos: `static/img/photos/` (`hero`, `about`, `work-1..6`, .jpg/.webp, ~1200x900). The "Recent work" gallery appears only when photos exist.

## Admin panel (`/admin`, or your `ADMIN_PATH`)
Repair requests, Analytics, Reviews, Users, Roles & access, Activity, My account.

## Security design
- scrypt password hashing (N=32768, per-user salt), 12+ char policy, dummy hash for unknown users (no timing enumeration).
- Mandatory TOTP 2FA with replay protection; session rotation; 30 min idle / 12 h absolute timeout; cookie `HttpOnly`, `SameSite=Strict`, `__Host-` + `Secure` in production; sessions stored hashed.
- Account lockout with back-off; rate limits stored in SQLite so they hold across PythonAnywhere worker processes.
- CSRF tokens + `Origin`/`Sec-Fetch-Site` checks; honeypot and minimum fill time on public forms.
- Strict CSP (no inline JS/CSS), HSTS, frame-ancestors none, nosniff, Permissions-Policy; admin is no-store + noindex.
- Parameterised SQL, auto-escaped templates (stored XSS tested), CSV formula-injection guard, 20 KB request limit.
- RBAC on every route; no privilege escalation; Owner role immutable; last Owner protected; full audit log.
- Analytics: no IPs, no cookies, daily-rotating anonymous visitor hash, honors DNT/GPC.

## SEO (built in)
Unique title/description/canonical per page, Open Graph, `LocalBusiness` + `Service` + `FAQPage` + `BreadcrumbList` JSON-LD,
`sitemap.xml`, `robots.txt`. `aggregateRating` is emitted only when real approved reviews exist.
You still need: Google Business Profile, Google Search Console + sitemap, real reviews.
