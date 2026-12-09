/* deck runtime: navigation, numbering, speaker notes, presenter view.
   Shared by every theme. deck.py injects it in place of the template's <script>;
   each template keeps an identical copy so it still works when opened on its own.
   URL options: #8 (open slide 8) · ?static (no transitions) · ?sheet (contact sheet) */
(function(){
  var Q = new URLSearchParams(location.search);
  var root = document.documentElement;
  if (Q.has('static') || Q.has('qa')) root.classList.add('static');
  if (Q.has('sheet')) root.classList.add('static', 'sheet');

  var UI = {
    en:{prev:'Previous', next:'Next', hint:'← → navigate · F fullscreen · S speaker view · P print / PDF',
        slide:'Slide', notes:'Notes', none:'(no notes)', upnext:'Next', end:'End of the deck', blocked:'Allow pop-ups to open the speaker view.'},
    fr:{prev:'Précédent', next:'Suivant', hint:'← → naviguer · F plein écran · S vue orateur · P imprimer / PDF',
        slide:'Diapositive', notes:'Notes', none:'(pas de notes)', upnext:'Suivante', end:'Fin de la présentation', blocked:'Autorisez les pop-ups pour ouvrir la vue orateur.'}
  };
  var T = UI[(root.lang || 'en').slice(0, 2).toLowerCase()] || UI.en;
  var WPM = parseFloat((document.querySelector('meta[name="deck-wpm"]') || {}).content) || 130;

  var slides = Array.prototype.slice.call(document.querySelectorAll('#stage > .slide'));
  var N = slides.length, i = 0;
  var pad = function(k){ return (k < 10 ? '0' : '') + k; };
  var $ = function(id){ return document.getElementById(id); };

  // numbering is computed, never typed: .snum -> "07", .pageno -> "07 / 22"
  slides.forEach(function(sl, k){
    sl.setAttribute('role', 'group');
    sl.setAttribute('aria-roledescription', 'slide');
    sl.setAttribute('aria-label', T.slide + ' ' + (k + 1) + ' / ' + N);
    Array.prototype.forEach.call(sl.querySelectorAll('.snum'), function(e){ e.textContent = pad(k + 1); });
    Array.prototype.forEach.call(sl.querySelectorAll('.pageno'), function(e){ e.textContent = pad(k + 1) + ' / ' + pad(N); });
  });
  if ($('tot')) $('tot').textContent = N;
  if ($('prev')) $('prev').setAttribute('aria-label', T.prev);
  if ($('next')) $('next').setAttribute('aria-label', T.next);
  if ($('nav')) $('nav').setAttribute('aria-label', T.slide);
  if ($('hint')) $('hint').textContent = T.hint;
  if (root.classList.contains('sheet')) return;

  var stage = $('stage');
  function fit(){ stage.style.setProperty('--s', Math.min(window.innerWidth / 1280, window.innerHeight / 720)); }

  // ---------- speaker notes ----------
  function notesOf(k){ var a = slides[k] && slides[k].querySelector('aside.notes'); return a ? a.innerHTML.trim() : ''; }
  function titleOf(k){
    var sl = slides[k]; if (!sl) return T.end;
    var h = sl.querySelector('h1, h2, h3');
    if (h) { h = h.cloneNode(true); Array.prototype.forEach.call(h.querySelectorAll('br'), function(b){ b.replaceWith(' '); }); return h.textContent.replace(/\s+/g, ' ').trim(); }
    var im = sl.querySelector('img[alt]'); return im ? im.alt : T.slide + ' ' + (k + 1);
  }
  function seconds(k){
    var a = slides[k] && slides[k].querySelector('aside.notes'); if (!a) return 0;
    var c = a.cloneNode(true); Array.prototype.forEach.call(c.querySelectorAll('.cue'), function(e){ e.remove(); });
    var w = c.textContent.trim().split(/\s+/).filter(Boolean).length;
    return Math.round(w / WPM * 60);
  }
  var pv = null, t0 = Date.now(), tSlide = Date.now();
  var PV_CSS = 'body{margin:0;font:18px/1.5 system-ui,sans-serif;background:#1d1d1f;color:#eee;display:grid;grid-template-rows:auto 1fr auto;height:100vh}' +
    'header,footer{padding:10px 20px;background:#2b2b2e;display:flex;gap:24px;align-items:baseline}' +
    'header b{font-size:22px}.clock{margin-left:auto;font:600 28px/1 ui-monospace,monospace}' +
    'main{padding:18px 26px;overflow:auto;font-size:24px;line-height:1.55}main p{margin:0 0 .7em}' +
    '.cue{display:inline-block;background:#f4a52a;color:#111;font-size:16px;font-weight:700;padding:1px 8px;border-radius:4px;margin:0 4px}' +
    '.sp{color:#f4a52a;font-weight:700}.dim{color:#999}';
  function fmt(s){ s = Math.max(0, Math.round(s)); return Math.floor(s / 60) + ':' + pad(s % 60); }
  function shell(d){
    d.open();
    d.write('<!doctype html><html lang="' + (root.lang || 'en') + '"><head><meta charset="utf-8"><title>' + T.notes +
      ' · ' + document.title + '</title><style>' + PV_CSS + '</style></head><body><header><span id="h"></span>' +
      '<span class="clock" id="c"></span></header><main id="m"></main><footer id="f"></footer></body></html>');
    d.close();
  }
  function paintInto(d){
    var sp = slides[i].getAttribute('data-speaker');
    d.getElementById('h').innerHTML = '<b>' + pad(i + 1) + ' / ' + pad(N) + '</b><span>' + titleOf(i) + '</span>' +
      (sp ? '<span class="sp">' + sp + '</span>' : '') + '<span class="dim">≈ ' + fmt(seconds(i)) + '</span>';
    d.getElementById('m').innerHTML = notesOf(i) || '<p class="dim">' + T.none + '</p>';
    d.getElementById('f').innerHTML = '<span class="dim">' + T.upnext + '</span><span>' + titleOf(i + 1) + '</span>';
  }
  function paint(){ if (pv && !pv.closed) paintInto(pv.document); }
  var timer = null;
  function tick(){
    if (!pv || pv.closed) { clearInterval(timer); timer = null; return; }
    var c = pv.document.getElementById('c');
    if (c) c.textContent = fmt((Date.now() - tSlide) / 1000) + '  ·  ' + fmt((Date.now() - t0) / 1000);
  }
  function presenter(){
    if (pv && !pv.closed) { pv.focus(); return; }
    pv = window.open('', 'deck-presenter', 'width=960,height=620');
    if (!pv) { alert(T.blocked); return; }
    shell(pv.document);
    pv.document.addEventListener('keydown', key);
    t0 = Date.now(); paint(); tick();
    timer = timer || setInterval(tick, 1000);
  }

  // ---------- navigation ----------
  function show(n){
    var prev = i;
    i = Math.max(0, Math.min(N - 1, n));
    slides.forEach(function(sl, k){ sl.classList.toggle('active', k === i); sl.setAttribute('aria-hidden', k === i ? 'false' : 'true'); });
    if ($('cur')) $('cur').textContent = i + 1;
    if ($('progress')) $('progress').style.width = (N > 1 ? i / (N - 1) * 100 : 100) + '%';
    if (location.hash !== '#' + (i + 1)) history.replaceState(null, '', location.search + '#' + (i + 1));
    if (prev !== i) tSlide = Date.now();
    paint();
  }
  function next(){ show(i + 1); } function prev(){ show(i - 1); }
  function key(e){
    var k = e.key;
    if (k === 'ArrowRight' || k === 'PageDown' || k === ' ') { e.preventDefault(); next(); }
    else if (k === 'ArrowLeft' || k === 'PageUp') { e.preventDefault(); prev(); }
    else if (k === 'Home') show(0); else if (k === 'End') show(N - 1);
    else if (k === 'f' || k === 'F') {
      if (!document.fullscreenElement) { root.requestFullscreen && root.requestFullscreen(); }
      else { document.exitFullscreen && document.exitFullscreen(); }
    }
    else if (k === 's' || k === 'S') { e.preventDefault(); presenter(); }
    else if (k === 'p' || k === 'P') { e.preventDefault(); window.print(); }
  }
  document.addEventListener('keydown', key);
  if ($('next')) $('next').addEventListener('click', next);
  if ($('prev')) $('prev').addEventListener('click', prev);
  stage.addEventListener('click', function(e){ if (e.target.closest('#nav, a, button')) return; next(); });
  window.addEventListener('resize', fit);
  window.addEventListener('hashchange', function(){ var h = parseInt(location.hash.slice(1), 10); if (h) show(h - 1); });
  window.addEventListener('beforeunload', function(){ if (pv && !pv.closed) pv.close(); });
  // small API, for scripts and tests: deck.go(7), deck.speakerView(doc) paints the speaker view into a document
  window.deck = {count: N, go: function(n){ show(n - 1); }, current: function(){ return i + 1; },
    speakerView: function(d){ shell(d); paintInto(d); }};
  fit();
  var start = parseInt((location.hash || '').slice(1), 10);
  show(start ? start - 1 : 0);
})();
