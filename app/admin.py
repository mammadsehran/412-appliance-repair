import csv
import io
import json
import re
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import quote

from flask import Blueprint, Response, g, make_response, redirect, render_template, request

from . import config, content
from . import security as sec
from .db import get_db
from .permissions import ALL, PERMISSIONS

BASE = config.ADMIN_PATH
bp = Blueprint('admin', __name__, url_prefix=BASE)
STATUSES = ['new', 'contacted', 'scheduled', 'in_progress', 'completed', 'cancelled', 'spam']
STATUS_LABEL = {'new': 'New', 'contacted': 'Contacted', 'scheduled': 'Scheduled', 'in_progress': 'In progress',
                'completed': 'Completed', 'cancelled': 'Cancelled', 'spam': 'Spam'}
NAV = [
    {'key': 'requests', 'label': 'Repair requests', 'perm': 'requests.view'},
    {'key': 'analytics', 'label': 'Analytics', 'perm': 'analytics.view'},
    {'key': 'reviews', 'label': 'Reviews', 'perm': 'reviews.view'},
    {'key': 'users', 'label': 'Users', 'perm': 'users.view'},
    {'key': 'roles', 'label': 'Roles & access', 'perm': 'roles.manage'},
    {'key': 'activity', 'label': 'Activity', 'perm': 'activity.view'},
    {'key': 'account', 'label': 'My account', 'perm': None},
]
CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
EMAIL_RE = re.compile(r'^[^\s@]{1,64}@[^\s@]{1,255}\.[^\s@]{2,}$')
OPEN_ENDPOINTS = {'admin.login_get', 'admin.login_post', 'admin.twofa_get', 'admin.twofa_post', 'admin.logout'}


def clean(s, mx):
    return CTRL.sub('', '' if s is None else str(s)).strip()[:mx]


def to_int(v, d=0):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return d


def can(sess, perm):
    return bool(sess) and sess['stage'] == 'full' and perm in sess['permissions']


def actor():
    return {'id': g.sess['user_id'], 'email': g.sess['email']}


def flash(kind, text):
    sec.set_flash(g.sess, kind, text)


def to(path):
    return redirect(BASE + path, 303)


def render(view, _code=200, **data):
    sess = g.get('sess')
    db = get_db()
    ctx = dict(base=BASE, sess=sess, csrf=sess['csrf'] if sess else '', flash=sec.pop_flash(sess), STATUS_LABEL=STATUS_LABEL,
               STATUSES=STATUSES, nav=[n for n in NAV if not n['perm'] or can(sess, n['perm'])] if sess else [],
               active='', can=lambda p: can(sess, p),
               newCount=db.val("SELECT COUNT(*) FROM requests WHERE status='new'") if sess and can(sess, 'requests.view') else 0)
    ctx.update(data)
    return render_template(view + '.html', **ctx), _code


def pager(total, page, per):
    pages = max(1, -(-total // per))
    p = min(max(1, page), pages)
    return {'page': p, 'pages': pages, 'per': per, 'total': total, 'offset': (p - 1) * per}


def make_qs(f):
    def qs(**o):
        d = dict(f)
        d.update(o)
        return '&'.join('%s=%s' % (quote(str(k), safe=''), quote(str(v), safe='')) for k, v in d.items() if v not in ('', None))
    return qs


# ---------- plumbing ----------
@bp.before_request
def _plumbing():
    g.sess = sec.load_session()
    if request.method == 'POST':
        if not sec.origin_ok():
            return Response('Forbidden (cross-site request)', 403, mimetype='text/plain')
        if sec.rl_blocked('admpost:' + sec.ip_hash(), 90, 60):
            return Response('Too many requests', 429, mimetype='text/plain')
        sec.rl_hit('admpost:' + sec.ip_hash(), 60)
    if request.endpoint in OPEN_ENDPOINTS:
        return None
    # --- everything else needs a full session ---
    s = g.sess
    if not s:
        return to('/login')
    if s['stage'] != 'full':
        return to('/login/2fa')
    p = request.path[len(BASE):] or '/'
    if s['must_change_password'] and p not in ('/account/password', '/logout'):
        return to('/account/password')
    if not s['totp_enabled'] and not p.startswith('/account/2fa') and p not in ('/logout', '/account/password'):
        return to('/account/2fa')
    if request.method == 'POST':
        t = request.form.get('_csrf')
        if not t or not sec.safe_equal(t, s['csrf']):
            sec.audit(s, 'security.csrf_rejected', request.path)
            return Response('Invalid or expired form token. Go back, refresh the page and try again.', 403, mimetype='text/plain')
    return None


@bp.after_request
def _headers(resp):
    resp.headers['Cache-Control'] = 'no-store, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
    return resp


def need(perm):
    def deco(fn):
        @wraps(fn)
        def inner(*a, **kw):
            if can(g.sess, perm):
                return fn(*a, **kw)
            sec.audit(g.sess, 'security.forbidden', request.path, perm)
            return render('admin/forbidden', 403, title='No access')
        return inner
    return deco


# ---------- login / 2FA / logout ----------
def login_page(error='', email='', status=200):
    return render('admin/login', status, csrf=sec.public_csrf(), error=error, email=email)


@bp.get('/login')
def login_get():
    if g.sess and g.sess['stage'] == 'full':
        return to('/')
    return login_page()


@bp.post('/login')
def login_post():
    db = get_db()
    key = 'login:' + sec.ip_hash()
    if sec.rl_blocked(key, 12, 900):
        return login_page('Too many attempts. Try again in a few minutes.', '', 429)
    email = clean(request.form.get('email'), 200).lower()
    password = str(request.form.get('password', ''))[:300]

    def fail(msg='Incorrect email or password.'):
        sec.rl_hit(key, 900)
        return login_page(msg, email, 401)

    if not sec.verify_public_csrf(request.form.get('_csrf'), 0):
        return fail('Your session expired. Please try again.')
    user = db.one('SELECT * FROM users WHERE email = ?', email)
    if not user:
        sec.dummy_verify(password)
        sec.audit(None, 'auth.login_failed', email, 'unknown user')
        return fail()
    if user['disabled']:
        sec.dummy_verify(password)
        sec.audit(user, 'auth.login_failed', email, 'disabled')
        return fail()
    if user['locked_until'] > sec.now_ms():
        sec.dummy_verify(password)
        sec.audit(user, 'auth.login_blocked', email, 'locked')
        return fail('This account is temporarily locked. Try again later.')
    if not sec.verify_password(password, user['password_hash']):
        fails = user['failed_attempts'] + 1
        mx = config.LOCKOUT['max_fails']
        lock = sec.now_ms() + config.LOCKOUT['lock_ms'] * min(2 ** (fails // mx - 1), 96) if fails >= mx else 0
        db.run('UPDATE users SET failed_attempts=?, locked_until=? WHERE id=?', fails, lock, user['id'])
        sec.audit(user, 'auth.login_failed', email, 'attempt %d' % fails)
        return fail()
    db.run('UPDATE users SET failed_attempts=0, locked_until=0 WHERE id=?', user['id'])
    stage = 'pending2fa' if user['totp_enabled'] else 'full'
    token, sid = sec.create_session(user['id'], stage)
    if stage == 'pending2fa':
        db.run('UPDATE sessions SET expires_at=? WHERE id=?', sec.now_ms() + 10 * 60 * 1000, sid)
    else:
        db.run("UPDATE users SET last_login_at=datetime('now') WHERE id=?", user['id'])
        sec.audit(user, 'auth.login', email, 'no 2fa yet')
    resp = to('/' if stage == 'full' else '/login/2fa')
    sec.set_session_cookie(resp, token)
    return resp


def twofa_page(error='', status=200):
    return render('admin/twofa', status, csrf=g.sess['csrf'], error=error)


@bp.get('/login/2fa')
def twofa_get():
    if not g.sess:
        return to('/login')
    if g.sess['stage'] == 'full':
        return to('/')
    return twofa_page()


@bp.post('/login/2fa')
def twofa_post():
    s = g.sess
    if not s or s['stage'] == 'full':
        return to('/login')
    db = get_db()
    key = 'twofa:' + sec.ip_hash()
    if sec.rl_blocked(key, 10, 600):
        return Response('Too many attempts. Try again later.', 429, mimetype='text/plain')
    if not sec.safe_equal(request.form.get('_csrf', ''), s['csrf']):
        return Response('Invalid form token.', 403, mimetype='text/plain')
    user = db.one('SELECT * FROM users WHERE id=?', s['user_id'])
    step = sec.verify_totp(user['totp_secret'], request.form.get('code'), user['totp_last_step']) if user and user['totp_secret'] else 0
    if not step:
        sec.rl_hit(key, 600)
        sec.audit(s, 'auth.2fa_failed', user['email'] if user else '')
        fails = user['failed_attempts'] + 1
        db.run('UPDATE users SET failed_attempts=? WHERE id=?', fails, user['id'])
        if fails >= config.LOCKOUT['max_fails']:
            db.run('UPDATE users SET locked_until=?, failed_attempts=0 WHERE id=?', sec.now_ms() + config.LOCKOUT['lock_ms'], user['id'])
            db.run("DELETE FROM sessions WHERE user_id=? AND stage='pending2fa'", user['id'])
            resp = to('/login')
            sec.clear_session_cookie(resp)
            return resp
        return twofa_page('That code is not valid. Try the newest code.', 401)
    db.run("UPDATE users SET totp_last_step=?, failed_attempts=0, last_login_at=datetime('now') WHERE id=?", step, user['id'])
    db.run('DELETE FROM sessions WHERE id=?', s['id'])  # rotate: prevents fixation
    token, _ = sec.create_session(user['id'], 'full')
    sec.audit({'id': user['id'], 'email': user['email']}, 'auth.login', user['email'], '2fa ok')
    resp = to('/')
    sec.set_session_cookie(resp, token)
    return resp


@bp.post('/logout')
def logout():
    resp = to('/login')
    if g.sess:
        if not sec.safe_equal(request.form.get('_csrf', ''), g.sess['csrf']):
            return Response('Invalid form token.', 403, mimetype='text/plain')
        sec.audit(g.sess, 'auth.logout', g.sess['email'])
        sec.destroy_session(resp)
    return resp


@bp.get('/')
def index():
    first = next((n for n in NAV if n['perm'] and can(g.sess, n['perm'])), NAV[-1])
    return to('/' + first['key'])


# ===== Repair requests =====
@bp.get('/requests')
@need('requests.view')
def requests_list():
    db = get_db()
    a = request.args
    f = {'status': clean(a.get('status'), 20), 'appliance': clean(a.get('appliance'), 60), 'q': clean(a.get('q'), 80), 'range': clean(a.get('range'), 6)}
    where, args = [], []
    if f['status'] in STATUSES:
        where.append('r.status=?')
        args.append(f['status'])
    elif f['status'] != 'all':
        where.append("r.status!='spam'")
    if f['appliance']:
        where.append('r.appliance=?')
        args.append(f['appliance'])
    if f['q']:
        where.append('(r.name LIKE ? OR r.phone LIKE ? OR r.ref LIKE ? OR r.zip LIKE ? OR r.problem LIKE ?)')
        like = '%' + f['q'].replace('%', '').replace('_', '') + '%'
        args += [like] * 5
    if f['range'] in ('7', '30', '90'):
        where.append("r.created_at >= datetime('now', ?)")
        args.append('-%s days' % f['range'])
    W = ('WHERE ' + ' AND '.join(where)) if where else ''
    total = db.val('SELECT COUNT(*) FROM requests r ' + W, *args)
    pg = pager(total, to_int(a.get('page'), 1), 25)
    rows = db.all('SELECT r.*, u.name AS assignee FROM requests r LEFT JOIN users u ON u.id=r.assigned_to ' + W +
                  ' ORDER BY r.created_at DESC, r.id DESC LIMIT ? OFFSET ?', *args, pg['per'], pg['offset'])
    counts = {r['status']: r['c'] for r in db.all('SELECT status, COUNT(*) AS c FROM requests GROUP BY status')}
    return render('admin/requests', title='Repair requests', active='requests', rows=rows, f=f, pg=pg, counts=counts,
                  options=content.APPLIANCE_OPTIONS, qs=make_qs(f))


@bp.get('/requests.csv')
@need('requests.export')
def requests_csv():
    rows = get_db().all('SELECT * FROM requests ORDER BY created_at DESC')

    def safe(v):
        s = re.sub(r'\r?\n', ' ', '' if v is None else str(v))
        if re.match(r'^[=+\-@\t\r]', s):
            s = "'" + s  # neutralise spreadsheet formula injection
        return '"' + s.replace('"', '""') + '"'
    head = ['Ref', 'Created (UTC)', 'Status', 'Name', 'Phone', 'Email', 'Appliance', 'Brand', 'ZIP', 'Preferred time', 'Problem']
    lines = [','.join(safe(h) for h in head)]
    for r in rows:
        lines.append(','.join(safe(r[k]) for k in ['ref', 'created_at', 'status', 'name', 'phone', 'email', 'appliance', 'brand', 'zip', 'preferred_time', 'problem']))
    sec.audit(actor(), 'requests.export', '%d rows' % len(rows))
    resp = Response('' + '\r\n'.join(lines), mimetype='text/csv')
    resp.headers['Content-Disposition'] = 'attachment; filename="repair-requests.csv"'
    return resp


def load_request(rid):
    return get_db().one('SELECT r.*, u.name AS assignee FROM requests r LEFT JOIN users u ON u.id=r.assigned_to WHERE r.id=?', rid)


def num_id(v):
    return v if re.fullmatch(r'\d{1,9}', v or '') else None


@bp.get('/requests/<rid>')
@need('requests.view')
def request_detail(rid):
    r = load_request(num_id(rid)) if num_id(rid) else None
    if not r:
        return not_found()
    db = get_db()
    notes = db.all('SELECT n.*, u.name AS author FROM request_notes n LEFT JOIN users u ON u.id=n.user_id WHERE n.request_id=? ORDER BY n.id DESC', r['id'])
    staff = db.all('SELECT u.id, u.name FROM users u JOIN roles ro ON ro.id=u.role_id WHERE u.disabled=0 ORDER BY u.name')
    return render('admin/request', title='Request ' + r['ref'], active='requests', r=r, notes=notes, staff=staff)


@bp.post('/requests/<rid>/update')
@need('requests.edit')
def request_update(rid):
    r = load_request(num_id(rid)) if num_id(rid) else None
    if not r:
        return not_found()
    db = get_db()
    st = request.form.get('status')
    status = st if st in STATUSES else r['status']
    assigned = to_int(request.form.get('assigned_to')) if request.form.get('assigned_to') else None
    if assigned and not db.one('SELECT 1 FROM users WHERE id=? AND disabled=0', assigned):
        assigned = None
    db.run("UPDATE requests SET status=?, assigned_to=?, updated_at=datetime('now') WHERE id=?", status, assigned, r['id'])
    if status != r['status']:
        sec.audit(actor(), 'request.status', r['ref'], '%s -> %s' % (r['status'], status))
    if assigned != r['assigned_to']:
        sec.audit(actor(), 'request.assign', r['ref'], 'user %s' % (assigned or 'none'))
    flash('ok', 'Request updated.')
    return to('/requests/%d' % r['id'])


@bp.post('/requests/<rid>/note')
@need('requests.edit')
def request_note(rid):
    r = load_request(num_id(rid)) if num_id(rid) else None
    if not r:
        return not_found()
    note = clean(request.form.get('note'), 2000)
    if len(note) < 2:
        flash('err', 'Note is empty.')
        return to('/requests/%d' % r['id'])
    db = get_db()
    db.run('INSERT INTO request_notes (request_id,user_id,note) VALUES (?,?,?)', r['id'], g.sess['user_id'], note)
    db.run("UPDATE requests SET updated_at=datetime('now') WHERE id=?", r['id'])
    sec.audit(actor(), 'request.note', r['ref'])
    flash('ok', 'Note added.')
    return to('/requests/%d' % r['id'])


@bp.post('/requests/<rid>/delete')
@need('requests.delete')
def request_delete(rid):
    r = load_request(num_id(rid)) if num_id(rid) else None
    if not r:
        return not_found()
    get_db().run('DELETE FROM requests WHERE id=?', r['id'])
    sec.audit(actor(), 'request.deleted', r['ref'])
    flash('ok', 'Request %s deleted.' % r['ref'])
    return to('/requests')


# ===== Analytics =====
@bp.get('/analytics')
@need('analytics.view')
def analytics():
    db = get_db()
    days = to_int(request.args.get('days'))
    days = days if days in (7, 30, 90) else 30
    since = '-%d days' % (days - 1)
    totals = {
        'views': db.val("SELECT COUNT(*) FROM pageviews WHERE js=1 AND day >= date('now', ?)", since),
        'visitors': db.val("SELECT COUNT(*) FROM (SELECT DISTINCT day, visitor FROM pageviews WHERE js=1 AND day >= date('now', ?))", since),
        'requests': db.val("SELECT COUNT(*) FROM requests WHERE status!='spam' AND date(created_at) >= date('now', ?)", since),
        'pendingReviews': db.val("SELECT COUNT(*) FROM reviews WHERE status='pending'"),
        'newRequests': db.val("SELECT COUNT(*) FROM requests WHERE status='new'"),
    }
    totals['conversion'] = round(totals['requests'] / totals['visitors'] * 1000) / 10 if totals['visitors'] else 0
    day_rows = {r['day']: r for r in db.all("SELECT day, COUNT(*) AS views, COUNT(DISTINCT visitor) AS visitors FROM pageviews WHERE js=1 AND day >= date('now', ?) GROUP BY day", since)}
    req_rows = {r['day']: r for r in db.all("SELECT date(created_at) AS day, COUNT(*) AS c FROM requests WHERE status!='spam' AND date(created_at) >= date('now', ?) GROUP BY day", since)}
    series = []
    today = datetime.now(timezone.utc).date()
    for i in range(days - 1, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        a, b = day_rows.get(d, {}), req_rows.get(d, {})
        series.append({'day': d, 'views': a.get('views', 0), 'visitors': a.get('visitors', 0), 'requests': b.get('c', 0)})
    top_pages = db.all("SELECT path, COUNT(*) AS views FROM pageviews WHERE js=1 AND day >= date('now', ?) GROUP BY path ORDER BY views DESC LIMIT 10", since)
    referrers = db.all("SELECT CASE WHEN referrer='' THEN '(direct / none)' ELSE referrer END AS ref, COUNT(*) AS views FROM pageviews WHERE js=1 AND day >= date('now', ?) GROUP BY ref ORDER BY views DESC LIMIT 8", since)
    devices = db.all("SELECT device, COUNT(*) AS views FROM pageviews WHERE js=1 AND day >= date('now', ?) GROUP BY device ORDER BY views DESC", since)
    by_app = db.all("SELECT appliance, COUNT(*) AS c FROM requests WHERE status!='spam' AND date(created_at) >= date('now', ?) GROUP BY appliance ORDER BY c DESC", since)
    by_status = db.all("SELECT status, COUNT(*) AS c FROM requests WHERE date(created_at) >= date('now', ?) GROUP BY status ORDER BY c DESC", since)
    return render('admin/analytics', title='Analytics', active='analytics', days=days, totals=totals, series=series,
                  topPages=top_pages, referrers=referrers, devices=devices, byAppliance=by_app, byStatus=by_status,
                  bars_appliance=[{'label': a['appliance'], 'value': a['c']} for a in by_app],
                  bars_devices=[{'label': a['device'], 'value': a['views']} for a in devices],
                  bars_status=[{'label': STATUS_LABEL.get(a['status'], a['status']), 'value': a['c']} for a in by_status])


# ===== Reviews =====
@bp.get('/reviews')
@need('reviews.view')
def reviews_list():
    db = get_db()
    status = request.args.get('status')
    status = status if status in ('pending', 'approved', 'hidden') else 'pending'
    rows = db.all('SELECT * FROM reviews WHERE status=? ORDER BY created_at DESC LIMIT 200', status)
    counts = {r['status']: r['c'] for r in db.all('SELECT status, COUNT(*) AS c FROM reviews GROUP BY status')}
    return render('admin/reviews', title='Reviews', active='reviews', rows=rows, status=status, counts=counts, options=content.APPLIANCE_OPTIONS)


@bp.post('/reviews/new')
@need('reviews.moderate')
def review_new():
    f = request.form
    src = f.get('source')
    v = {'author': clean(f.get('author'), 60), 'rating': to_int(f.get('rating')), 'body': clean(f.get('body'), 1200),
         'service': clean(f.get('service'), 60), 'city': clean(f.get('city'), 60), 'source': src if src in ('google', 'manual') else 'manual'}
    if len(v['author']) < 2 or len(v['body']) < 10 or not 1 <= v['rating'] <= 5:
        flash('err', 'Fill in the name, a rating (1-5) and the review text.')
        return to('/reviews?status=approved')
    cur = get_db().run("INSERT INTO reviews (author,rating,body,service,city,source,status) VALUES (?,?,?,?,?,?, 'approved')",
                       v['author'], v['rating'], v['body'], v['service'] or None, v['city'] or None, v['source'])
    sec.audit(actor(), 'review.added', '#%d' % cur.lastrowid, '%s %d*' % (v['source'], v['rating']))
    flash('ok', 'Review added and published. Only add reviews that are genuinely from customers.')
    return to('/reviews?status=approved')


@bp.post('/reviews/<rid>/<action>')
@need('reviews.moderate')
def review_action(rid, action):
    if action not in ('approve', 'hide', 'reply', 'delete') or not num_id(rid):
        return not_found()
    db = get_db()
    r = db.one('SELECT * FROM reviews WHERE id=?', rid)
    if not r:
        return not_found()
    if action == 'approve':
        db.run("UPDATE reviews SET status='approved' WHERE id=?", r['id'])
    elif action == 'hide':
        db.run("UPDATE reviews SET status='hidden' WHERE id=?", r['id'])
    elif action == 'reply':
        db.run('UPDATE reviews SET reply=? WHERE id=?', clean(request.form.get('reply'), 800) or None, r['id'])
    else:
        db.run('DELETE FROM reviews WHERE id=?', r['id'])
    sec.audit(actor(), 'review.' + action, '#%d' % r['id'])
    flash('ok', 'Done.')
    nxt = 'approved' if action == 'approve' else 'hidden' if action == 'hide' else r['status']
    return to('/reviews?status=' + nxt)


# ===== Users =====
def role_subset(actor_perms, role):
    return all(p in actor_perms for p in json.loads(role['permissions']))


def owner_role_id():
    return get_db().val("SELECT id FROM roles WHERE name='Owner'")


def active_owners():
    return get_db().val('SELECT COUNT(*) FROM users WHERE role_id=? AND disabled=0', owner_role_id())


@bp.get('/users')
@need('users.view')
def users_list():
    db = get_db()
    rows = db.all('SELECT u.*, r.name AS role_name FROM users u JOIN roles r ON r.id=u.role_id ORDER BY u.disabled, u.name')
    roles = [r for r in db.all('SELECT * FROM roles ORDER BY id') if role_subset(g.sess['permissions'], r)]
    return render('admin/users', title='Users', active='users', rows=rows, roles=roles, now=sec.now_ms())


@bp.post('/users/new')
@need('users.manage')
def user_new():
    db = get_db()
    f = request.form
    name = clean(f.get('name'), 80)
    email = clean(f.get('email'), 200).lower()
    role = db.one('SELECT * FROM roles WHERE id=?', to_int(f.get('role_id')))
    problems = []
    if len(name) < 2:
        problems.append('Enter a name.')
    if not EMAIL_RE.match(email):
        problems.append('Enter a valid email.')
    if not role:
        problems.append('Choose a role.')
    elif not role_subset(g.sess['permissions'], role):
        problems.append('You cannot grant a role with more access than you have.')
    if email and db.one('SELECT 1 FROM users WHERE email=?', email):
        problems.append('That email already exists.')
    if problems:
        flash('err', ' '.join(problems))
        return to('/users')
    pw = sec.random_password()
    cur = db.run('INSERT INTO users (email,name,password_hash,role_id,must_change_password) VALUES (?,?,?,?,1)',
                 email, name, sec.hash_password(pw), role['id'])
    sec.audit(actor(), 'user.created', email, 'role ' + role['name'])
    flash('secret', 'User created. Temporary password for %s: %s  (shown once - they must change it and set up 2FA at first login)' % (email, pw))
    return to('/users/%d' % cur.lastrowid)


@bp.get('/users/<uid>')
@need('users.view')
def user_detail(uid):
    if not num_id(uid):
        return not_found()
    db = get_db()
    u = db.one('SELECT u.*, r.name AS role_name FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=?', uid)
    if not u:
        return not_found()
    roles = [r for r in db.all('SELECT * FROM roles ORDER BY id') if role_subset(g.sess['permissions'], r) or r['id'] == u['role_id']]
    sessions = db.val('SELECT COUNT(*) FROM sessions WHERE user_id=?', u['id'])
    log = db.all('SELECT * FROM audit_log WHERE user_id=? ORDER BY id DESC LIMIT 15', u['id'])
    return render('admin/user', title=u['name'], active='users', u=u, roles=roles, sessions=sessions, log=log, self=u['id'] == g.sess['user_id'])


@bp.post('/users/<uid>/update')
@need('users.manage')
def user_update(uid):
    db = get_db()
    u = db.one('SELECT * FROM users WHERE id=?', uid) if num_id(uid) else None
    if not u:
        return not_found()
    me = u['id'] == g.sess['user_id']
    name = clean(request.form.get('name'), 80) or u['name']
    role = db.one('SELECT * FROM roles WHERE id=?', to_int(request.form.get('role_id'), u['role_id']))
    target_role = db.one('SELECT * FROM roles WHERE id=?', u['role_id'])
    back = '/users/%d' % u['id']
    # Privilege rules: never touch someone more powerful, never grant more than you hold,
    # never demote/disable yourself or the last Owner.
    if not role_subset(g.sess['permissions'], target_role):
        flash('err', 'You cannot modify a user with more access than you.')
        return to(back)
    if not role or (role['id'] != u['role_id'] and not role_subset(g.sess['permissions'], role)):
        flash('err', 'You cannot grant a role with more access than you have.')
        return to(back)
    disabled = 1 if request.form.get('disabled') == 'on' else 0
    if me and (role['id'] != u['role_id'] or disabled):
        flash('err', 'You cannot change your own role or disable yourself.')
        return to(back)
    if u['role_id'] == owner_role_id() and (role['id'] != u['role_id'] or disabled) and active_owners() <= 1:
        flash('err', 'There must always be at least one active Owner.')
        return to(back)
    db.run('UPDATE users SET name=?, role_id=?, disabled=? WHERE id=?', name, role['id'], disabled, u['id'])
    if disabled or role['id'] != u['role_id']:
        db.run('DELETE FROM sessions WHERE user_id=?', u['id'])
    if role['id'] != u['role_id']:
        sec.audit(actor(), 'user.role_changed', u['email'], '%s -> %s' % (target_role['name'], role['name']))
    if disabled != u['disabled']:
        sec.audit(actor(), 'user.disabled' if disabled else 'user.enabled', u['email'])
    flash('ok', 'User updated.')
    return to(back)


def _guard_target(uid, self_msg):
    db = get_db()
    u = db.one('SELECT u.*, r.permissions AS rp FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=?', uid) if num_id(uid) else None
    if not u:
        return None, not_found()
    back = to('/users/%d' % u['id'])
    if u['id'] == g.sess['user_id']:
        flash('err', self_msg)
        return None, back
    if not all(p in g.sess['permissions'] for p in json.loads(u['rp'])):
        flash('err', 'You cannot modify a user with more access than you.')
        return None, back
    return u, back


@bp.post('/users/<uid>/reset-password')
@need('users.manage')
def user_reset_password(uid):
    u, back = _guard_target(uid, 'Use My account to change your own password.')
    if not u:
        return back
    db = get_db()
    pw = sec.random_password()
    db.run('UPDATE users SET password_hash=?, must_change_password=1, failed_attempts=0, locked_until=0 WHERE id=?', sec.hash_password(pw), u['id'])
    db.run('DELETE FROM sessions WHERE user_id=?', u['id'])
    sec.audit(actor(), 'user.password_reset', u['email'])
    flash('secret', 'New temporary password for %s: %s  (shown once)' % (u['email'], pw))
    return back


@bp.post('/users/<uid>/reset-2fa')
@need('users.manage')
def user_reset_2fa(uid):
    u, back = _guard_target(uid, 'Manage your own 2FA in My account.')
    if not u:
        return back
    db = get_db()
    db.run('UPDATE users SET totp_secret=NULL, totp_enabled=0, totp_last_step=0 WHERE id=?', u['id'])
    db.run('DELETE FROM sessions WHERE user_id=?', u['id'])
    sec.audit(actor(), 'user.2fa_reset', u['email'])
    flash('ok', '2FA reset. The user must set it up again at next login.')
    return back


@bp.post('/users/<uid>/sign-out')
@need('users.manage')
def user_sign_out(uid):
    db = get_db()
    u = db.one('SELECT id,email FROM users WHERE id=?', uid) if num_id(uid) else None
    if not u:
        return not_found()
    db.run('DELETE FROM sessions WHERE user_id=? AND id!=?', u['id'], g.sess['id'])
    sec.audit(actor(), 'user.signed_out', u['email'])
    flash('ok', 'All sessions ended.')
    return to('/users/%d' % u['id'])


# ===== Roles & access =====
@bp.get('/roles')
@need('roles.manage')
def roles_list():
    roles = get_db().all('SELECT r.*, (SELECT COUNT(*) FROM users u WHERE u.role_id=r.id) AS users FROM roles r ORDER BY r.id')
    for r in roles:
        r['perms'] = json.loads(r['permissions'])
    groups = {}
    for p in PERMISSIONS:
        groups.setdefault(p['group'], []).append(p)
    return render('admin/roles', title='Roles & access', active='roles', roles=roles, groups=groups, mine=g.sess['permissions'])


@bp.post('/roles/new')
@need('roles.manage')
def role_new():
    db = get_db()
    name = clean(request.form.get('name'), 40)
    if len(name) < 2 or db.one('SELECT 1 FROM roles WHERE name=? COLLATE NOCASE', name):
        flash('err', 'Enter a unique role name.')
        return to('/roles')
    db.run('INSERT INTO roles (name, description, permissions) VALUES (?,?,?)', name, clean(request.form.get('description'), 120), '[]')
    sec.audit(actor(), 'role.created', name)
    flash('ok', 'Role "%s" created. Tick the permissions it should have.' % name)
    return to('/roles')


@bp.post('/roles/<rid>/save')
@need('roles.manage')
def role_save(rid):
    db = get_db()
    role = db.one('SELECT * FROM roles WHERE id=?', rid) if num_id(rid) else None
    if not role:
        return not_found()
    if role['is_system']:
        flash('err', 'The Owner role cannot be edited.')
        return to('/roles')
    mine = g.sess['permissions']
    wanted = [p for p in request.form.getlist('perm') if p in ALL]
    existing = json.loads(role['permissions'])
    if [p for p in wanted if p not in existing and p not in mine]:
        flash('err', 'You cannot grant permissions you do not have.')
        return to('/roles')
    # Permissions you do not hold yourself are left untouched.
    wanted = list(dict.fromkeys(wanted + [p for p in existing if p not in mine]))
    db.run('UPDATE roles SET permissions=?, description=? WHERE id=?', json.dumps(wanted), clean(request.form.get('description'), 120), role['id'])
    db.run('DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE role_id=? AND id!=?)', role['id'], g.sess['user_id'])
    sec.audit(actor(), 'role.updated', role['name'], ','.join(wanted))
    flash('ok', 'Role "%s" saved. Users with this role were signed out so changes apply immediately.' % role['name'])
    return to('/roles')


@bp.post('/roles/<rid>/delete')
@need('roles.manage')
def role_delete(rid):
    db = get_db()
    role = db.one('SELECT * FROM roles WHERE id=?', rid) if num_id(rid) else None
    if not role:
        return not_found()
    used = db.val('SELECT COUNT(*) FROM users WHERE role_id=?', role['id'])
    if role['is_system'] or used:
        flash('err', 'Only unused, non-system roles can be deleted.')
        return to('/roles')
    db.run('DELETE FROM roles WHERE id=?', role['id'])
    sec.audit(actor(), 'role.deleted', role['name'])
    flash('ok', 'Role deleted.')
    return to('/roles')


# ===== Activity =====
@bp.get('/activity')
@need('activity.view')
def activity():
    db = get_db()
    f = {'q': clean(request.args.get('q'), 60), 'kind': clean(request.args.get('kind'), 20)}
    where, args = [], []
    if f['q']:
        where.append('(user_email LIKE ? OR action LIKE ? OR target LIKE ? OR detail LIKE ? OR ip LIKE ?)')
        args += ['%' + f['q'].replace('%', '').replace('_', '') + '%'] * 5
    if f['kind'] in ('auth', 'request', 'review', 'user', 'role', 'security'):
        where.append('action LIKE ?')
        args.append(f['kind'] + '.%')
    W = ('WHERE ' + ' AND '.join(where)) if where else ''
    total = db.val('SELECT COUNT(*) FROM audit_log ' + W, *args)
    pg = pager(total, to_int(request.args.get('page'), 1), 50)
    rows = db.all('SELECT * FROM audit_log ' + W + ' ORDER BY id DESC LIMIT ? OFFSET ?', *args, pg['per'], pg['offset'])
    return render('admin/activity', title='Activity', active='activity', rows=rows, f=f, pg=pg, qs=make_qs(f))


# ===== My account =====
@bp.get('/account')
def account():
    db = get_db()
    u = db.one('SELECT u.*, r.name AS role_name FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=?', g.sess['user_id'])
    sessions = db.all("SELECT * FROM sessions WHERE user_id=? AND stage='full' ORDER BY last_seen DESC", u['id'])
    recent = db.all('SELECT * FROM audit_log WHERE user_id=? ORDER BY id DESC LIMIT 10', u['id'])
    return render('admin/account', title='My account', active='account', u=u, sessions=sessions, recent=recent)


def password_page(errors=(), status=200):
    return render('admin/password', status, title='Change password', active='account', forced=bool(g.sess['must_change_password']), errors=list(errors))


@bp.get('/account/password')
def password_get():
    return password_page()


@bp.post('/account/password')
def password_post():
    db = get_db()
    key = 'pw:' + sec.ip_hash()
    if sec.rl_blocked(key, 10, 900):
        return Response('Too many attempts. Try again later.', 429, mimetype='text/plain')
    sec.rl_hit(key, 900)
    u = db.one('SELECT * FROM users WHERE id=?', g.sess['user_id'])
    cur, n1, n2 = (str(request.form.get(k, '')) for k in ('current', 'password', 'confirm'))
    errors = []
    if not sec.verify_password(cur, u['password_hash']):
        errors.append('Current password is incorrect.')
    if n1 != n2:
        errors.append('New passwords do not match.')
    if n1 == cur:
        errors.append('Choose a password you have not used just now.')
    errors += sec.password_problems(n1, u['email'])
    if errors:
        sec.audit(actor(), 'account.password_failed', u['email'])
        return password_page(errors, 422)
    db.run('UPDATE users SET password_hash=?, must_change_password=0 WHERE id=?', sec.hash_password(n1), u['id'])
    db.run('DELETE FROM sessions WHERE user_id=? AND id!=?', u['id'], g.sess['id'])
    sec.audit(actor(), 'account.password_changed', u['email'])
    flash('ok', 'Password changed. Other devices were signed out.')
    return to('/account')


def qr_svg(data):
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=6, border=2)
    buf = io.BytesIO()
    img.save(buf)
    svg = buf.getvalue().decode('utf-8')
    return re.sub(r'^<\?xml[^>]*\?>', '', svg).strip()


def setup_page(u, errors=(), status=200):
    from markupsafe import Markup
    return render('admin/twofa-setup', status, title='Set up two-factor authentication', active='account', secret=u['totp_secret'],
                  svg=Markup(qr_svg(sec.otpauth_uri(u['email'], u['totp_secret']))), errors=list(errors), forced=True)


@bp.get('/account/2fa')
def twofa_manage():
    db = get_db()
    u = db.one('SELECT * FROM users WHERE id=?', g.sess['user_id'])
    if u['totp_enabled']:
        return render('admin/twofa-manage', title='Two-factor authentication', active='account', errors=[])
    if not u['totp_secret']:
        u['totp_secret'] = sec.new_totp_secret()
        db.run('UPDATE users SET totp_secret=? WHERE id=?', u['totp_secret'], u['id'])
    return setup_page(u)


@bp.post('/account/2fa/enable')
def twofa_enable():
    db = get_db()
    key = 'enable2fa:' + sec.ip_hash()
    if sec.rl_blocked(key, 10, 600):
        return Response('Too many attempts. Try again later.', 429, mimetype='text/plain')
    sec.rl_hit(key, 600)
    u = db.one('SELECT * FROM users WHERE id=?', g.sess['user_id'])
    if u['totp_enabled'] or not u['totp_secret']:
        return to('/account/2fa')
    step = sec.verify_totp(u['totp_secret'], request.form.get('code'), 0)
    if not step:
        return setup_page(u, ['That code is not valid. Check the time on your phone and try the newest code.'], 422)
    db.run('UPDATE users SET totp_enabled=1, totp_last_step=? WHERE id=?', step, u['id'])
    sec.audit(actor(), 'account.2fa_enabled', u['email'])
    flash('ok', 'Two-factor authentication is on.')
    return to('/account')


@bp.post('/account/2fa/replace')
def twofa_replace():
    db = get_db()
    key = 'replace2fa:' + sec.ip_hash()
    if sec.rl_blocked(key, 6, 600):
        return Response('Too many attempts. Try again later.', 429, mimetype='text/plain')
    sec.rl_hit(key, 600)
    u = db.one('SELECT * FROM users WHERE id=?', g.sess['user_id'])
    step_ok = bool(u['totp_secret']) and sec.verify_totp(u['totp_secret'], request.form.get('code'), u['totp_last_step'])
    if not sec.verify_password(str(request.form.get('password', '')), u['password_hash']) or not step_ok:
        sec.audit(actor(), 'account.2fa_replace_failed', u['email'])
        return render('admin/twofa-manage', 422, title='Two-factor authentication', active='account', errors=['Password or code is incorrect.'])
    db.run('UPDATE users SET totp_secret=NULL, totp_enabled=0, totp_last_step=0 WHERE id=?', u['id'])
    sec.audit(actor(), 'account.2fa_reset_self', u['email'])
    return to('/account/2fa')


@bp.post('/account/sessions/revoke')
def session_revoke():
    db = get_db()
    sid = clean(request.form.get('sid'), 70)
    if sid == 'others':
        db.run('DELETE FROM sessions WHERE user_id=? AND id!=?', g.sess['user_id'], g.sess['id'])
    elif re.fullmatch(r'[0-9a-f]{64}', sid) and sid != g.sess['id']:
        db.run('DELETE FROM sessions WHERE id=? AND user_id=?', sid, g.sess['user_id'])
    sec.audit(actor(), 'account.session_revoked', 'all others' if sid == 'others' else sid[:8])
    flash('ok', 'Session signed out.')
    return to('/account')


@bp.post('/account/profile')
def profile():
    name = clean(request.form.get('name'), 80)
    if len(name) >= 2:
        get_db().run('UPDATE users SET name=? WHERE id=?', name, g.sess['user_id'])
        flash('ok', 'Profile saved.')
    return to('/account')


def not_found():
    return render('admin/forbidden', 404, title='Not found', active='')


@bp.route('/<path:rest>', methods=['GET', 'POST'])
def catch_all(rest):
    return not_found()
