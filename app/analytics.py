"""Privacy-friendly, cookie-less analytics: day, path, referrer host, device class and a
DAILY-ROTATING anonymous visitor hash. No IP addresses stored, no cookies. Honors DNT / GPC."""
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from . import config
from .db import get_db
from .security import client_ip, hmac_hex

BOT = re.compile(r'bot|crawl|spider|slurp|bing|yandex|baidu|duckduck|facebookexternalhit|preview|monitor|uptime|curl|wget|python|java|go-http|headless|lighthouse|pingdom', re.I)
SELF_HOST = urlparse(config.SITE_URL).hostname.replace('www.', '', 1) if urlparse(config.SITE_URL).hostname else ''


def hit(request):
    """Beacon endpoint body. Counts a view only when a real browser ran our JS: crawlers, uptime
    monitors, scanners and link previews almost never do. Skips signed-in staff, DNT/GPC and bots."""
    try:
        if request.headers.get('DNT') == '1' or request.headers.get('Sec-GPC') == '1':
            return
        if request.headers.get('Sec-Fetch-Site', 'same-origin') not in ('same-origin', 'same-site'):
            return
        if request.cookies.get(config.SESSION['cookie']):  # signed-in staff browsing their own site
            return
        ua = request.headers.get('User-Agent', '')
        if not ua or len(ua) > 400 or BOT.search(ua) or not request.headers.get('Accept-Language'):
            return
        data = request.get_data(as_text=True)[:600].split('\n')
        path = (data[0] if data else '')[:200]
        if not re.fullmatch(r'/[A-Za-z0-9/_\-.]*', path) or path.startswith(config.ADMIN_PATH) or path.startswith('/static'):
            return
        ref = ''
        if len(data) > 1 and data[1]:
            h = (urlparse(data[1]).hostname or '').replace('www.', '', 1)
            if h and h != SELF_HOST:
                ref = h[:100]
        key = 'pv:' + hmac_hex('ip:' + client_ip())[:24]
        from .security import rl_blocked, rl_hit
        if rl_blocked(key, 150, 3600):  # a human does not open 150 pages an hour
            return
        rl_hit(key, 3600)
        now = datetime.now(timezone.utc)
        day = now.strftime('%Y-%m-%d')
        low = ua.lower()
        device = 'mobile' if re.search(r'mobile|iphone|android', low) else 'tablet' if re.search(r'ipad|tablet', low) else 'desktop'
        visitor = hmac_hex('%s|%s|%s' % (day, client_ip(), ua))[:16]
        get_db().run('INSERT INTO pageviews (day, ts, path, referrer, device, visitor, js) VALUES (?,?,?,?,?,?,1)',
                     day, int(time.time() * 1000), path, ref, device, visitor)
    except Exception:
        pass  # analytics must never break a page


def purge_old(db, days=400):
    db.run("DELETE FROM pageviews WHERE day < date('now', ?)", '-%d days' % days)
