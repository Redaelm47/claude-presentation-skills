/* Automatic layout checks, run inside the page by deck.py (headless Chrome, --dump-dom).
   Works on a deck (one frame per .slide) or on a single canvas page (the body is the frame).
   Writes its findings as JSON into <pre id="qa-report">. Nothing here replaces looking at
   the screenshots: it points at the slides to look at first.
   Mark an element with class "qa-ok" to silence the checks on it (deliberate overlap). */
(function(){
  var out = [];
  function add(frame, level, kind, msg, el){
    var txt = el ? (el.textContent || el.getAttribute('alt') || '').replace(/\s+/g, ' ').trim().slice(0, 60) : '';
    out.push({slide: frame, level: level, kind: kind, msg: msg, text: txt});
  }
  function ignored(el){ return !!el.closest('aside.notes, .qa-ok, #defs-svg, script, style, marker, defs, clipPath, mask, title'); }
  function inter(a, b, pad){
    pad = pad || 0;
    return Math.min(a.right, b.right) - Math.max(a.left, b.left) > pad &&
           Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > pad;
  }
  function inside(r, o, tol){ return r.left >= o.left - tol && r.right <= o.right + tol && r.top >= o.top - tol && r.bottom <= o.bottom + tol; }

  // ---- colors ----
  function parseColor(s){
    if (!s || s === 'none' || s === 'transparent') return null;
    var m = s.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(/[ ,\/]+/).filter(Boolean).map(parseFloat);
    return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1};
  }
  function lum(c){
    function ch(v){ v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }
    return 0.2126 * ch(c.r) + 0.7152 * ch(c.g) + 0.0722 * ch(c.b);
  }
  function ratio(a, b){ var x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); }
  function blend(top, under){
    var a = top.a; return {r: top.r * a + under.r * (1 - a), g: top.g * a + under.g * (1 - a), b: top.b * a + under.b * (1 - a), a: 1};
  }
  // colour painted under point (x, y), below element `el`
  function backgroundAt(el, x, y){
    var stack = document.elementsFromPoint(x, y), k = stack.indexOf(el), layers = [];
    for (var j = k + 1; j < stack.length; j++) {
      var e = stack[j]; if (e === el || e.contains(el) && e.tagName === 'text') continue;
      if (e.tagName === 'IMG' || e.tagName === 'image' || e.tagName === 'CANVAS' || e.tagName === 'VIDEO') return null; // unknown pixels
      var cs = getComputedStyle(e), c;
      if (e instanceof SVGElement) {
        if (/^(svg|g|text|tspan|line|polyline)$/.test(e.tagName)) continue;   // lines paint a stroke, not a background
        c = parseColor(cs.fill); if (c) c.a *= parseFloat(cs.fillOpacity) * parseFloat(cs.opacity);
      } else {
        if (cs.backgroundImage && cs.backgroundImage !== 'none') return null;
        c = parseColor(cs.backgroundColor); if (c) c.a *= parseFloat(cs.opacity);
      }
      if (c && c.a > 0.02) { layers.push(c); if (c.a >= 0.99) break; }
    }
    var base = {r: 255, g: 255, b: 255, a: 1};
    for (var q = layers.length - 1; q >= 0; q--) base = layers[q].a >= 0.99 ? layers[q] : blend(layers[q], base);
    return base;
  }

  // ---- text boxes: one rect per rendered line ----
  function textBoxes(frame){
    var boxes = [], seen = new Set();
    var walker = document.createTreeWalker(frame, NodeFilter.SHOW_TEXT, null);
    var node;
    while ((node = walker.nextNode())) {
      var el = node.parentElement;
      if (!el || !node.nodeValue.trim() || ignored(el)) continue;
      if (el instanceof SVGElement) {
        var t = el.closest('text'); if (!t || seen.has(t)) continue; seen.add(t);
        var r = t.getBoundingClientRect(); if (r.width && r.height) boxes.push({el: t, r: r, svg: true});
        continue;
      }
      var range = document.createRange(); range.selectNodeContents(node);
      Array.prototype.forEach.call(range.getClientRects(), function(r){ if (r.width > 1 && r.height > 1) boxes.push({el: el, r: r, svg: false}); });
    }
    return boxes;
  }
  function related(a, b){ return a === b || a.contains(b) || b.contains(a); }
  // screen box of the clip-path applied to a shape (or an ancestor), if any
  function clipBox(g){
    var host = g.closest('[clip-path]'); if (!host) return null;
    var id = (host.getAttribute('clip-path').match(/#([^)"']+)/) || [])[1];
    var cp = id && document.getElementById(id), shape = cp && cp.querySelector('rect, circle, path, polygon');
    if (!shape) return null;
    var b = shape.getBBox(), m = host.getScreenCTM(); if (!m) return null;
    var xs = [b.x, b.x + b.width], ys = [b.y, b.y + b.height], X = [], Y = [];
    xs.forEach(function(x){ ys.forEach(function(y){ X.push(m.a * x + m.c * y + m.e); Y.push(m.b * x + m.d * y + m.f); }); });
    return {left: Math.min.apply(null, X), right: Math.max.apply(null, X), top: Math.min.apply(null, Y), bottom: Math.max.apply(null, Y)};
  }
  function hasHalo(el){
    var cs = getComputedStyle(el);
    return /stroke/.test(cs.paintOrder || '') && cs.stroke !== 'none' && parseFloat(cs.strokeWidth) >= 3;
  }

  function checkFrame(frame, n, R){
    var boxes = textBoxes(frame);

    // 1. text leaving the frame, or clipped by a container with overflow hidden
    boxes.forEach(function(b){
      if (!inside(b.r, R, 1.5)) { add(n, 'error', 'overflow', 'text goes past the edge of the slide', b.el); return; }
      if (b.svg) {
        var svg = b.el.ownerSVGElement, sr = svg && svg.getBoundingClientRect();
        if (sr && !inside(b.r, sr, 1.5) && getComputedStyle(svg).overflow !== 'visible') add(n, 'error', 'clipped', 'SVG text cut by the edge of its viewBox', b.el);
        return;
      }
      for (var a = b.el.parentElement; a && a !== frame.parentElement; a = a.parentElement) {
        var ov = getComputedStyle(a); if (ov.overflow === 'visible' && ov.overflowX === 'visible' && ov.overflowY === 'visible') continue;
        if (!inside(b.r, a.getBoundingClientRect(), 1.5)) { add(n, 'error', 'clipped', 'text cut by a container (overflow hidden)', b.el); break; }
      }
    });

    // 2. two text boxes on top of each other
    var reported = new Set();
    for (var x = 0; x < boxes.length; x++) for (var y = x + 1; y < boxes.length; y++) {
      var A = boxes[x], B = boxes[y];
      if (related(A.el, B.el) || !inter(A.r, B.r, 2)) continue;
      // HTML line boxes include half-leading: compare the inner 60 % of their height
      var shrink = function(b){ var h = b.svg ? b.r.height * 0.15 : b.r.height * 0.2; return {left: b.r.left, right: b.r.right, top: b.r.top + h, bottom: b.r.bottom - h}; };
      if (!inter(shrink(A), shrink(B), 1)) continue;
      var key = [A.el, B.el].map(function(e){ return e.textContent.slice(0, 20); }).join('|');
      if (reported.has(key)) continue; reported.add(key);
      add(n, 'error', 'overlap', 'text overlaps "' + B.el.textContent.replace(/\s+/g, ' ').trim().slice(0, 30) + '"', A.el);
    }

    // 3. a stroked line or path running through SVG text (labels without a halo)
    var svgText = boxes.filter(function(b){ return b.svg && !hasHalo(b.el); });
    if (svgText.length) Array.prototype.forEach.call(frame.querySelectorAll('line, polyline, path, polygon'), function(g){
      if (ignored(g) || !g.getTotalLength) return;
      var cs = getComputedStyle(g); if (cs.stroke === 'none' || parseFloat(cs.strokeWidth) === 0 || cs.visibility === 'hidden') return;
      var len; try { len = g.getTotalLength(); } catch (e) { return; }
      var m = g.getScreenCTM(); if (!m || !len) return;
      var clip = clipBox(g);
      var hit = new Set();
      for (var s = 0; s <= len; s += 3) {
        var p = g.getPointAtLength(s), X = m.a * p.x + m.c * p.y + m.e, Y = m.b * p.x + m.d * p.y + m.f;
        if (clip && (X < clip.left || X > clip.right || Y < clip.top || Y > clip.bottom)) continue;
        svgText.forEach(function(b){
          if (hit.has(b.el) || g.parentNode === b.el) return;
          var h = b.r.height * 0.25;
          if (X > b.r.left + 1 && X < b.r.right - 1 && Y > b.r.top + h && Y < b.r.bottom - h) hit.add(b.el);
        });
      }
      hit.forEach(function(t){ add(n, 'error', 'crossed', 'a line runs through this label (move it or give it a halo: class ch-val)', t); });
    });

    // 4. contrast between text and what is painted under it
    var pairs = {};
    boxes.forEach(function(b){
      var cs = getComputedStyle(b.el);
      var fg = parseColor(b.svg ? cs.fill : cs.color); if (!fg || fg.a < 0.05) return;
      var cx = (b.r.left + b.r.right) / 2, cy = (b.r.top + b.r.bottom) / 2;
      if (cx < 0 || cy < 0 || cx > innerWidth || cy > innerHeight) return;
      var bg = backgroundAt(b.el, cx, cy); if (!bg) return;
      fg.a *= parseFloat(cs.opacity); if (fg.a < 1) fg = blend(fg, bg);
      var r = ratio(fg, bg), size = parseFloat(cs.fontSize), bold = parseInt(cs.fontWeight, 10) >= 600;
      var large = size >= 24 || (bold && size >= 18.5);
      var level = r < 2 ? 'error' : (r < (large ? 2.5 : 3) ? 'warn' : null);
      if (!level) return;
      var k = level + Math.round(r * 10) + b.el.tagName;
      if (pairs[k]) return; pairs[k] = 1;
      add(n, level, 'contrast', 'contrast ' + r.toFixed(2) + ':1 between text and background', b.el);
    });

    // 5. titles: more than three lines, or a single word alone on the last line
    Array.prototype.forEach.call(frame.querySelectorAll('h1, h2'), function(h){
      if (ignored(h)) return;
      var lines = [], w = document.createTreeWalker(h, NodeFilter.SHOW_TEXT, null), t;
      while ((t = w.nextNode())) {
        var re = /\S+/g, m;
        while ((m = re.exec(t.nodeValue))) {
          var rg = document.createRange(); rg.setStart(t, m.index); rg.setEnd(t, m.index + m[0].length);
          var rr = rg.getClientRects()[0]; if (!rr) continue;
          var top = Math.round(rr.top / 4), last = lines[lines.length - 1];
          if (last && Math.abs(last.top - top) <= 2) last.words++; else lines.push({top: top, words: 1});
        }
      }
      if (lines.length > 3) add(n, 'warn', 'title', 'title on ' + lines.length + ' lines: shorten it', h);
      else if (lines.length > 1 && lines[lines.length - 1].words === 1) add(n, 'warn', 'title', 'one word alone on the last line of the title', h);
    });

    // 6. content rules
    Array.prototype.forEach.call(frame.querySelectorAll('ul, ol'), function(l){
      if (!ignored(l) && l.children.length > 4) add(n, 'warn', 'bullets', l.children.length + ' bullets (max 4)', l);
    });
    Array.prototype.forEach.call(frame.querySelectorAll('img'), function(im){
      if (ignored(im)) return;
      var alt = (im.getAttribute('alt') || '').trim();
      if (!alt || /^(image|img|picture|visual|cover|section)\b/i.test(alt)) add(n, 'warn', 'a11y', 'image without a meaningful alt text', im);
      if (!im.complete || !im.naturalWidth) add(n, 'error', 'image', 'image did not load', im);
    });
    Array.prototype.forEach.call(frame.querySelectorAll('svg'), function(s){
      if (ignored(s) || s.closest('svg') !== s) return;
      var bb = s.getBoundingClientRect(); if (bb.width < 200 || bb.height < 120) return;
      if (!s.getAttribute('aria-label') && !s.querySelector('title') && s.getAttribute('aria-hidden') !== 'true')
        add(n, 'info', 'a11y', 'figure without aria-label', s);
    });
  }

  // text that is visible in the deck (no scripts, styles or speaker notes)
  function visibleText(){
    var parts = [], w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null), t;
    while ((t = w.nextNode())) { if (t.parentElement && !ignored(t.parentElement) && t.parentElement.closest('#stage, body')) parts.push(t.nodeValue); }
    Array.prototype.forEach.call(document.querySelectorAll('[alt], [aria-label]'), function(e){
      if (!ignored(e)) parts.push(e.getAttribute('alt') || '', e.getAttribute('aria-label') || '');
    });
    return parts.join('\n');
  }

  function run(){
    var slides = Array.prototype.slice.call(document.querySelectorAll('#stage > .slide'));
    if (slides.length) {
      slides.forEach(function(sl, k){
        slides.forEach(function(o){ o.classList.toggle('active', o === sl); });
        if (sl.classList.contains('bleed') && !sl.querySelector('h1, h2, ul, svg, table')) {
          var im = sl.querySelector('img');
          if (im && (!im.complete || !im.naturalWidth)) add(k + 1, 'error', 'image', 'image did not load', im);
          if (im && !(im.getAttribute('alt') || '').trim()) add(k + 1, 'warn', 'a11y', 'image without a meaningful alt text', im);
          return;
        }
        checkFrame(sl, k + 1, sl.getBoundingClientRect());
      });
      slides.forEach(function(o, k){ o.classList.toggle('active', k === 0); });
    } else {
      var de = document.documentElement.getBoundingClientRect();   // canvases set html to 1920x1080
      checkFrame(document.body, 1, {left: 0, top: 0, right: de.width || innerWidth, bottom: de.height || innerHeight});
    }
    var txt = visibleText();
    var ph = txt.match(/\{\{[^}]*\}\}|\/\*FONTS\*\//g);
    if (ph) add(0, 'error', 'placeholder', 'placeholder left: ' + ph.slice(0, 5).join(' '));
    var dashes = txt.match(/.{0,25}[—–].{0,25}/g);
    if (dashes) dashes.slice(0, 8).forEach(function(d){ add(0, 'error', 'dash', 'em or en dash in visible text: "' + d.trim() + '"'); });

    var pre = document.createElement('pre'); pre.id = 'qa-report'; pre.style.display = 'none';
    pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  function start(){ (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(function(){ setTimeout(run, 60); }); }
  if (document.readyState === 'complete') start(); else window.addEventListener('load', start);
})();
