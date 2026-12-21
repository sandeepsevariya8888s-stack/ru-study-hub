(function () {
  var root = document.documentElement;
  function setLang(l) {
    root.setAttribute('data-lang', l);
    try { localStorage.setItem('ruLang', l); } catch (e) {}
    document.querySelectorAll('[data-set-lang]').forEach(function (b) {
      b.setAttribute('aria-pressed', b.getAttribute('data-set-lang') === l ? 'true' : 'false');
    });
  }
  document.querySelectorAll('[data-set-lang]').forEach(function (b) {
    b.addEventListener('click', function () { setLang(b.getAttribute('data-set-lang')); });
  });
  setLang(root.getAttribute('data-lang') || 'hi');

  // Instant search
  var q = document.getElementById('q'), out = document.getElementById('results'), idx = null;
  function norm(s) { return (s || '').toLowerCase().normalize('NFKC').replace(/[^\p{L}\p{N}\s]/gu, ' '); }
  function load(cb) {
    if (idx) return cb();
    fetch('/search-index.json').then(function (r) { return r.json(); }).then(function (d) {
      idx = d.map(function (x) { x.s = norm(x.t + ' ' + x.h + ' ' + x.k); return x; }); cb();
    }).catch(function () { idx = []; cb(); });
  }
  function esc(s) { return s.replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function run() {
    var terms = norm(q.value).split(/\s+/).filter(Boolean);
    if (!terms.length) { out.innerHTML = ''; return; }
    var hits = idx.map(function (x) {
      var score = 0;
      terms.forEach(function (t) { if (x.s.indexOf(t) > -1) score += (x.g === 'guide' ? 3 : x.g === 'official' ? 1 : 2); else score -= 5; });
      return { x: x, score: score };
    }).filter(function (h) { return h.score > 0; }).sort(function (a, b) { return b.score - a.score; }).slice(0, 8);
    out.innerHTML = hits.length ? hits.map(function (h) {
      var ext = /^https?:/.test(h.x.u);
      var label = root.getAttribute('data-lang') === 'hi' && h.x.h ? h.x.h : h.x.t;
      return '<li role="option"><a href="' + esc(h.x.u) + '"' + (ext ? ' rel="noopener"' : '') + '>' + esc(label) +
        (ext ? ' <span class="tag ext">official &#8599;</span>' : '') + '</a></li>';
    }).join('') : '<li class="muted">' + (root.getAttribute('data-lang') === 'hi' ? 'कुछ नहीं मिला। दूसरा शब्द आज़माएँ।' : 'No match. Try another word.') + '</li>';
  }
  if (q) {
    q.addEventListener('focus', function () { load(function () {}); });
    q.addEventListener('input', function () { load(run); });
    var pre = new URLSearchParams(location.search).get('q');
    if (pre) { q.value = pre; load(run); }
  }

  // CGPA -> percentage (factor chosen by the student; RU-specific factor must come from their marksheet/ordinance)
  var f = document.getElementById('cgpa-form');
  if (f) {
    f.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var c = parseFloat(f.cgpa.value), m = parseFloat(f.factor.value), r = document.getElementById('cgpa-out');
      if (isNaN(c) || c < 0 || c > 10 || isNaN(m) || m <= 0) { r.textContent = root.getAttribute('data-lang') === 'hi' ? 'CGPA 0 से 10 के बीच और सही गुणांक डालें।' : 'Enter a CGPA between 0 and 10 and a valid factor.'; return; }
      var pct = Math.round(c * m * 100) / 100;
      r.textContent = (root.getAttribute('data-lang') === 'hi' ? 'अनुमानित प्रतिशत: ' : 'Estimated percentage: ') + pct + '%';
    });
  }
})();
