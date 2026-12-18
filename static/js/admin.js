/* Admin panel behavior. External file (strict CSP: no inline scripts or handlers). */
(function () {
  'use strict';

  // Confirm destructive actions
  document.addEventListener('submit', function (e) {
    var msg = e.target && e.target.getAttribute && e.target.getAttribute('data-confirm');
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // Strip spaces from OTP codes
  document.querySelectorAll('input[name=code]').forEach(function (i) {
    i.addEventListener('input', function () { i.value = i.value.replace(/[^\d ]/g, ''); });
  });

  var NS = 'http://www.w3.org/2000/svg';
  function el(name, attrs, text) {
    var n = document.createElementNS(NS, name);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (text != null) n.textContent = text;
    return n;
  }

  // Line chart: views / visitors / requests per day
  document.querySelectorAll('[data-chart=series]').forEach(function (box) {
    var data; try { data = JSON.parse(box.getAttribute('data-series')); } catch (e) { return; }
    if (!data || !data.length) return;
    var W = 900, H = 280, L = 40, R = 12, T = 12, B = 28;
    var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'presentation' });
    var max = Math.max(5, Math.max.apply(null, data.map(function (d) { return Math.max(d.views, d.visitors); })));
    var maxReq = Math.max(3, Math.max.apply(null, data.map(function (d) { return d.requests; })));
    var step = (W - L - R) / Math.max(1, data.length - 1);
    var y = function (v, m) { return T + (H - T - B) * (1 - v / m); };
    for (var g = 0; g <= 4; g++) {
      var gy = T + (H - T - B) * g / 4;
      svg.appendChild(el('line', { x1: L, x2: W - R, y1: gy, y2: gy, stroke: '#e5ebf1' }));
      svg.appendChild(el('text', { x: L - 6, y: gy + 4, 'text-anchor': 'end', 'font-size': 11, fill: '#64748b' }, Math.round(max * (1 - g / 4))));
    }
    function line(key, color, m, dash) {
      var pts = data.map(function (d, i) { return (L + i * step).toFixed(1) + ',' + y(d[key], m).toFixed(1); }).join(' ');
      svg.appendChild(el('polyline', { points: pts, fill: 'none', stroke: color, 'stroke-width': 2.5, 'stroke-linejoin': 'round', 'stroke-dasharray': dash || '0' }));
    }
    line('views', '#0f766e', max); line('visitors', '#2563eb', max);
    // Requests are plotted as bars on their own scale (labelled at the top-right).
    data.forEach(function (d, i) {
      if (!d.requests) return;
      var h = (H - T - B) * (d.requests / maxReq) * 0.6;
      var bar = el('rect', { x: L + i * step - 4, y: H - B - h, width: 8, height: h, fill: '#f5a623', rx: 2, opacity: 0.9 });
      bar.appendChild(el('title', {}, d.day + ': ' + d.requests + ' request(s)'));
      svg.appendChild(bar);
    });
    var every = Math.ceil(data.length / 8);
    data.forEach(function (d, i) {
      if (i % every === 0 || i === data.length - 1) svg.appendChild(el('text', { x: L + i * step, y: H - 8, 'text-anchor': 'middle', 'font-size': 11, fill: '#64748b' }, d.day.slice(5)));
      var dot = el('circle', { cx: L + i * step, cy: y(d.views, max), r: 3, fill: '#0f766e' });
      dot.appendChild(el('title', {}, d.day + ': ' + d.views + ' views, ' + d.visitors + ' visitors, ' + d.requests + ' requests'));
      svg.appendChild(dot);
    });
    svg.appendChild(el('text', { x: W - R, y: T + 10, 'text-anchor': 'end', 'font-size': 11, fill: '#8a5a00' }, 'Requests bars: max ' + maxReq + '/day'));
    box.appendChild(svg);
  });

  // Horizontal bars
  document.querySelectorAll('[data-chart=bars]').forEach(function (box) {
    var rows; try { rows = JSON.parse(box.getAttribute('data-bars')); } catch (e) { return; }
    var max = Math.max.apply(null, rows.map(function (r) { return r.value; }).concat([1]));
    rows.forEach(function (r) {
      var row = document.createElement('div'); row.className = 'bar-row';
      var lab = document.createElement('span'); lab.textContent = r.label;
      var track = document.createElement('span'); track.className = 'track';
      var fill = document.createElement('span'); fill.className = 'fill';
      fill.style.width = Math.max(3, Math.round(r.value / max * 100)) + '%'; // CSSOM is allowed by CSP
      track.appendChild(fill);
      var val = document.createElement('b'); val.textContent = r.value;
      row.appendChild(lab); row.appendChild(track); row.appendChild(val);
      box.appendChild(row);
    });
  });
})();
