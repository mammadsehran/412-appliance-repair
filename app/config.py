"""Configuration. Everything comes from environment variables (or a .env file next to wsgi.py)."""
import os
import re
import secrets
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_dotenv(path):
    """Tiny .env reader (PythonAnywhere has no python-dotenv by default). Real env vars win."""
    if not os.path.isfile(path):
        return
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            k, v = k.strip(), v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'':
                v = v[1:-1]
            os.environ.setdefault(k, v)


_load_dotenv(os.path.join(ROOT, '.env'))
env = os.environ

IS_PROD = env.get('APP_ENV', 'production').lower() == 'production'

SECRET = env.get('SESSION_SECRET', '')
if len(SECRET) < 32:
    if IS_PROD:
        sys.stderr.write('FATAL: SESSION_SECRET must be set (min 32 chars) in production. See README.\n')
        raise RuntimeError('SESSION_SECRET missing or too short')
    SECRET = secrets.token_hex(48)

ADMIN_PATH = '/' + re.sub(r'^/+|/+$', '', env.get('ADMIN_PATH', 'admin'))
SITE_URL = env.get('SITE_URL', 'https://www.412appliancerepair.com').rstrip('/')
DB_PATH = os.path.abspath(env.get('DB_PATH', os.path.join(ROOT, 'data', 'app.db')))
DB_JOURNAL = env.get('DB_JOURNAL', 'DELETE').upper()
if DB_JOURNAL not in ('DELETE', 'WAL', 'TRUNCATE'):
    DB_JOURNAL = 'DELETE'

SESSION = {
    'cookie': '__Host-sid' if IS_PROD else 'sid',
    'idle_ms': 30 * 60 * 1000,
    'absolute_ms': 12 * 60 * 60 * 1000,
}
LOCKOUT = {'max_fails': 5, 'lock_ms': 15 * 60 * 1000}

_phone = env.get('BIZ_PHONE', '(412) 555-0100')  # PLACEHOLDER - set BIZ_PHONE
BUSINESS = {
    'name': '412 Appliance Repair',
    'legalName': env.get('BIZ_LEGAL_NAME', '412 Appliance Repair'),
    'tagline': 'Appliance repair in Pittsburgh, PA',
    'phone': _phone,
    'phoneRaw': re.sub(r'[^\d+]', '', _phone),
    'email': env.get('BIZ_EMAIL', 'service@412appliancerepair.com'),
    'city': 'Pittsburgh', 'state': 'PA', 'region': 'Pennsylvania',
    'street': env.get('BIZ_STREET', ''), 'zip': env.get('BIZ_ZIP', ''),
    'lat': env.get('BIZ_LAT', '40.4406'), 'lng': env.get('BIZ_LNG', '-79.9959'),
    'hours': [
        {'days': ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'], 'opens': '08:00', 'closes': '18:00'},
        {'days': ['Saturday'], 'opens': '09:00', 'closes': '15:00'},
    ],
    'hoursText': 'Mon-Fri 8am-6pm, Sat 9am-3pm',
    'sameAs': [s.strip() for s in env.get('BIZ_SAME_AS', '').split(',') if s.strip()],
    # Only keep claims that are TRUE for your business.
    'claims': {
        'upfrontPricing': True, 'sameDayVisits': True, 'warranty': True,
        'warrantyText': env.get('BIZ_WARRANTY', '90-day warranty on parts and labor'),
        'licensedInsured': env.get('BIZ_LICENSED', '') == 'true',
        'yearsInBusiness': int(env['BIZ_YEARS']) if env.get('BIZ_YEARS', '').isdigit() else 0,
        'diagnosticFee': env.get('BIZ_DIAG_FEE', ''),
    },
}
