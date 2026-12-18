import re
import json
import os
import time

from markupsafe import Markup

from . import config
from .db import get_db

B = config.BUSINESS
STATIC_DIR = os.path.join(config.ROOT, 'static')
ROOT_ASSETS = {'favicon.ico', 'site.webmanifest'}


def abs_url(p):
    return config.SITE_URL + (p if p.startswith('/') else '/' + p)


def jsonld(obj):
    s = json.dumps(obj, ensure_ascii=False, separators=(',', ':'))
    return Markup(s.replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026'))


_cache = {}


def has_asset(rel):
    now = time.time()
    c = _cache.get(rel)
    if c and now - c[1] < 30:
        return c[0]
    v = os.path.exists(os.path.join(STATIC_DIR, rel))
    _cache[rel] = (v, now)
    return v


def review_stats():
    r = get_db().one("SELECT COUNT(*) AS n, AVG(rating) AS avg FROM reviews WHERE status='approved'")
    return {'count': r['n'], 'avg': round(r['avg'] * 10) / 10 if r['n'] else 0}


def local_business():
    stats = review_stats()
    addr = {'@type': 'PostalAddress', 'addressLocality': B['city'], 'addressRegion': B['state'], 'addressCountry': 'US'}
    if B['street']:
        addr['streetAddress'] = B['street']
    if B['zip']:
        addr['postalCode'] = B['zip']
    ld = {
        '@context': 'https://schema.org',
        '@type': ['LocalBusiness', 'HomeAndConstructionBusiness'],
        '@id': abs_url('/#business'),
        'name': B['name'],
        'description': 'Appliance repair in Pittsburgh, PA: dishwashers, dryers, refrigerators and freezers, washers, washer/dryer combos, ovens, ranges, stoves and wine coolers.',
        'url': abs_url('/'),
        'telephone': '+1-%s-%s-%s' % ((lambda d: (d[-10:-7], d[-7:-4], d[-4:]))(re.sub(r'\D', '', B['phone']))),
        'email': B['email'],
        'priceRange': '$$',
        'areaServed': [
            {'@type': 'City', 'name': 'Pittsburgh', 'address': {'@type': 'PostalAddress', 'addressRegion': 'PA', 'addressCountry': 'US'}},
            {'@type': 'AdministrativeArea', 'name': 'Allegheny County, PA'}],
        'address': addr,
        'geo': {'@type': 'GeoCoordinates', 'latitude': B['lat'], 'longitude': B['lng']},
        'openingHoursSpecification': [
            {'@type': 'OpeningHoursSpecification', 'dayOfWeek': h['days'], 'opens': h['opens'], 'closes': h['closes']} for h in B['hours']],
    }
    if has_asset('img/brand/logo.png') or has_asset('img/brand/logo.svg'):
        ld['logo'] = abs_url('/static/img/brand/logo.png' if has_asset('img/brand/logo.png') else '/static/img/brand/logo.svg')
    if has_asset('img/brand/og.png'):
        ld['image'] = abs_url('/static/img/brand/og.png')
    if B['sameAs']:
        ld['sameAs'] = B['sameAs']
    # Ratings are published only when they come from real, approved reviews.
    if stats['count'] >= 1:
        ld['aggregateRating'] = {'@type': 'AggregateRating', 'ratingValue': stats['avg'], 'reviewCount': stats['count'],
                                 'bestRating': 5, 'worstRating': 1}
    return ld


def service_ld(s):
    return {'@context': 'https://schema.org', '@type': 'Service', 'serviceType': s['name'],
            'name': '%s in %s, %s' % (s['name'], B['city'], B['state']), 'description': s['metaDesc'],
            'url': abs_url('/services/' + s['slug']), 'provider': {'@id': abs_url('/#business')},
            'areaServed': {'@type': 'City', 'name': B['city']}}


def faq_ld(faqs):
    return {'@context': 'https://schema.org', '@type': 'FAQPage',
            'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faqs]}


def breadcrumb_ld(items):
    return {'@context': 'https://schema.org', '@type': 'BreadcrumbList',
            'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': it['name'], 'item': abs_url(it['path'])}
                                for i, it in enumerate(items)]}


def website_ld():
    return {'@context': 'https://schema.org', '@type': 'WebSite', '@id': abs_url('/#website'), 'url': abs_url('/'),
            'name': B['name'], 'publisher': {'@id': abs_url('/#business')}}
