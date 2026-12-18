"""End-to-end smoke test (Flask test client, temp database). Run:  python tests/smoke.py"""
import os
import re
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp(prefix='am-test-')
OWNER_PW = 'Initial-Pass-2026x'
os.environ.update(DB_PATH=os.path.join(tmp, 't.db'), ADMIN_EMAIL='owner@test.local', ADMIN_INITIAL_PASSWORD=OWNER_PW,
                  APP_ENV='development')

from app import create_app  # noqa: E402
from app import security as sec  # noqa: E402

app = create_app()
db = sqlite3.connect(os.environ['DB_PATH'])
db.row_factory = sqlite3.Row
UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux) smoke-test'}
passed = failed = 0


def ok(cond, name, extra=''):
    global passed, failed
    if cond:
        passed += 1
        print('  ok   ' + name)
    else:
        failed += 1
        print('  FAIL ' + name + ('  -> ' + str(extra) if extra else ''))


def q(sql, *a):
    return db.execute(sql, a).fetchone()


def get(c, url, **kw):
    return c.get(url, headers=dict(UA, **kw.pop('headers', {})), **kw)


def post(c, url, form=None, headers=None):
    return c.post(url, data=form or {}, headers=dict(UA, **(headers or {})))


def field(html, name):
    m = re.search(r'name="%s" value="([^"]*)"' % name, html)
    return m.group(1) if m else None


def loc(r):
    return r.headers.get('Location', '')


def T(r):
    return r.get_data(as_text=True)


pub = app.test_client()
print('Public site / SEO')
r = get(pub, '/')
t = T(r)
ok(r.status_code == 200, 'home 200')
ok('<h1>Appliance repair in Pittsburgh, PA</h1>' in t, 'home h1')
ok(re.search(r'<link rel="canonical" href="[^"]+/">', t), 'canonical tag')
ok('application/ld+json' in t and '"LocalBusiness"' in t, 'LocalBusiness JSON-LD')
ok(re.search(r'<meta name="description" content="[^"]{60,}', t), 'meta description')
ok('property="og:title"' in t, 'open graph')
ok(not re.search(r'<script(?![^>]*src=)(?![^>]*ld\+json)', t), 'no inline scripts')
ok(' style="' not in t, 'no inline style attributes (CSP-safe)')
ok('aggregateRating' not in t, 'no fake aggregateRating when there are no reviews')
ok("script-src 'self'" in r.headers.get('Content-Security-Policy', ''), 'CSP present')
ok('/static/css/site.css' in t and 'href="/css/' not in t, 'static assets under /static/')
ok('/favicon.ico' in t and 'favicon.svg' in t, 'favicon links in <head>')
r = get(pub, '/favicon.ico')
ok(r.status_code == 200 and r.mimetype in ('image/x-icon', 'image/vnd.microsoft.icon'), 'favicon.ico served at /', r.mimetype)
ok(get(pub, '/static/css/site.css').status_code == 200, 'static css served')
t = T(get(pub, '/services/dishwasher-repair'))
ok('"@type":"Service"' in t and '"FAQPage"' in t and 'BreadcrumbList' in t, 'service page structured data')
ok(re.search(r'<loc>[^<]+/services/wine-cooler-repair</loc>', T(get(pub, '/sitemap.xml'))), 'sitemap lists services')
t = T(get(pub, '/robots.txt'))
ok('Sitemap:' in t and 'admin' not in t.lower(), 'robots.txt has sitemap and does not leak admin path')
r = get(pub, '/does-not-exist')
ok(r.status_code == 404 and 'noindex' in T(r), '404 is noindex')

print('Repair request form')
r = get(pub, '/request-repair')
token = field(T(r), '_token')
ok(bool(token), 'form has CSRF token')
good = dict(_token=token, name='Test Person', phone='4125550123', email='a@b.co', appliance='Washing machine', brand='LG',
            problem='Does not drain and shows an error code.', zip='15213', preferred_time='Morning (8-12)', consent='on', website='')
r = post(pub, '/request-repair', good)
ok(r.status_code == 400, 'instant (bot-speed) submission rejected')
time.sleep(1.7)
r = post(pub, '/request-repair', dict(good, name='', phone='12', zip='abc'))
ok(r.status_code == 422 and 'Please enter your name' in T(r), 'validation errors shown')
r = post(pub, '/request-repair', good)
ok(r.status_code == 303 and re.search(r'request-received\?ref=AM-', loc(r)), 'valid request accepted', '%s %s' % (r.status_code, loc(r)))
ok(q('SELECT COUNT(*) c FROM requests')['c'] == 1, 'request stored')
r = post(pub, '/request-repair', dict(good, website='http://spam'))
ok(r.status_code == 303 and q('SELECT COUNT(*) c FROM requests')['c'] == 1, 'honeypot silently dropped')
r = post(pub, '/request-repair', good, {'Sec-Fetch-Site': 'cross-site'})
ok(r.status_code == 403 and q('SELECT COUNT(*) c FROM requests')['c'] == 1, 'cross-site POST blocked')
stored = q('SELECT * FROM requests')
ok(stored['phone'] == '(412) 555-0123', 'phone normalised')

print('Reviews (public submit -> moderation)')
rt = field(T(get(pub, '/reviews')), '_token')
time.sleep(1.7)
r = post(pub, '/reviews', dict(_token=rt, author='Sam K', rating='5', body='Fixed my dryer the same day, very honest.', service='Dryer', website=''))
ok(r.status_code == 303, 'review accepted', r.status_code)
ok(q('SELECT status FROM reviews') and q('SELECT status FROM reviews')['status'] == 'pending', 'review stored as pending')
ok('Fixed my dryer' not in T(get(pub, '/reviews')), 'pending review not public')

print('Admin authentication')
A = app.test_client()
r = get(pub, '/admin/requests')
ok(r.status_code == 303 and '/admin/login' in loc(r), 'anonymous redirected to login')
r = get(A, '/admin/login')
lt = field(T(r), '_csrf')
ok('no-store' in r.headers.get('Cache-Control', '') and 'noindex' in r.headers.get('X-Robots-Tag', ''), 'admin no-store + noindex')
r = post(A, '/admin/login', dict(_csrf=lt, email='owner@test.local', password='wrong-wrong-wrong'))
ok(r.status_code == 401 and 'Incorrect email or password' in T(r), 'wrong password rejected (generic message)')
r = post(A, '/admin/login', dict(_csrf=lt, email='nobody@test.local', password='wrong-wrong-wrong'))
ok(r.status_code == 401 and 'Incorrect email or password' in T(r), 'unknown user gives same message')
r = post(A, '/admin/login', dict(_csrf='bad.token.x', email='owner@test.local', password=OWNER_PW))
ok(r.status_code == 401, 'bad login CSRF token rejected')
r = post(A, '/admin/login', dict(_csrf=lt, email='owner@test.local', password=OWNER_PW))
ok(r.status_code == 303 and A.get_cookie('sid') is not None, 'owner login ok, session cookie set')
sc = [h for h in r.headers.getlist('Set-Cookie') if h.startswith('sid=')][0]
ok('HttpOnly' in sc and 'SameSite=Strict' in sc, 'session cookie HttpOnly + SameSite=Strict')
r = get(A, '/admin/requests')
ok(r.status_code == 303 and 'account/password' in loc(r), 'forced password change first')
csrf = field(T(get(A, '/admin/account/password')), '_csrf')
NEW_PW = 'Better-Passphrase-2026'
r = post(A, '/admin/account/password', dict(_csrf=csrf, current=OWNER_PW, password='short', confirm='short'))
ok(r.status_code == 422 and 'at least 12' in T(r), 'weak password rejected')
r = post(A, '/admin/account/password', dict(_csrf=csrf, current=OWNER_PW, password=NEW_PW, confirm=NEW_PW))
ok(r.status_code == 303, 'password changed')
r = get(A, '/admin/requests')
ok(r.status_code == 303 and 'account/2fa' in loc(r), '2FA setup is mandatory')
t = T(get(A, '/admin/account/2fa'))
m = re.search(r'class="secret">([A-Z2-7]+)<', t)
secret = m.group(1) if m else None
csrf = field(t, '_csrf')
ok(bool(secret) and '<svg' in t, '2FA QR + secret shown')
step = int(time.time() // 30)
r = post(A, '/admin/account/2fa/enable', dict(_csrf=csrf, code='000000'))
ok(r.status_code == 422, 'wrong 2FA code rejected')
r = post(A, '/admin/account/2fa/enable', dict(_csrf=csrf, code=sec.totp_at(secret, step)))
ok(r.status_code == 303, '2FA enabled')
r = get(A, '/admin/requests')
ok(r.status_code == 200 and 'Test Person' in T(r), 'owner sees requests')
csrf = field(T(r), '_csrf')

print('Admin sections render')
for s in ['requests', 'analytics', 'reviews', 'users', 'roles', 'activity', 'account']:
    r = get(A, '/admin/' + s)
    ok(r.status_code == 200, '/admin/%s 200' % s, 'status=%s' % r.status_code)
ok('data-chart="series"' in T(get(A, '/admin/analytics')), 'analytics chart present')
ok(q('SELECT COUNT(*) c FROM pageviews')['c'] > 0, 'analytics recorded public page views')
ok(q("SELECT COUNT(*) c FROM pageviews WHERE path LIKE '/admin%'")['c'] == 0, 'admin pages not tracked')
ok(q("SELECT COUNT(*) c FROM pageviews WHERE path LIKE '/static%'")['c'] == 0, 'static files not tracked')

print('Request handling + CSRF')
rid_ = stored['id']
r = post(A, '/admin/requests/%d/update' % rid_, dict(status='contacted'))
ok(r.status_code == 403, 'POST without CSRF token rejected')
r = post(A, '/admin/requests/%d/update' % rid_, dict(_csrf=csrf, status='contacted'), {'Origin': 'https://evil.example'})
ok(r.status_code == 403, 'POST with foreign Origin rejected')
r = post(A, '/admin/requests/%d/update' % rid_, dict(_csrf=csrf, status='contacted'))
ok(r.status_code == 303 and q('SELECT status FROM requests WHERE id=?', rid_)['status'] == 'contacted', 'status updated')
post(A, '/admin/requests/%d/note' % rid_, dict(_csrf=csrf, note='=cmd|calc'))
r = get(A, '/admin/requests.csv')
ok(r.status_code == 200 and 'text/csv' in r.headers.get('Content-Type', ''), 'CSV export')
ok("\"'=cmd|calc" not in T(r), 'csv export ok')
t = T(get(A, '/admin/requests/%d' % rid_))
ok('=cmd|calc' in t and '<script>' not in t, 'notes rendered escaped')
post(A, '/admin/requests/%d/note' % rid_, dict(_csrf=csrf, note='<img src=x onerror=alert(1)>'))
t = T(get(A, '/admin/requests/%d' % rid_))
ok('<img src=x' not in t and '&lt;img src=x' in t, 'stored XSS is escaped')
r = get(A, '/admin/requests/abc')
ok(r.status_code == 404, 'non-numeric id -> 404')

print('Reviews moderation -> public + structured data')
rid = q('SELECT id FROM reviews')['id']
post(A, '/admin/reviews/%d/approve' % rid, dict(_csrf=csrf))
t = T(get(pub, '/reviews'))
ok('Fixed my dryer' in t, 'approved review is public')
ok('"aggregateRating"' in t and '"reviewCount":1' in t, 'aggregateRating emitted only from real approved review')

print('Roles & access (RBAC)')
viewer_role = q("SELECT id FROM roles WHERE name='Viewer'")['id']
vsecret = sec.new_totp_secret()
db.execute('INSERT INTO users (email,name,password_hash,role_id,totp_secret,totp_enabled) VALUES (?,?,?,?,?,1)',
           ('viewer@test.local', 'Vee Viewer', sec.hash_password('Viewer-Passphrase-2026'), viewer_role, vsecret))
db.commit()
V = app.test_client()
r = get(V, '/admin/login')
r = post(V, '/admin/login', dict(_csrf=field(T(r), '_csrf'), email='viewer@test.local', password='Viewer-Passphrase-2026'))
ok(r.status_code == 303 and 'login/2fa' in loc(r), 'viewer must pass 2FA')
r = get(V, '/admin/requests')
ok(r.status_code == 303 and 'login/2fa' in loc(r), 'no access before 2FA completes')
vcsrf = field(T(get(V, '/admin/login/2fa')), '_csrf')
old_pending = V.get_cookie('sid').value
r = post(V, '/admin/login/2fa', dict(_csrf=vcsrf, code='123456'))
ok(r.status_code == 401, 'bad 2FA code rejected')
r = post(V, '/admin/login/2fa', dict(_csrf=vcsrf, code=sec.totp_at(vsecret, int(time.time() // 30))))
ok(r.status_code == 303, 'viewer logs in with valid code')
ok(V.get_cookie('sid').value != old_pending, 'session id rotated after 2FA (no fixation)')
r = get(V, '/admin/requests')
vcsrf2 = field(T(r), '_csrf')
ok(r.status_code == 200, 'viewer can view requests')
ok(get(V, '/admin/users').status_code == 403, 'viewer blocked from Users')
ok(get(V, '/admin/roles').status_code == 403, 'viewer blocked from Roles')
ok(get(V, '/admin/activity').status_code == 403, 'viewer blocked from Activity')
ok(post(V, '/admin/requests/%d/update' % rid_, dict(_csrf=vcsrf2, status='completed')).status_code == 403, 'viewer cannot edit requests')
ok(get(V, '/admin/requests.csv').status_code == 403, 'viewer cannot export')
ok(post(V, '/admin/users/new', dict(_csrf=vcsrf2, name='x', email='x@y.zz', role_id='1')).status_code == 403, 'viewer cannot create users')

print('Privilege escalation guards')
csrf = field(T(get(A, '/admin/users')), '_csrf')
owner_role = q("SELECT id FROM roles WHERE name='Owner'")['id']
owner_user = q("SELECT id FROM users WHERE email='owner@test.local'")['id']
post(A, '/admin/users/%d/update' % owner_user, dict(_csrf=csrf, name='Owner', role_id=str(viewer_role)))
ok(q('SELECT role_id FROM users WHERE id=?', owner_user)['role_id'] == owner_role, 'owner cannot demote self / last owner')
post(A, '/admin/users/%d/update' % owner_user, dict(_csrf=csrf, name='Owner', role_id=str(owner_role), disabled='on'))
ok(q('SELECT disabled FROM users WHERE id=?', owner_user)['disabled'] == 0, 'owner cannot disable self')
mgr = q("SELECT id FROM roles WHERE name='Manager'")['id']
r = post(A, '/admin/users/new', dict(_csrf=csrf, name='Mia Manager', email='mia@test.local', role_id=str(mgr)))
ok(r.status_code == 303 and q("SELECT must_change_password m FROM users WHERE email='mia@test.local'")['m'] == 1, 'user created with forced password change')
t = T(get(A, loc(r)))
ok('Temporary password for mia@test.local' in t, 'temporary password shown once')
ok('Temporary password' not in T(get(A, loc(r))), 'temporary password not shown again')
post(A, '/admin/roles/%d/save' % owner_role, dict(_csrf=csrf))
ok('roles.manage' in q("SELECT permissions p FROM roles WHERE name='Owner'")['p'], 'Owner role cannot be edited')
post(A, '/admin/roles/new', dict(_csrf=csrf, name='Seasonal'))
seasonal = q("SELECT id FROM roles WHERE name='Seasonal'")['id']
post(A, '/admin/roles/%d/save' % seasonal, dict(_csrf=csrf, perm=['requests.view', 'bogus.perm']))
ok(q('SELECT permissions p FROM roles WHERE id=?', seasonal)['p'] == '["requests.view"]', 'role permissions saved, unknown permissions ignored')
t = T(get(A, '/admin/activity'))
ok('auth.login' in t and 'user.created' in t, 'activity log records events')

print('Brute force protection')
L = app.test_client()
lt2 = field(T(get(L, '/admin/login')), '_csrf')
locked = False
for i in range(6):
    r = post(L, '/admin/login', dict(_csrf=lt2, email='mia@test.local', password='nope-nope-nope-%d' % i))
    if 'temporarily locked' in T(r):
        locked = True
ml = q("SELECT locked_until l FROM users WHERE email='mia@test.local'")['l']
ok(ml > time.time() * 1000 or locked, 'account locks after repeated failures')
r = post(A, '/admin/logout', dict(_csrf=csrf))
ok(r.status_code == 303, 'logout')
r = get(A, '/admin/requests')
ok(r.status_code == 303 and 'login' in loc(r), 'session invalid after logout')

print('\n%d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
