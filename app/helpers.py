"""Template helpers shared by public and admin pages."""
import re
import time
from datetime import datetime, timezone

from markupsafe import Markup, escape

from . import config, seo
from .content import SERVICES, APPLIANCE_BY_SLUG

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo('America/New_York')
except Exception:  # tz database missing -> UTC
    TZ = timezone.utc

PHOTO_EXT = ('webp', 'jpg', 'jpeg', 'png')


def find_photo(slot):
    if not re.fullmatch(r'[a-z0-9-]+', slot or ''):
        return None
    for ext in PHOTO_EXT:
        rel = 'img/photos/%s.%s' % (slot, ext)
        if seo.has_asset(rel):
            return '/static/' + rel
    return None


def photo(slot, alt, ratio='4/3', eager=False, required=False):
    src = find_photo(slot)
    if src:
        loading = 'fetchpriority="high"' if eager else 'loading="lazy"'
        return Markup('<img class="photo" src="%s" alt="%s" %s decoding="async" width="1200" height="900" data-ratio="%s">'
                      % (src, escape(alt), loading, escape(ratio)))
    if not required:
        return Markup('')
    hint = '' if config.IS_PROD else '<small>Add your real photo: static/img/photos/%s.jpg</small>' % escape(slot)
    return Markup('<div class="ph" data-ratio="%s" role="img" aria-label="%s"><div><svg class="ic" aria-hidden="true">'
                  '<use href="#i-wrench"/></svg>%s</div></div>' % (escape(ratio), escape(alt), hint))


def gallery_photos():
    out = []
    for i in range(1, 7):
        src = find_photo('work-%d' % i)
        if src:
            out.append({'html': Markup('<img class="photo" src="%s" alt="Appliance repair job in Pittsburgh, photo %d" loading="lazy" '
                                       'decoding="async" width="800" height="600" data-ratio="4/3">' % (src, i))})
    return out


def stars(n):
    n = int(n or 0)
    h = '<span class="stars" role="img" aria-label="%d out of 5 stars">' % n
    for i in range(1, 6):
        h += '<svg class="ic%s" aria-hidden="true"><use href="#i-star"/></svg>' % (' off' if i > n else '')
    return Markup(h + '</span>')


def fmt_dt(s):
    if not s:
        return ''
    try:
        d = datetime.strptime(str(s)[:19], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
    except ValueError:
        return s
    return _fmt(d)


def ts_dt(ms):
    try:
        return _fmt(datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc))
    except (TypeError, ValueError):
        return ''


def _fmt(d):
    d = d.astimezone(TZ)
    h = d.hour % 12 or 12
    return '%s %d, %d, %d:%02d %s' % (d.strftime('%b'), d.day, d.year, h, d.minute, 'PM' if d.hour >= 12 else 'AM')


def digits(s):
    return re.sub(r'\D', '', str(s or ''))


def warnrow(action):
    return bool(re.search(r'failed|forbidden|csrf|blocked', str(action or '')))


def register(app):
    app.jinja_env.filters.update(ts_dt=ts_dt, digits=digits, warnrow=warnrow)

    @app.context_processor
    def _globals():
        return dict(
            B=config.BUSINESS, abs=seo.abs_url, jsonld=seo.jsonld, hasAsset=seo.has_asset, assetV=app.config['ASSET_V'],
            services_nav=SERVICES, photo=photo, findPhoto=find_photo, galleryPhotos=gallery_photos, stars=stars,
            applianceFor=lambda slug: APPLIANCE_BY_SLUG.get(slug, ''), fmtDT=fmt_dt,
            year=datetime.now().year,
        )
