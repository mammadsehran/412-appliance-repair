import re
import secrets
from datetime import datetime, timezone
from urllib.parse import urlparse

from flask import Blueprint, Response, abort, redirect, render_template, request

from . import config, content, seo
from . import security as sec
from .db import get_db

bp = Blueprint('public', __name__)
B = config.BUSINESS
TIMES = ['Any time', 'Morning (8-12)', 'Afternoon (12-5)', 'Evening (5-7)']
STARTED = datetime.now(timezone.utc).strftime('%Y-%m-%d')
CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
EMAIL_RE = re.compile(r'^[^\s@]{1,64}@[^\s@]{1,255}\.[^\s@]{2,}$')


def clean(s, mx):
    return CTRL.sub('', '' if s is None else str(s)).strip()[:mx]


def page(view, status=200, **data):
    meta = {'noindex': False, 'ogType': 'website'}
    meta.update(data.pop('meta', {}))
    meta['canonical'] = seo.abs_url(meta.get('path', '/'))
    data.setdefault('ld', [])
    return render_template(view + '.html', meta=meta, **data), status


def too_many():
    return page('error', 429, meta={'title': 'Too many requests', 'noindex': True, 'path': '/'}, code=429,
                message='Too many submissions from your connection. Please call us instead.')


def form_limited():
    """6 submissions / hour / visitor (DB-backed so it holds across worker processes)."""
    key = 'form:' + sec.ip_hash()
    if sec.rl_blocked(key, 6, 3600):
        return True
    sec.rl_hit(key, 3600)
    return False


@bp.get('/')
def home():
    db = get_db()
    reviews = db.all("SELECT * FROM reviews WHERE status='approved' ORDER BY created_at DESC LIMIT 3")
    faqs = content.FAQS[:4]
    return page('home', meta={
        'path': '/', 'title': 'Appliance Repair Pittsburgh, PA | 412 Appliance Repair',
        'description': 'Appliance repair in Pittsburgh, PA. Dishwasher, dryer, washer, refrigerator, oven, stove and wine cooler repair. Request a visit online or call today.'},
        services=content.SERVICES, reviews=reviews, stats=seo.review_stats(), faqs=faqs,
        ld=[seo.local_business(), seo.website_ld(), seo.faq_ld(faqs)])


@bp.get('/services')
def services_redirect():
    return redirect('/#services', 301)


@bp.get('/services/<slug>')
def service(slug):
    s = next((x for x in content.SERVICES if x['slug'] == slug), None)
    if not s:
        abort(404)
    like = '%' + s['name'].split(' ')[0] + '%'
    reviews = get_db().all("SELECT * FROM reviews WHERE status='approved' AND (service IS NULL OR service='' OR service LIKE ?) "
                           "ORDER BY created_at DESC LIMIT 3", like)
    return page('service', meta={'path': '/services/' + s['slug'], 'title': s['metaTitle'] + ' | 412 Appliance Repair', 'description': s['metaDesc']},
                s=s, others=[x for x in content.SERVICES if x['slug'] != s['slug']], reviews=reviews,
                ld=[seo.local_business(), seo.service_ld(s), seo.faq_ld(s['faqs']),
                    seo.breadcrumb_ld([{'name': 'Home', 'path': '/'}, {'name': s['name'], 'path': '/services/' + s['slug']}])])


@bp.get('/service-areas')
def areas():
    return page('areas', meta={'path': '/service-areas', 'title': 'Pittsburgh Service Areas | 412 Appliance Repair',
                               'description': '412 Appliance Repair serves Pittsburgh neighborhoods and nearby Allegheny County communities including the South Hills, North Hills and East End.'},
                areas=content.AREAS,
                ld=[seo.local_business(), seo.breadcrumb_ld([{'name': 'Home', 'path': '/'}, {'name': 'Service areas', 'path': '/service-areas'}])])


@bp.get('/about')
def about():
    return page('about', meta={'path': '/about', 'title': 'About 412 Appliance Repair | Pittsburgh Appliance Repair',
                               'description': 'Learn how 412 Appliance Repair works: honest diagnosis, upfront pricing, tidy and on-time appliance repair for homes across Pittsburgh and Allegheny County, PA.'},
                ld=[seo.local_business(), seo.breadcrumb_ld([{'name': 'Home', 'path': '/'}, {'name': 'About', 'path': '/about'}])])


@bp.get('/faq')
def faq():
    return page('faq', meta={'path': '/faq', 'title': 'Appliance Repair FAQ | 412 Appliance Repair Pittsburgh',
                             'description': 'Answers to common questions about appliance repair costs, brands, service areas, warranty and repair-or-replace decisions in Pittsburgh, PA, from 412 Appliance Repair.'},
                faqs=content.FAQS,
                ld=[seo.faq_ld(content.FAQS), seo.breadcrumb_ld([{'name': 'Home', 'path': '/'}, {'name': 'FAQ', 'path': '/faq'}])])


@bp.get('/privacy')
def privacy():
    return page('privacy', meta={'path': '/privacy', 'title': 'Privacy Policy | 412 Appliance Repair',
                                 'description': 'How 412 Appliance Repair collects, uses and protects the information you submit through this website, and how to contact us about your data.'})


@bp.get('/terms')
def terms():
    return page('terms', meta={'path': '/terms', 'title': 'Terms of Use | 412 Appliance Repair',
                               'description': 'Terms of use for the 412 Appliance Repair website: how to use the site, request a repair, and what to expect from quotes and scheduling.'})


# ---------- request form ----------
def form_view(values=None, errors=None, status=200, appliance=''):
    v = {'appliance': appliance}
    v.update(values or {})
    return page('request', status, meta={'path': '/request-repair', 'title': 'Request Repair in Pittsburgh | 412 Appliance Repair',
                                         'description': 'Request an appliance repair visit in Pittsburgh, PA. Tell us the appliance, brand and problem and we will contact you to schedule a diagnosis and quote.'},
                values=v, errors=errors or {}, times=TIMES, options=content.APPLIANCE_OPTIONS, token=sec.public_csrf(),
                ld=[seo.breadcrumb_ld([{'name': 'Home', 'path': '/'}, {'name': 'Request repair', 'path': '/request-repair'}])])


@bp.get('/request-repair')
def request_form():
    q = clean(request.args.get('appliance'), 60)
    return form_view(appliance=q if q in content.APPLIANCE_OPTIONS else '')


@bp.get('/contact')
def contact():
    return redirect('/request-repair', 301)


@bp.post('/request-repair')
def request_submit():
    if form_limited():
        return too_many()
    f = request.form
    v = {'name': clean(f.get('name'), 80), 'phone': clean(f.get('phone'), 30), 'email': clean(f.get('email'), 120),
         'appliance': clean(f.get('appliance'), 60), 'brand': clean(f.get('brand'), 60), 'problem': clean(f.get('problem'), 1500),
         'zip': clean(f.get('zip'), 10), 'preferred_time': clean(f.get('preferred_time'), 40), 'consent': f.get('consent') == 'on'}
    # Bots: honeypot filled -> pretend success; expired / too-fast token -> ask again.
    if f.get('website'):
        return redirect('/request-received', 303)
    if not sec.verify_public_csrf(f.get('_token')):
        return form_view(v, {'form': 'Your session expired. Please submit again.'}, 400)
    if not sec.origin_ok():
        return Response('Forbidden', 403)
    errors = {}
    if len(v['name']) < 2:
        errors['name'] = 'Please enter your name.'
    digits = re.sub(r'\D', '', v['phone'])
    ph = digits[1:] if len(digits) == 11 and digits[0] == '1' else digits
    if len(ph) != 10:
        errors['phone'] = 'Enter a valid 10-digit US phone number.'
    if v['email'] and not EMAIL_RE.match(v['email']):
        errors['email'] = 'That email does not look right.'
    if v['appliance'] not in content.APPLIANCE_OPTIONS:
        errors['appliance'] = 'Please choose an appliance.'
    if len(v['problem']) < 10:
        errors['problem'] = 'Please describe the problem (at least a short sentence).'
    if not re.fullmatch(r'\d{5}', v['zip']):
        errors['zip'] = 'Enter a 5-digit ZIP code.'
    if v['preferred_time'] and v['preferred_time'] not in TIMES:
        v['preferred_time'] = 'Any time'
    if f.get('consent') != 'on':
        errors['consent'] = 'Please confirm so we can contact you about this request.'
    if errors:
        return form_view(v, errors, 422)
    formatted = '(%s) %s-%s' % (ph[:3], ph[3:6], ph[6:])
    ref = 'AM-' + secrets.token_hex(4).upper()
    src = ''
    if request.referrer:
        src = clean(urlparse(request.referrer).path, 200)
    get_db().run("""INSERT INTO requests (ref,name,phone,email,appliance,brand,problem,zip,preferred_time,source_page,ip_hash)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                 ref, v['name'], formatted, v['email'] or None, v['appliance'], v['brand'] or None, v['problem'], v['zip'],
                 v['preferred_time'] or 'Any time', src, sec.ip_hash())
    sec.audit(None, 'request.created', ref, '%s / %s' % (v['appliance'], v['zip']))
    return redirect('/request-received?ref=' + ref, 303)


@bp.get('/request-received')
def received():
    ref = request.args.get('ref', '')
    ref = ref if re.fullmatch(r'AM-[0-9A-F]{8}', ref) else ''
    return page('thanks', meta={'path': '/request-received', 'title': 'Request received | 412 Appliance Repair', 'noindex': True, 'description': ''}, ref=ref)


# ---------- reviews ----------
def reviews_view(values, errors, status, sent):
    rows = get_db().all("SELECT * FROM reviews WHERE status='approved' ORDER BY created_at DESC LIMIT 100")
    return page('reviews', status, meta={'path': '/reviews', 'title': 'Customer Reviews | 412 Appliance Repair Pittsburgh',
                                         'description': 'Read reviews from Pittsburgh customers who used 412 Appliance Repair for dishwasher, washer, dryer, refrigerator and oven repair, or leave your own review.'},
                reviews=rows, stats=seo.review_stats(), token=sec.public_csrf(), values=values, errors=errors, sent=sent,
                options=content.APPLIANCE_OPTIONS,
                ld=[seo.local_business(), seo.breadcrumb_ld([{'name': 'Home', 'path': '/'}, {'name': 'Reviews', 'path': '/reviews'}])])


@bp.get('/reviews')
def reviews():
    return reviews_view({}, {}, 200, request.args.get('sent') == '1')


@bp.post('/reviews')
def reviews_submit():
    if form_limited():
        return too_many()
    f = request.form
    if f.get('website'):
        return redirect('/reviews?sent=1', 303)
    if not sec.origin_ok():
        return Response('Forbidden', 403)
    try:
        rating = int(f.get('rating', ''))
    except ValueError:
        rating = 0
    v = {'author': clean(f.get('author'), 60), 'rating': rating, 'body': clean(f.get('body'), 1200), 'service': clean(f.get('service'), 60)}
    errors = {}
    if not sec.verify_public_csrf(f.get('_token')):
        errors['form'] = 'Your session expired. Please try again.'
    if len(v['author']) < 2:
        errors['author'] = 'Please enter your name.'
    if not 1 <= rating <= 5:
        errors['rating'] = 'Choose a rating from 1 to 5.'
    if len(v['body']) < 15:
        errors['body'] = 'Please write at least a sentence or two.'
    if v['service'] and v['service'] not in content.APPLIANCE_OPTIONS:
        v['service'] = ''
    if errors:
        return reviews_view(v, errors, 422, False)
    get_db().run("INSERT INTO reviews (author,rating,body,service,source,status,ip_hash) VALUES (?,?,?,?, 'website','pending',?)",
                 v['author'], rating, v['body'], v['service'] or None, sec.ip_hash())
    return redirect('/reviews?sent=1', 303)


# ---------- machine files ----------
@bp.post('/_a')
def beacon():
    from . import analytics
    analytics.hit(request)
    return ('', 204)


@bp.get('/robots.txt')
def robots():
    return Response('\n'.join(['User-agent: *', 'Allow: /', 'Disallow: /request-received', '',
                               'Sitemap: ' + seo.abs_url('/sitemap.xml'), '']), mimetype='text/plain')


@bp.get('/sitemap.xml')
def sitemap():
    urls = [('/', '1.0')] + [('/services/' + s['slug'], '0.9') for s in content.SERVICES] + [
        ('/service-areas', '0.7'), ('/about', '0.6'), ('/reviews', '0.6'), ('/faq', '0.6'), ('/request-repair', '0.8'),
        ('/privacy', '0.2'), ('/terms', '0.2')]
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
           '\n'.join('  <url><loc>%s</loc><lastmod>%s</lastmod><priority>%s</priority></url>' % (seo.abs_url(p), STARTED, pr) for p, pr in urls) +
           '\n</urlset>\n')
    return Response(xml, mimetype='application/xml')


@bp.get('/favicon.ico')
def favicon():
    from flask import send_from_directory
    return send_from_directory(seo.STATIC_DIR, 'favicon.ico', max_age=2592000)


@bp.get('/site.webmanifest')
def manifest():
    from flask import send_from_directory
    return send_from_directory(seo.STATIC_DIR, 'site.webmanifest', mimetype='application/manifest+json')
