/* 412 Appliance Repair - tiny progressive enhancement. No third-party scripts. */
(function () {
  'use strict';
  var toggle = document.querySelector('.nav-toggle');
  var nav = document.getElementById('primary-nav');
  if (toggle && nav) {
    toggle.addEventListener('click', function () {
      var open = nav.classList.toggle('open');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && nav.classList.contains('open')) { nav.classList.remove('open'); toggle.setAttribute('aria-expanded', 'false'); toggle.focus(); }
    });
  }

  // Phone number formatting as the user types: (412) 555-0123
  var phone = document.getElementById('phone');
  if (phone) {
    phone.addEventListener('input', function () {
      var d = phone.value.replace(/\D/g, '');
      if (d.length === 11 && d.charAt(0) === '1') d = d.slice(1);
      d = d.slice(0, 10);
      var out = d;
      if (d.length > 6) out = '(' + d.slice(0, 3) + ') ' + d.slice(3, 6) + '-' + d.slice(6);
      else if (d.length > 3) out = '(' + d.slice(0, 3) + ') ' + d.slice(3);
      else if (d.length > 0) out = '(' + d;
      phone.value = out;
    });
  }
  var zip = document.getElementById('zip');
  if (zip) zip.addEventListener('input', function () { zip.value = zip.value.replace(/\D/g, '').slice(0, 5); });

  // Prevent double submits
  document.querySelectorAll('form[data-once]').forEach(function (f) {
    f.addEventListener('submit', function () {
      var b = f.querySelector('button[type=submit]');
      if (b) { b.disabled = true; b.textContent = 'Sending...'; }
    });
  });

  // ---- Motion: scroll progress, reveal, header shadow, back-to-top, live open/closed badge ----
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var bar = document.createElement('div'); bar.className = 'progress'; bar.setAttribute('aria-hidden', 'true'); document.body.appendChild(bar);
  var header = document.querySelector('.site-header');
  var toTop = document.querySelector('.to-top');
  var ticking = false;
  function onScroll() {
    var y = window.pageYOffset, h = document.documentElement.scrollHeight - window.innerHeight;
    bar.style.transform = 'scaleX(' + (h > 0 ? Math.min(1, y / h) : 0) + ')';
    if (header) header.classList.toggle('scrolled', y > 8);
    if (toTop) { if (y > 600) { toTop.hidden = false; requestAnimationFrame(function () { toTop.classList.add('show'); }); } else toTop.classList.remove('show'); }
    ticking = false;
  }
  window.addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(onScroll); } }, { passive: true });
  onScroll();
  if (toTop) toTop.addEventListener('click', function () { window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' }); });

  if (!reduce && 'IntersectionObserver' in window) {
    var targets = document.querySelectorAll('main .section h2, main .sub-lead, main .card, main .steps li, main .gallery figure, main .faq, main .two-col > *, main .cta-band .wrap, main .page-hero .wrap');
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
    targets.forEach(function (el) {
      var sib = el.parentElement ? Array.prototype.indexOf.call(el.parentElement.children, el) : 0;
      el.style.transitionDelay = Math.min(sib, 5) * 70 + 'ms';
      el.classList.add('rv'); io.observe(el);
    });
  }

  // Live "Open now / Closed" badge in Pittsburgh time (Eastern)
  var live = document.querySelector('.live[data-hours]');
  if (live) {
    try {
      var hrs = JSON.parse(live.getAttribute('data-hours'));
      var parts = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', weekday: 'long', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(new Date());
      var g = function (t) { return parts.filter(function (p) { return p.type === t; })[0].value; };
      var day = g('weekday'), mins = parseInt(g('hour'), 10) * 60 + parseInt(g('minute'), 10), open = false, label = '';
      var tm = function (s) { var a = s.split(':'); return parseInt(a[0], 10) * 60 + parseInt(a[1], 10); };
      var fmt = function (s) { var h = parseInt(s.split(':')[0], 10); return (h % 12 || 12) + (h >= 12 ? 'pm' : 'am'); };
      hrs.forEach(function (r) { if (r.days.indexOf(day) > -1 && mins >= tm(r.opens) && mins < tm(r.closes)) { open = true; label = 'Open now \u00b7 until ' + fmt(r.closes); } });
      if (!open) label = 'Closed now \u00b7 request online anytime';
      live.querySelector('b').textContent = label;
      live.classList.toggle('closed', !open);
      live.hidden = false;
    } catch (e) {}
  }


  // Privacy-friendly page-view beacon (no cookies). Counts only real browsers that run JS.
  // Visit any page with ?notrack=1 once to exclude this device (and ?notrack=0 to undo).
  try {
    var q = location.search.match(/[?&]notrack=([01])/);
    if (q) { if (q[1] === '1') localStorage.setItem('notrack', '1'); else localStorage.removeItem('notrack'); }
    var off = localStorage.getItem('notrack') === '1';
    if (!off && !navigator.webdriver && navigator.sendBeacon && document.visibilityState !== 'prerender') {
      setTimeout(function () {
        try { navigator.sendBeacon('/_a', new Blob([location.pathname + '\n' + document.referrer], { type: 'text/plain' })); } catch (e) {}
      }, 1500);
    }
  } catch (e) {}
})();
