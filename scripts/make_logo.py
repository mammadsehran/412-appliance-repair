#!/usr/bin/env python3
"""Generates the 412 Appliance Repair logo set into ./logo-draft (for review).
Text is converted to outlines (Poppins Bold / Inter SemiBold, both SIL OFL) so the SVGs render the same everywhere."""
import os, subprocess, sys
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

OUT = os.path.join(os.path.dirname(__file__), '..', 'logo-draft')
os.makedirs(OUT, exist_ok=True)
POPPINS = '/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf'
INTER = '/usr/share/fonts/opentype/inter/Inter-SemiBold.otf'
NAVY, TEAL, AMBER, WHITE, SLATE = '#0f2a43', '#0f766e', '#f5a623', '#ffffff', '#5b6b7a'

_fonts = {}
def font(p):
    if p not in _fonts:
        f = TTFont(p); _fonts[p] = (f, f.getGlyphSet(), f.getBestCmap(), f['head'].unitsPerEm)
    return _fonts[p]

def text_path(fontfile, text, size, x, y, tracking=0.0):
    f, gs, cmap, upm = font(fontfile)
    s = size / upm; cx = x; parts = []
    for ch in text:
        gn = cmap.get(ord(ch), '.notdef')
        pen = SVGPathPen(gs, ntos=lambda v: ('%.2f' % v).rstrip('0').rstrip('.'))
        gs[gn].draw(TransformPen(pen, (s, 0, 0, -s, cx, y)))
        parts.append(pen.getCommands())
        cx += gs[gn].width * s + tracking
    return ' '.join(parts), cx

def mark(shield=NAVY, wrench=WHITE, pulse=AMBER, ring=None, thick=1.0):
    """64x64 mark: shield + wrench + heartbeat line ('medic')."""
    ring_el = f'<path d="M32 6.2 54 13.4V31c0 13.6-9.6 22.6-22 26.8C19.600 53.600 10 44.600 10 31V13.400Z" fill="none" stroke="{ring}" stroke-width="1.2" opacity=".55"/>' if ring else ''
    return f'''<path d="M32 2.500 58 11.500V31c0 16-11.500 26.500-26 31.500C17.500 57.500 6 47 6 31V11.500Z" fill="{shield}"/>{ring_el}
<g transform="translate(32 24.500) rotate(45)">
  <circle cx="0" cy="-8.600" r="9.800" fill="{wrench}"/>
  <rect x="-3.700" y="-21" width="7.400" height="10.600" fill="{shield}"/>
  <rect x="-3.500" y="-3" width="7" height="18.500" rx="3.500" fill="{wrench}"/>
</g>
<path d="M13.500 46.500H23l4-8.500 5.500 17 4.800-12.500 2.400 4H50.500" fill="none" stroke="{pulse}" stroke-width="{3.4*thick}" stroke-linecap="round" stroke-linejoin="round"/>'''

def svg(w, h, body, title='412 Appliance Repair'):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{title}"><title>{title}</title>{body}</svg>\n'

def lockup(dark=False):
    c1, c2, sub = (WHITE, AMBER, '#a9c2d6') if dark else (NAVY, TEAL, SLATE)
    shield = TEAL if dark else NAVY
    d1, x1 = text_path(POPPINS, '412', 31, 76, 39, -0.2)
    d2, x2 = text_path(POPPINS, ' Appliance Repair', 31, x1, 39, -0.2)
    d3, x3 = text_path(INTER, 'PITTSBURGH, PA', 10.500, 77, 59, 2.6)
    w = round(max(x2, x3) + 4)
    body = f'<g transform="translate(0 0)">{mark(shield=shield)}</g><path d="{d1}" fill="{c2}"/><path d="{d2}" fill="{c1}"/><path d="{d3}" fill="{sub}"/>'
    return svg(w, 64, body), w

def write(name, data):
    with open(os.path.join(OUT, name), 'w') as f: f.write(data)

# --- SVG logos ---
mark_svg = svg(64, 64, mark())
write('logo-mark.svg', mark_svg)
lk, lw = lockup(False); write('logo.svg', lk)
lkd, _ = lockup(True); write('logo-dark.svg', lkd)
# Favicon: same mark, slightly heavier pulse so it survives 16px
write('favicon.svg', svg(64, 64, mark(thick=1.25)))

# --- OG image 1200x630 ---
big = mark(shield=TEAL, ring='#ffffff')
t1, xa = text_path(POPPINS, '412', 72, 0, 0, -0.4)
t1b, xb = text_path(POPPINS, ' Appliance Repair', 72, xa, 0, -0.4)
sub, _ = text_path(INTER, 'Appliance repair in Pittsburgh, PA', 36, 0, 0, 0)
lst, _ = text_path(INTER, 'Dishwasher  ·  Dryer  ·  Washer  ·  Refrigerator  ·  Oven  ·  Wine cooler', 21, 0, 0, 0)
og = f'''<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0f2a43"/><stop offset="1" stop-color="#173a5a"/></linearGradient></defs>
<rect width="1200" height="630" fill="url(#g)"/>
<rect x="0" y="600" width="1200" height="30" fill="{AMBER}"/>
<g transform="translate(70 158) scale(4.2)">{big}</g>
<g transform="translate(392 305)"><path d="{t1}" fill="{AMBER}"/><path d="{t1b}" fill="#fff"/></g>
<g transform="translate(396 372)"><path d="{sub}" fill="#cfe0ee"/></g>
<g transform="translate(396 470)"><path d="{lst}" fill="#9cc3e0"/></g>'''
write('og.svg', svg(1200, 630, og))

# --- PNG exports ---
def png(svgname, pngname, w, h=None, bg=None):
    cmd = ['rsvg-convert', '-w', str(w)] + (['-h', str(h)] if h else []) + (['-b', bg] if bg else []) + ['-o', os.path.join(OUT, pngname), os.path.join(OUT, svgname)]
    subprocess.run(cmd, check=True)
png('og.svg', 'og.png', 1200, 630)
png('favicon.svg', 'favicon-16.png', 16); png('favicon.svg', 'favicon-32.png', 32); png('favicon.svg', 'favicon-48.png', 48)
png('favicon.svg', 'icon-192.png', 192); png('favicon.svg', 'icon-512.png', 512)
png('logo.svg', 'logo.png', lw * 4)
# apple-touch-icon: opaque background, padded
tmp = os.path.join(OUT, '_apple.svg')
with open(tmp, 'w') as f: f.write(svg(180, 180, f'<rect width="180" height="180" fill="{NAVY}"/><g transform="translate(24 24) scale(1.9)">{mark(shield=TEAL, ring="#ffffff")}</g>'))
subprocess.run(['rsvg-convert', '-w', '180', '-o', os.path.join(OUT, 'apple-touch-icon.png'), tmp], check=True); os.remove(tmp)
subprocess.run(['convert', os.path.join(OUT, 'favicon-16.png'), os.path.join(OUT, 'favicon-32.png'), os.path.join(OUT, 'favicon-48.png'), os.path.join(OUT, 'favicon.ico')], check=True)
write('site.webmanifest', '{\n  "name": "412 Appliance Repair",\n  "short_name": "412 Appliance Repair",\n  "start_url": "/",\n  "display": "browser",\n  "theme_color": "#0f2a43",\n  "background_color": "#ffffff",\n  "icons": [\n    {"src": "/static/img/brand/icon-192.png", "sizes": "192x192", "type": "image/png"},\n    {"src": "/static/img/brand/icon-512.png", "sizes": "512x512", "type": "image/png"}\n  ]\n}\n')
print('lockup viewBox width', lw, 'ratio', round(lw / 64, 3))
