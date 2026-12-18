"""Passwords (scrypt), TOTP 2FA, sessions, CSRF, audit log, rate limits."""
import base64
import hashlib
import hmac as _hmac
import json
import math
import re
import secrets
import struct
import time
from urllib.parse import quote, urlparse

from flask import request

from . import config
from .db import get_db

# ---------- passwords ----------
SCRYPT_N, SCRYPT_R, SCRYPT_P, KEYLEN = 1 << 15, 8, 1, 64
MAXMEM = 128 * 1024 * 1024


def _scrypt(password, salt, n, r, p, dklen):
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=n, r=r, p=p, dklen=dklen, maxmem=MAXMEM)


def hash_password(password):
    salt = secrets.token_bytes(16)
    h = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P, KEYLEN)
    return 'scrypt$%d$%d$%d$%s$%s' % (SCRYPT_N, SCRYPT_R, SCRYPT_P,
                                      base64.b64encode(salt).decode(), base64.b64encode(h).decode())


def verify_password(password, stored):
    try:
        algo, n, r, p, salt_b64, hash_b64 = str(stored).split('$')
        if algo != 'scrypt':
            return False
        expected = base64.b64decode(hash_b64)
        actual = _scrypt(str(password), base64.b64decode(salt_b64), int(n), int(r), int(p), len(expected))
        return _hmac.compare_digest(actual, expected)
    except Exception:
        return False


_DUMMY = None


def dummy_verify(password):
    """Burn the same CPU time for unknown users (stops account enumeration by timing)."""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password(secrets.token_hex(16))
    verify_password(password, _DUMMY)


COMMON = {'password', 'password1', 'password123', '123456789012', 'qwertyuiop12', 'letmein12345',
          'administrator', 'welcome12345', 'appliancemedic', '412appliancerepair', 'changeme1234'}


def password_problems(pw, email=''):
    out = []
    if not isinstance(pw, str) or len(pw) < 12:
        out.append('Use at least 12 characters.')
    if pw and len(pw) > 200:
        out.append('Password is too long.')
    if not (re.search(r'[a-z]', pw or '') and re.search(r'[A-Z]', pw or '') and re.search(r'\d', pw or '')):
        out.append('Include upper case, lower case and a number.')
    low = str(pw).lower()
    if low in COMMON or re.fullmatch(r'(.)\1+', pw or ''):
        out.append('That password is too common.')
    local = str(email).split('@')[0].lower()
    if email and len(local) >= 4 and local in low:
        out.append('Do not use your email name inside the password.')
    return out


def random_password():
    lower, upper, digit = 'abcdefghijkmnopqrstuvwxyz', 'ABCDEFGHJKLMNPQRSTUVWXYZ', '23456789'
    allc = lower + upper + digit
    chars = [secrets.choice(lower), secrets.choice(upper), secrets.choice(digit)]
    while len(chars) < 18:
        chars.append(secrets.choice(allc))
    secrets.SystemRandom().shuffle(chars)
    return ''.join(chars)


# ---------- TOTP (RFC 6238) ----------
def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


def _b32decode(s):
    s = re.sub(r'[^A-Z2-7]', '', s.upper())
    return base64.b32decode(s + '=' * (-len(s) % 8))


def totp_at(secret, step):
    h = _hmac.new(_b32decode(secret), struct.pack('>Q', int(step)), hashlib.sha1).digest()
    o = h[-1] & 15
    code = ((h[o] & 127) << 24) | (h[o + 1] << 16) | (h[o + 2] << 8) | h[o + 3]
    return '%06d' % (code % 1000000)


def verify_totp(secret, token, last_step=0):
    """Return the matched time step or 0. Steps <= last_step are rejected (replay protection)."""
    token = re.sub(r'\s+', '', str(token or ''))
    if not re.fullmatch(r'\d{6}', token):
        return 0
    now = int(time.time() // 30)
    for d in (-1, 0, 1):
        step = now + d
        if _hmac.compare_digest(totp_at(secret, step), token) and step > last_step:
            return step
    return 0


def otpauth_uri(email, secret):
    issuer = quote(config.BUSINESS['name'], safe='')
    return 'otpauth://totp/%s:%s?secret=%s&issuer=%s&algorithm=SHA1&digits=6&period=30' % (
        issuer, quote(email, safe=''), secret, issuer)


# ---------- helpers ----------
def sha256(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def hmac_hex(s):
    return _hmac.new(config.SECRET.encode(), s.encode('utf-8'), hashlib.sha256).hexdigest()


def safe_equal(a, b):
    return _hmac.compare_digest(str(a).encode(), str(b).encode())


def client_ip():
    return request.remote_addr or ''


def ip_hash():
    return hmac_hex('ip:' + client_ip())[:24]


def now_ms():
    return int(time.time() * 1000)


# ---------- sessions ----------
S = config.SESSION


def create_session(user_id, stage='full'):
    """Returns (cookie_token, session_id). Caller sets the cookie on its response."""
    db = get_db()
    token = secrets.token_urlsafe(32)
    now = now_ms()
    db.run('INSERT INTO sessions (id,user_id,csrf,stage,created_at,last_seen,expires_at,ip,ua) VALUES (?,?,?,?,?,?,?,?,?)',
           sha256(token), user_id, secrets.token_urlsafe(24), stage, now, now, now + S['absolute_ms'],
           client_ip(), (request.headers.get('User-Agent') or '')[:250])
    return token, sha256(token)


def set_session_cookie(resp, token):
    resp.set_cookie(S['cookie'], token, httponly=True, secure=config.IS_PROD, samesite='Strict', path='/')


def clear_session_cookie(resp):
    resp.set_cookie(S['cookie'], '', expires=0, max_age=0, httponly=True, secure=config.IS_PROD, samesite='Strict', path='/')


def destroy_session(resp):
    t = request.cookies.get(S['cookie'])
    if t:
        get_db().run('DELETE FROM sessions WHERE id=?', sha256(t))
    clear_session_cookie(resp)


def load_session():
    t = request.cookies.get(S['cookie'])
    if not t or len(t) > 100:
        return None
    db = get_db()
    sid = sha256(t)
    row = db.one("""SELECT s.*, u.email, u.name, u.disabled, u.must_change_password, u.totp_enabled, u.role_id,
                           r.name AS role_name, r.permissions AS role_permissions
                    FROM sessions s JOIN users u ON u.id=s.user_id JOIN roles r ON r.id=u.role_id WHERE s.id=?""", sid)
    if not row:
        return None
    now = now_ms()
    if row['disabled'] or now > row['expires_at'] or now - row['last_seen'] > S['idle_ms']:
        db.run('DELETE FROM sessions WHERE id=?', sid)
        return None
    if now - row['last_seen'] > 60 * 1000:
        db.run('UPDATE sessions SET last_seen=? WHERE id=?', now, sid)
    row['permissions'] = json.loads(row['role_permissions'] or '[]')
    return row


# ---------- CSRF ----------
def public_csrf():
    ts = _b36(now_ms())
    nonce = secrets.token_hex(8)
    return '%s.%s.%s' % (ts, nonce, hmac_hex('pub:%s.%s' % (ts, nonce))[:32])


def _b36(n):
    digits = '0123456789abcdefghijklmnopqrstuvwxyz'
    out = ''
    while n:
        n, r = divmod(n, 36)
        out = digits[r] + out
    return out or '0'


def verify_public_csrf(token, min_age_ms=1500, max_age_ms=6 * 3600 * 1000):
    parts = str(token or '').split('.')
    if len(parts) != 3 or not all(parts):
        return False
    ts, nonce, sig = parts
    if not safe_equal(sig, hmac_hex('pub:%s.%s' % (ts, nonce))[:32]):
        return False
    try:
        age = now_ms() - int(ts, 36)
    except ValueError:
        return False
    return min_age_ms <= age <= max_age_ms


def origin_ok():
    site = request.headers.get('Sec-Fetch-Site')
    if site and site not in ('same-origin', 'same-site', 'none'):
        return False
    origin = request.headers.get('Origin')
    if origin and origin != 'null':
        try:
            if urlparse(origin).netloc != request.host:
                return False
        except ValueError:
            return False
    elif origin == 'null':
        return True
    return True


# ---------- audit ----------
def audit(user, action, target='', detail=''):
    try:
        uid = email = None
        if user:
            uid = user.get('user_id') or user.get('id')
            email = user.get('email')
        ip = client_ip() if request else ''
        get_db().run('INSERT INTO audit_log (user_id,user_email,action,target,detail,ip) VALUES (?,?,?,?,?,?)',
                     uid, email, action, str(target)[:200], str(detail)[:1000], ip)
    except Exception as e:  # never break a request because of logging
        print('audit failed', e)


# ---------- DB-backed rate limits (safe across worker processes) ----------
def rl_count(key, window_s):
    r = get_db().one('SELECT window_start, hits FROM ratelimit WHERE k=?', key)
    if not r or time.time() - r['window_start'] > window_s:
        return 0
    return r['hits']


def rl_hit(key, window_s):
    db = get_db()
    now = int(time.time())
    r = db.one('SELECT window_start, hits FROM ratelimit WHERE k=?', key)
    if not r or now - r['window_start'] > window_s:
        db.run('INSERT OR REPLACE INTO ratelimit (k, window_start, hits) VALUES (?,?,1)', key, now)
        return 1
    db.run('UPDATE ratelimit SET hits=hits+1 WHERE k=?', key)
    return r['hits'] + 1


def rl_blocked(key, limit, window_s):
    return rl_count(key, window_s) >= limit


def rl_purge():
    get_db().run('DELETE FROM ratelimit WHERE window_start < ?', int(time.time()) - 86400)


# ---------- flash (stored in DB so it works with several workers) ----------
def set_flash(sess, kind, text):
    if sess:
        get_db().run('INSERT OR REPLACE INTO flashes (session_id,type,text,ts) VALUES (?,?,?,?)', sess['id'], kind, text, now_ms())


def pop_flash(sess):
    if not sess:
        return None
    db = get_db()
    f = db.one('SELECT type, text FROM flashes WHERE session_id=?', sess['id'])
    if f:
        db.run('DELETE FROM flashes WHERE session_id=?', sess['id'])
    return f
