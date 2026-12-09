/* Eumolpus runtime: lays out the slides of a lesson and puts the page into the exact state of any
 * point in time. Preview (Studio) and render (headless Chromium) use the same code, so what the
 * timeline shows is what the video shows.
 *
 *   eumolpus.ready            Promise, resolves when fonts, images and animations are set up
 *   eumolpus.seek(t)          show time t (seconds); returns a key that changes only when the frame does
 *   eumolpus.duration         length of the lesson
 *   eumolpus.cssAnimations()  the lesson's own CSS animations, for the timeline
 *   eumolpus.layoutReport()   elements outside the stage, clipped, with tiny text or touching the edge
 *                              (each checked when it is fully in)
 *   eumolpus.elementAt(x, y)  element key under a stage point (preview selection)
 *   eumolpus.highlight(key)   outline an element (preview), null to clear
 *   eumolpus.rectOf(key)      where an element is on the stage now ({x, y, w, h}), or null
 *   eumolpus.missingSlides()  numbers of slides the browser never built (e.g. inside <noscript>): they'd be blank
 *
 * Each slide gets a layer above it (marks, focus dimming) that moves with the slide, so slide
 * transitions, camera moves and marks compose. Marks and the camera are measured at the moment they
 * are shown, so they follow elements that move (CSS animations, entrances).
 *
 * Injected by Eumolpus; lessons never include it themselves. No dependencies.
 */
(() => {
  'use strict';
  const CFG = window.__EUMOLPUS__ || {};
  const TL = CFG.timeline;
  const [W, H] = TL.size;
  const SVGNS = 'http://www.w3.org/2000/svg';
  const clamp01 = (x) => (x < 0 ? 0 : x > 1 ? 1 : x);
  const easeOutQuint = (p) => 1 - Math.pow(1 - p, 5);
  const easeInOut = (p) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2);

  document.documentElement.style.setProperty('--ss-w', W + 'px');
  document.documentElement.style.setProperty('--ss-h', H + 'px');
  document.documentElement.classList.add('ss-' + (CFG.mode || 'preview'));

  // --- easing ------------------------------------------------------------------------------
  /** A damped spring sampled for CSS linear(): overshoots ~10 %, settles by the end. */
  function springCurve(n = 28, zeta = 0.42, omega = 13) {
    const wd = omega * Math.sqrt(1 - zeta * zeta);
    const pts = [];
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      const x = i === n ? 1 : 1 - Math.exp(-zeta * omega * t) * (Math.cos(wd * t) + (zeta * omega / wd) * Math.sin(wd * t));
      pts.push(x.toFixed(4));
    }
    return { css: `linear(${pts.join(', ')})`, fn: (p) => { const f = clamp01(p) * n, i = Math.min(n - 1, Math.floor(f)); return +pts[i] + (pts[i + 1] - pts[i]) * (f - i); } };
  }
  const SPRING = springCurve();
  const ELASTIC = springCurve(40, 0.22, 18); // springier: several visible bounces
  const bezier = (x1, y1, x2, y2) => {
    // CSS cubic-bezier as a JS function (for handlers that animate by hand: draw, count, type).
    const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
    const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
    return (p) => {
      if (p <= 0 || p >= 1) return clamp01(p);
      let t = p;
      for (let i = 0; i < 8; i++) {
        const x = ((ax * t + bx) * t + cx) * t - p;
        const d = (3 * ax * t + 2 * bx) * t + cx;
        if (Math.abs(x) < 1e-6 || !d) break;
        t -= x / d;
      }
      return ((ay * t + by) * t + cy) * t;
    };
  };
  // Named easings for data-ease. "out" (ease-out cubic) is the default for entrances: smooth enough that
  // a 0.6 s move reads as 0.6 s, not as a 0.2 s snap.
  const EASES = {
    out: [0.33, 1, 0.68, 1], 'in-out': [0.65, 0, 0.35, 1], linear: [0, 0, 1, 1], back: [0.34, 1.56, 0.64, 1],
    snappy: [0.22, 1, 0.36, 1],
  };
  const EXIT_EASE = [0.32, 0, 0.67, 0]; // exits accelerate away
  function easing(name, type) {
    if (name === 'spring' && type === 'enter') return SPRING;
    if (name === 'elastic' && type === 'enter') return ELASTIC;
    let b = EASES[name] || (type === 'enter' ? EASES.out : EXIT_EASE);
    if (type !== 'enter' && (!name || ['out', 'back', 'spring', 'snappy', 'elastic'].includes(name))) b = EXIT_EASE;
    return { css: b[0] === 0 && b[1] === 0 && b[2] === 1 && b[3] === 1 ? 'linear' : `cubic-bezier(${b.join(', ')})`, fn: bezier(...b) };
  }

  // --- geometry of an element, for transform effects ---------------------------------------------
  /** How to scale/move an element around a point of its own box, in the coordinates the animation's
   * transform acts in. HTML: its border box. SVG shapes: their user space (getBBox), so effects grow from
   * the element itself and not from the corner of the <svg>; moves are converted from stage pixels. */
  function geometryOf(el) {
    const cs = getComputedStyle(el);
    const o = (cs.transformOrigin || '0px 0px').split(' ').map(parseFloat);
    if (el instanceof SVGGraphicsElement && !(el instanceof SVGSVGElement)) {
      let b = { x: 0, y: 0, width: 0, height: 0 };
      try { b = el.getBBox(); } catch (e) { /* not rendered */ }
      const fill = cs.transformBox === 'fill-box' || cs.transformBox === 'stroke-box' || cs.transformBox === 'content-box' || cs.transformBox === 'border-box';
      const ox = fill ? b.x + o[0] : o[0], oy = fill ? b.y + o[1] : o[1];
      let inv = null;
      try {
        const m = el.getScreenCTM();
        const det = m ? m.a * m.d - m.b * m.c : 0;
        if (det) inv = [m.d / det, -m.c / det, -m.b / det, m.a / det];
      } catch (e) { /* no CTM */ }
      return { box: { x: b.x - ox, y: b.y - oy, w: b.width, h: b.height },
        local: (dx, dy) => (inv ? [inv[0] * dx + inv[1] * dy, inv[2] * dx + inv[3] * dy] : [dx, dy]) };
    }
    const w = el.offsetWidth != null ? el.offsetWidth : el.getBoundingClientRect().width;
    const h = el.offsetHeight != null ? el.offsetHeight : el.getBoundingClientRect().height;
    // A block whose content is narrower (a short line in a wide <p>) grows around its content, not
    // around the middle of the empty block.
    const er = el.getBoundingClientRect();
    if (er.width > 0 && !(el instanceof SVGElement)) {
      const range = document.createRange();
      range.selectNodeContents(el);
      const cr = range.getBoundingClientRect();
      if (cr.width >= 1 && cr.height >= 1 && (cr.width < er.width - 4 || cr.height < er.height - 4)) {
        const k = er.width / (w || er.width) || 1; // ancestors may be scaled
        return { box: { x: -o[0], y: -o[1], w, h },
          content: { x: (cr.left - er.left) / k - o[0], y: (cr.top - er.top) / k - o[1], w: cr.width / k, h: cr.height / k },
          local: (dx, dy) => [dx, dy] };
      }
    }
    return { box: { x: -o[0], y: -o[1], w, h }, local: (dx, dy) => [dx, dy] };
  }
  const PIVOTS = { center: [0.5, 0.5], bottom: [0.5, 1], top: [0.5, 0], left: [0, 0.5], right: [1, 0.5] };
  const n4 = (v) => +v.toFixed(3);
  function scaleAt(g, pivot, sx, sy) {
    const [fx, fy] = PIVOTS[pivot];
    const b = pivot === 'center' && g.content ? g.content : g.box; // grow from an edge: the element's own edge
    const px = n4(b.x + b.w * fx), py = n4(b.y + b.h * fy);
    return `translate(${px}px, ${py}px) scale(${sx}, ${sy}) translate(${-px}px, ${-py}px)`;
  }
  function moveBy(g, dx, dy) {
    const [x, y] = g.local(dx, dy);
    return `translate(${n4(x)}px, ${n4(y)}px)`;
  }

  // --- entrance/exit effects --------------------------------------------------------------------
  // Each effect is a list of parts: keyframes, how they composite ("replace" overrides the element's own
  // value, "add" stacks on its own transform) and optionally their own easing.
  const SOFT = 10; // soft edge of wipes, in % of the element
  const isSvgChild = (el) => el instanceof SVGElement && !(el instanceof SVGSVGElement);
  function wipeParts(el, dir) {
    if (isSvgChild(el)) { // CSS masks don't apply to SVG shapes: svgWipeHandler; this hard clip is its fallback
      const from = { right: 'inset(0 100% 0 0)', left: 'inset(0 0 0 100%)', down: 'inset(0 0 100% 0)', up: 'inset(100% 0 0 0)' }[dir];
      return [{ frames: [{ clipPath: from }, { clipPath: 'inset(0 0 0 0)' }] }];
    }
    // A gradient twice as large as the element slides across it: black (visible) behind the soft edge.
    const angle = { right: 90, left: 270, down: 180, up: 0 }[dir];
    const horiz = dir === 'right' || dir === 'left';
    const size = horiz ? '220% 100%' : '100% 220%';
    const img = `linear-gradient(${angle}deg, #000 ${50 - SOFT / 2}%, transparent ${50 + SOFT / 2}%)`;
    const start = { right: '100% 0', left: '0 0', down: '0 100%', up: '0 0' }[dir];
    const end = { right: '0 0', left: '100% 0', down: '0 0', up: '0 100%' }[dir];
    const f = (pos) => ({ maskImage: img, webkitMaskImage: img, maskSize: size, webkitMaskSize: size, maskRepeat: 'no-repeat',
      webkitMaskRepeat: 'no-repeat', maskPosition: pos, webkitMaskPosition: pos });
    return [{ frames: [f(start), f(end)] }];
  }
  const FADE = [{ opacity: 0 }, { opacity: 1 }];
  function effectParts(el, effect, g) {
    // grow-*: data-from="0.1" starts at 10 % instead of nothing.
    // (On a data-stagger group the attribute sits on the group, not on each child.)
    const fromEl = el.hasAttribute('data-from') ? el : el.parentElement && el.parentElement.closest('[data-stagger][data-from]');
    const f0 = Math.min(Math.max(parseFloat(fromEl ? fromEl.getAttribute('data-from') : '') || 0.0001, 0.0001), 1);
    // Starting from a visible size, it must still be hidden until its entrance begins.
    const shown = f0 > 0.001 ? [{ ease: 'linear', frames: [{ opacity: 0, offset: 0 }, { opacity: 1, offset: 0.001 }, { opacity: 1, offset: 1 }] }] : [];
    const grow = (pivot, sx, sy) => [...shown, { add: true, frames: [{ transform: scaleAt(g, pivot, sx, sy) }, { transform: scaleAt(g, pivot, 1, 1) }] }];
    switch (effect) {
      case 'wipe': case 'wipe-right': return wipeParts(el, 'right');
      case 'wipe-left': return wipeParts(el, 'left');
      case 'wipe-up': return wipeParts(el, 'up');
      case 'wipe-down': return wipeParts(el, 'down');
      case 'iris': return [{ frames: [{ clipPath: 'circle(0% at 50% 50%)' }, { clipPath: 'circle(75% at 50% 50%)' }] }];
      case 'slide-left': return [{ frames: FADE }, { add: true, frames: [{ transform: moveBy(g, 120, 0) }, { transform: moveBy(g, 0, 0) }] }];
      case 'slide-right': return [{ frames: FADE }, { add: true, frames: [{ transform: moveBy(g, -120, 0) }, { transform: moveBy(g, 0, 0) }] }];
      case 'slide-up': return [{ frames: FADE }, { add: true, frames: [{ transform: moveBy(g, 0, 90) }, { transform: moveBy(g, 0, 0) }] }];
      case 'slide-down': return [{ frames: FADE }, { add: true, frames: [{ transform: moveBy(g, 0, -90) }, { transform: moveBy(g, 0, 0) }] }];
      case 'zoom': return [{ frames: FADE }, { add: true, frames: [{ transform: scaleAt(g, 'center', 0.85, 0.85) }, { transform: scaleAt(g, 'center', 1, 1) }] }];
      case 'pop': // fades in during the first third, scale springs back past 1 (back-out easing)
        return [{ ease: 'linear', frames: [{ opacity: 0, offset: 0 }, { opacity: 1, offset: 0.35 }, { opacity: 1, offset: 1 }] },
          { add: true, ease: 'back', frames: [{ transform: scaleAt(g, 'center', 0.6, 0.6) }, { transform: scaleAt(g, 'center', 1, 1) }] }];
      case 'blur': return [{ frames: [{ opacity: 0, filter: 'blur(14px)' }, { opacity: 1, filter: 'blur(0px)' }] },
        { add: true, frames: [{ transform: scaleAt(g, 'center', 1.04, 1.04) }, { transform: scaleAt(g, 'center', 1, 1) }] }];
      case 'blur-up': return [{ frames: [{ opacity: 0, filter: 'blur(14px)' }, { opacity: 1, filter: 'blur(0px)' }] },
        { add: true, frames: [{ transform: moveBy(g, 0, 40) }, { transform: moveBy(g, 0, 0) }] }];
      case 'grow-up': return grow('bottom', 1, f0);
      case 'grow-down': return grow('top', 1, f0);
      case 'grow-right': return grow('left', f0, 1);
      case 'grow-left': return grow('right', f0, 1);
      case 'grow': return grow('center', f0, f0);
      default: return [{ frames: FADE }]; // fade, appear
    }
  }

  const reverse = (frames) => frames.slice().reverse().map((f) => ({ ...f, offset: f.offset == null ? null : 1 - f.offset }));
  const ms = (s) => Math.max(s, 0.001) * 1000;

  // --- one handler per animation event -------------------------------------------------------
  // A handler puts its element into the state at progress p (0..1) of its event; clear() undoes it.
  /** wipe on an SVG shape: CSS masks don't apply there, so an SVG <mask> whose gradient edge moves across the
   *  shape gives the same soft edge as on HTML. dir: the direction the reveal travels. */
  let maskSeq = 0;
  function svgWipeHandler(el, dir, type, duration, ease) {
    const svg = el.ownerSVGElement;
    let bb = null;
    try { bb = el.getBBox(); } catch (e) { bb = null; }
    if (!svg || !bb || !(bb.width > 0 || bb.height > 0)) return null;
    const pad = 4 + 0.02 * Math.max(bb.width, bb.height); // room for the stroke
    const box = { x: bb.x - pad, y: bb.y - pad, w: bb.width + 2 * pad, h: bb.height + 2 * pad };
    const horiz = dir === 'right' || dir === 'left';
    const len = horiz ? box.w : box.h, soft = len * SOFT / 100;
    const id = `ss-wipe-${++maskSeq}`;
    let defs = svg.querySelector(':scope > defs');
    if (!defs) { defs = document.createElementNS(SVGNS, 'defs'); svg.insertBefore(defs, svg.firstChild); }
    const mk = (tag, attrs) => { const n = document.createElementNS(SVGNS, tag); for (const k in attrs) n.setAttribute(k, attrs[k]); return n; };
    const grad = mk('linearGradient', { id: `${id}-g`, gradientUnits: 'userSpaceOnUse' });
    grad.append(mk('stop', { offset: '0', 'stop-color': '#fff' }), mk('stop', { offset: '1', 'stop-color': '#fff', 'stop-opacity': '0' }));
    const mask = mk('mask', { id, maskUnits: 'userSpaceOnUse', x: box.x, y: box.y, width: box.w, height: box.h });
    mask.append(mk('rect', { x: box.x, y: box.y, width: box.w, height: box.h, fill: `url(#${id}-g)` }));
    defs.append(grad, mask);
    const own = el.getAttribute('mask');
    const fn = easing(ease, type).fn;
    // The visible side is behind the edge; the edge travels from before the box to past it (plus the soft part).
    const lo = horiz ? box.x : box.y, hi = lo + len;
    return {
      apply(p) {
        const q = fn(type === 'enter' ? p : 1 - p);
        if (q >= 1) { if (own) el.setAttribute('mask', own); else el.removeAttribute('mask'); return; }
        const fwd = dir === 'right' || dir === 'down';
        const edge = fwd ? lo + q * (len + soft) : hi - q * (len + soft); // where it turns transparent
        const a = fwd ? edge - soft : edge + soft; // fully visible from here back
        const [x1, y1, x2, y2] = horiz ? [a, 0, edge, 0] : [0, a, 0, edge];
        grad.setAttribute('x1', x1); grad.setAttribute('y1', y1); grad.setAttribute('x2', x2); grad.setAttribute('y2', y2);
        el.setAttribute('mask', `url(#${id})`);
      },
      clear() { if (own) el.setAttribute('mask', own); else el.removeAttribute('mask'); },
    };
  }

  function waapiHandler(el, effect, type, duration, ease) {
    const wipeDir = { wipe: 'right', 'wipe-right': 'right', 'wipe-left': 'left', 'wipe-up': 'up', 'wipe-down': 'down' }[effect];
    if (wipeDir && isSvgChild(el)) {
      const h = svgWipeHandler(el, wipeDir, type, duration, ease);
      if (h) return h;
    }
    const g = geometryOf(el);
    const anims = [];
    for (const part of effectParts(el, effect, g)) {
      const kf = type === 'enter' ? part.frames : reverse(part.frames);
      const e = easing(part.ease && !(part.ease === 'back' && ease) ? part.ease : ease, type);
      const a = el.animate(kf.map((f) => { const c = { ...f }; if (c.offset == null) delete c.offset; return c; }),
        { duration: ms(duration), fill: 'both', easing: e.css, composite: part.add ? 'add' : 'replace' });
      a.pause();
      a.cancel();
      anims.push(a);
    }
    return {
      apply(p) { for (const a of anims) a.currentTime = p * ms(duration); },
      clear() { for (const a of anims) a.cancel(); },
    };
  }

  const GEOMETRY = 'path,line,polyline,polygon,circle,ellipse,rect';
  const LABELS = 'text,use,image,foreignObject';
  const NOT_DRAWN = 'defs,marker,clipPath,mask,pattern,symbol';
  function drawHandler(el, type, duration, ease) {
    const inDefs = (n) => !!(n.parentElement && n.parentElement.closest(NOT_DRAWN));
    const shapes = (el.matches(GEOMETRY) ? [el] : []).concat(Array.from(el.querySelectorAll(GEOMETRY))).filter((s) => !inDefs(s));
    const items = [];
    for (const s of shapes) {
      let len = 0;
      try { len = s.getTotalLength(); } catch (e) { len = 0; }
      if (!(len > 0)) continue;
      const cs = getComputedStyle(s);
      const pl = parseFloat(s.getAttribute('pathLength'));
      const stroked = cs.stroke !== 'none' && parseFloat(cs.strokeWidth) > 0;
      const dashed = cs.strokeDasharray !== 'none' && cs.strokeDasharray !== '';
      let dir = 'right';
      if (dashed) {
        try { const a = s.getPointAtLength(0), b = s.getPointAtLength(len); const dx = b.x - a.x, dy = b.y - a.y;
          dir = Math.abs(dx) >= Math.abs(dy) ? (dx >= 0 ? 'right' : 'left') : (dy >= 0 ? 'down' : 'up'); } catch (e) { /* keep */ }
      }
      const markers = cs.markerStart !== 'none' || cs.markerMid !== 'none' || cs.markerEnd !== 'none';
      items.push({ s, len, unit: pl > 0 ? pl : len, stroked, dashed, dir, markers, baseFo: parseFloat(cs.fillOpacity) || 1,
        saved: ['stroke-dasharray', 'stroke-dashoffset', 'fill-opacity', 'clip-path', 'marker-start', 'marker-mid', 'marker-end']
          .map((p) => [p, s.style.getPropertyValue(p), s.style.getPropertyPriority(p)]) });
    }
    const labels = (el.matches(LABELS) ? [el] : []).concat(Array.from(el.querySelectorAll(LABELS)))
      .filter((n) => !inDefs(n) && !(n.parentElement && n.parentElement.closest(LABELS) && n.parentElement.closest(LABELS) !== n));
    if (!items.length) return labels.length ? waapiHandler(el, 'fade', type, duration, ease) : waapiHandler(el, 'wipe', type, duration, ease);
    // Sequence: strokes one after another in document order (data-draw="sequence"); otherwise all at once.
    const seq = (el.getAttribute('data-draw') || '').trim().toLowerCase() === 'sequence';
    // data-draw-order="2" on a shape changes the order; data-draw-delay="0.3" waits before it (seconds).
    const num = (n, a) => { const v = parseFloat(n.getAttribute(a)); return isFinite(v) ? v : null; };
    items.forEach((it, i) => { it.order = num(it.s, 'data-draw-order'); it.idx = i; it.wait = Math.max(0, num(it.s, 'data-draw-delay') || 0); });
    if (seq) items.sort((a, b) => (a.order != null ? a.order : 1e9 + a.idx) - (b.order != null ? b.order : 1e9 + b.idx) || a.idx - b.idx);
    const total = items.reduce((a, it) => a + (it.stroked ? it.len : 0), 0) || items.length;
    const dur = Math.max(duration, 1e-6);
    const waits = seq ? items.reduce((a, it) => a + it.wait, 0) : 0;
    const drawShare = Math.max(0.1, 1 - waits / dur); // the part of the time spent drawing
    let acc = 0;
    for (const it of items) {
      if (seq) {
        acc += it.wait / dur;
        it.from = acc;
        acc += ((it.stroked ? it.len : total / items.length / 4) / total) * drawShare;
        it.to = Math.min(1, acc);
      } else { it.from = Math.min(0.9, it.wait / dur); it.to = 1; }
    }
    if (seq) { const last = items[items.length - 1].to || 1; for (const it of items) { it.from /= last; it.to /= last; } }
    // A label appears once the shapes before it (in the document) are drawn.
    const lab = labels.map((n) => {
      const before = items.filter((it) => it.s.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING);
      return { n, at: seq && before.length ? Math.max(...before.map((it) => it.to)) : 0.6, op: n.style.opacity };
    });
    const orig = el.style.opacity;
    const ef = easing(ease || 'in-out', 'enter').fn;
    const restore = (it) => { for (const [p, v, pr] of it.saved) { if (v) it.s.style.setProperty(p, v, pr); else it.s.style.removeProperty(p); } };
    return {
      apply(p) {
        const q = type === 'enter' ? ef(p) : 1 - ef(p);
        el.style.opacity = q <= 0 ? '0' : orig;
        for (const it of items) {
          const ls = clamp01((q - it.from) / Math.max(it.to - it.from, 1e-6));
          if (ls >= 1) { restore(it); continue; } // fully drawn: exactly the author's styles (dashes, fill-opacity)
          if (it.stroked && it.dashed) {
            const r = 100 * (1 - ls);
            it.s.style.clipPath = { right: `inset(-50% ${r}% -50% -50%)`, left: `inset(-50% -50% -50% ${r}%)`,
              down: `inset(-50% -50% ${r}% -50%)`, up: `inset(${r}% -50% -50% -50%)` }[it.dir];
          } else if (it.stroked) {
            it.s.style.strokeDasharray = `${it.unit} ${it.unit}`;
            it.s.style.strokeDashoffset = String(it.unit * (1 - ls));
          }
          // The fill follows the stroke (last 40 %); a shape without a stroke fades in over the whole draw.
          it.s.style.fillOpacity = String(it.baseFo * (it.stroked ? clamp01((ls - 0.6) / 0.4) : ls));
          if (it.markers) { it.s.style.markerStart = 'none'; it.s.style.markerMid = 'none'; it.s.style.markerEnd = 'none'; }
        }
        for (const l of lab) l.n.style.opacity = String(clamp01((q - l.at) / Math.max(0.15, 1 - l.at) * (l.at >= 0.6 ? 1 : 1)) * (l.op === '' ? 1 : parseFloat(l.op)));
      },
      clear() {
        el.style.opacity = orig;
        for (const it of items) restore(it);
        for (const l of lab) l.n.style.opacity = l.op;
      },
    };
  }

  const typed = new WeakMap();
  function typeHandler(el, type, duration, ease) {
    let chars = typed.get(el);
    if (!chars) {
      chars = [];
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      const nodes = [];
      while (walker.nextNode()) if (walker.currentNode.nodeValue.trim()) nodes.push(walker.currentNode);
      for (const node of nodes) {
        // Inside SVG text a character must be a <tspan>; in HTML a tag no lesson stylesheet targets.
        const svg = node.parentNode instanceof SVGElement;
        const frag = document.createDocumentFragment();
        for (const ch of node.nodeValue) {
          if (/\s/.test(ch)) { frag.appendChild(document.createTextNode(ch)); continue; }
          const span = svg ? document.createElementNS(SVGNS, 'tspan') : document.createElement('ss-ch');
          span.textContent = ch;
          frag.appendChild(span);
          chars.push(span);
        }
        node.parentNode.replaceChild(frag, node);
      }
      typed.set(el, chars);
    }
    if (!chars.length) return waapiHandler(el, 'fade', type, duration, ease);
    return {
      apply(p) {
        const n = Math.round((type === 'enter' ? p : 1 - p) * chars.length);
        chars.forEach((c, i) => { c.style.visibility = i < n ? '' : 'hidden'; });
      },
      clear() { chars.forEach((c) => { c.style.visibility = ''; }); },
    };
  }

  const worded = new WeakMap();
  /** `words`: the text appears word by word, each word fading in and rising slightly into place. */
  /** The words of an element, each wrapped once (SVG: <tspan>, HTML: <ss-w>, inline-block so it can move). */
  function splitWords(el) {
    let words = worded.get(el);
    if (!words) {
      words = [];
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      const nodes = [];
      while (walker.nextNode()) if (walker.currentNode.nodeValue.trim()) nodes.push(walker.currentNode);
      for (const node of nodes) {
        const svg = node.parentNode instanceof SVGElement;
        const frag = document.createDocumentFragment();
        for (const part of node.nodeValue.split(/(\s+)/)) {
          if (!part) continue;
          if (/^\s+$/.test(part)) { frag.appendChild(document.createTextNode(part)); continue; }
          const w = svg ? document.createElementNS(SVGNS, 'tspan') : document.createElement('ss-w');
          if (!svg) w.style.display = 'inline-block'; // so it can rise; SVG <tspan> only fades
          w.textContent = part;
          frag.appendChild(w);
          words.push(w);
        }
        node.parentNode.replaceChild(frag, node);
      }
      worded.set(el, words);
    }
    return words;
  }
  function wordsHandler(el, type, duration, ease, lit = false) {
    const words = splitWords(el);
    if (!words.length) return waapiHandler(el, 'fade', type, duration, ease);
    const n = words.length;
    const win = Math.min(duration, Math.max(0.25, duration * 0.3)); // how long one word takes
    const gap = n > 1 ? (duration - win) / (n - 1) : 0;
    const ef = easing(ease || 'out', 'enter').fn;
    // words-highlight: the newest word shows in the mark colour and fades back to the text colour.
    const color = lit ? (getComputedStyle(el).getPropertyValue('--ss-mark-color').trim() || el.getAttribute('data-mark-color') || '#f2542d') : null;
    return {
      apply(p) {
        const t = (type === 'enter' ? p : 1 - p) * duration;
        words.forEach((w, i) => {
          const local = (t - i * gap) / Math.max(win, 1e-6);
          const e = ef(clamp01(local));
          w.style.opacity = e >= 1 ? '' : String(e);
          if (!(w instanceof SVGElement)) w.style.transform = e >= 1 ? '' : `translateY(${((1 - e) * 0.35).toFixed(4)}em)`;
          if (color) {
            // Full colour while the word comes in, then back to the text colour within 0.4 s.
            const since = t - (i * gap + win);
            const glow = type === 'enter' && local > 0 && p < 1 ? (local < 1 ? 1 : 1 - clamp01(since / 0.4)) : 0;
            const prop = w instanceof SVGElement ? 'fill' : 'color';
            if (glow > 0) w.style.setProperty(prop, `color-mix(in srgb, ${color} ${(glow * 100).toFixed(1)}%, currentColor)`);
            else w.style.removeProperty(prop);
          }
        });
      },
      clear() { words.forEach((w) => { w.style.opacity = ''; w.style.transform = ''; w.style.removeProperty('color'); w.style.removeProperty('fill'); }); },
    };
  }

  const NUMBER = /-?\d[\d,]*(\.\d+)?/;
  /** Counts the first number in the element's text up to the value written there (data-from: start). */
  // The text around the number stays as written ("$1,250,000 k"): prefix, suffix and grouping come from it.
  // As an exit it counts back down to data-from, then is gone.
  function countHandler(el, type, duration, ease) {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let node = null, m = null;
    while (walker.nextNode()) { m = NUMBER.exec(walker.currentNode.nodeValue); if (m) { node = walker.currentNode; break; } }
    if (!node) return waapiHandler(el, 'fade', type, duration, ease);
    const text = node.nodeValue;
    const toAttr = parseFloat((el.getAttribute('data-to') || '').replace(/,/g, ''));
    const to = isFinite(toAttr) ? toAttr : parseFloat(m[0].replace(/,/g, ''));
    const from = parseFloat(el.getAttribute('data-from')) || 0;
    const decAttr = parseInt(el.getAttribute('data-decimals'), 10);
    const decimals = isFinite(decAttr) ? decAttr : m[1] ? m[1].length - 1 : 0;
    const grouped = m[0].includes(',');
    const fmt = (v) => v.toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals, useGrouping: grouped });
    const ef = easing(ease || 'out', 'enter').fn;
    const orig = el.style.opacity;
    const enter = type === 'enter';
    return {
      apply(p) {
        const q = enter ? p : 1 - p; // how far up the count is
        el.style.opacity = q <= 0 ? '0' : orig;
        node.nodeValue = q >= 1 && !isFinite(toAttr) && !isFinite(decAttr) ? text : text.slice(0, m.index) + fmt(from + (to - from) * ef(q)) + text.slice(m.index + m[0].length);
      },
      clear() { el.style.opacity = orig; node.nodeValue = text; },
    };
  }

  function singleHandler(el, ev) {
    if (ev.effect === 'draw') return drawHandler(el, ev.type, ev.duration, ev.ease);
    if (ev.effect === 'type') return typeHandler(el, ev.type, ev.duration, ev.ease);
    if (ev.effect === 'count') return countHandler(el, ev.type, ev.duration, ev.ease);
    if (ev.effect === 'words') return wordsHandler(el, ev.type, ev.duration, ev.ease);
    if (ev.effect === 'words-highlight') return wordsHandler(el, ev.type, ev.duration, ev.ease, true);
    return waapiHandler(el, ev.effect, ev.type, ev.duration, ev.ease);
  }

  const STAGGER_MAX = 1.5; // timeline.py STAGGER_MAX
  /** data-stagger="0.12": the element's children (or data-stagger-of) play the effect one after another. */
  function handlerFor(el, ev) {
    let gap = parseFloat(el.getAttribute('data-stagger'));
    if (!(gap > 0)) return singleHandler(el, ev);
    const sel = (el.getAttribute('data-stagger-of') || '').trim();
    let kids = [];
    try { kids = sel ? Array.from(el.querySelectorAll(sel)) : Array.from(el.children); } catch (e) { kids = []; }
    kids = kids.filter((k) => !(k.tagName && /^(defs|title|desc|style|script)$/i.test(k.tagName)));
    if (!kids.length) return singleHandler(el, ev);
    // data-stagger-from="last" or "center": which child goes first. From the centre, the two children at the
    // same distance go together, so the group opens symmetrically.
    const from = (el.getAttribute('data-stagger-from') || 'first').trim().toLowerCase();
    const n = kids.length, mid = (n - 1) / 2;
    const slotOf = (i) => (from === 'last' ? n - 1 - i : from === 'center' ? Math.floor(Math.abs(i - mid)) : i);
    const slots = kids.map((_, i) => slotOf(i));
    const last = Math.max(...slots);
    // A long list is spread over at most data-stagger-max seconds (default 1.5): the gap shrinks to fit.
    const most = parseFloat(el.getAttribute('data-stagger-max'));
    const cap = most >= 0 ? most : STAGGER_MAX;
    if (last > 0 && gap * last > cap) gap = cap / last;
    const hs = kids.map((k) => singleHandler(k, ev));
    const span = ev.duration + gap * last;
    return {
      span,
      // Exits run the order backwards: the child that came in last leaves first.
      apply(p) { hs.forEach((h, i) => h.apply(clamp01((p * span - (ev.type === 'enter' ? slots[i] : last - slots[i]) * gap) / Math.max(ev.duration, 1e-6)))); },
      clear() { hs.forEach((h) => h.clear()); },
    };
  }

  // --- emphasis cues: [pulse id], [shake id], [flash id] ----------------------------------------
  function emphasisHandler(el, e) {
    const g = geometryOf(el);
    const color = e.color || getComputedStyle(el).getPropertyValue('--ss-mark-color').trim() || '#f2542d';
    let frames, add = true, ease = 'ease-in-out';
    if (e.kind === 'shake') {
      frames = [0, -14, 12, -9, 6, -3, 0].map((x) => ({ transform: moveBy(g, x, 0) }));
      ease = 'linear';
    } else if (e.kind === 'flash') {
      add = false;
      frames = [{ filter: 'none' }, { filter: `drop-shadow(0 0 14px ${color}) brightness(1.25)`, offset: 0.35 }, { filter: 'none' }];
    } else { // pulse
      frames = [{ transform: scaleAt(g, 'center', 1, 1) }, { transform: scaleAt(g, 'center', 1.12, 1.12), offset: 0.45 },
        { transform: scaleAt(g, 'center', 1, 1) }];
    }
    const times = Math.max(1, e.times || 1); // [pulse id x2]
    const a = el.animate(frames, { duration: ms(e.duration / times), iterations: times, fill: 'none', easing: ease, composite: add ? 'add' : 'replace' });
    a.pause();
    a.cancel();
    return {
      e,
      apply(t) {
        if (t < e.start || t > e.start + e.duration) { if (a.playState !== 'idle') a.cancel(); return 0; }
        const p = (t - e.start) / e.duration;
        a.currentTime = p * ms(e.duration);
        return p;
      },
    };
  }

  // --- actions: [move a to b], [travel a along path], [morph a to b] ------------------------------
  // Positions are measured at the moment (elements may move), from the element's own place without
  // the action's offset. An action ends where it arrived: the element stays there for the slide.
  const ACT_EPS = 1e-6;
  function lastStarted(acts, t) {
    let i = -1;
    for (let j = 0; j < acts.length; j++) if (acts[j].start <= t + ACT_EPS) i = j;
    return i;
  }
  const actP = (a, t) => (a.duration <= 0 ? 1 : clamp01((t - a.start) / a.duration));
  const centerIn = (r) => [r.x + r.w / 2, r.y + r.h / 2];

  /** The point at fraction q along an SVG shape, in slide coordinates. */
  function pointOn(s, shape, q) {
    let len = 0;
    try { len = shape.getTotalLength(); } catch (e) { return null; }
    const pt = shape.getPointAtLength(clamp01(q) * len);
    const m = shape.getScreenCTM() || (shape.ownerSVGElement && shape.ownerSVGElement.getScreenCTM());
    if (!m) return null;
    const { sr, k } = slideFrame(s);
    const sp = pt.matrixTransform(m);
    return [(sp.x - sr.left) / k, (sp.y - sr.top) / k];
  }

  /** [move], [travel], [turn] and [scale] for one element: a translation, rotation and scale added to whatever
   * else animates it. Each action starts from where the one before left the element. */
  function moverFor(s, el, acts) {
    let anim = null;
    const others = acts.map((a) => (a.toKey != null ? (s.elsByKey.get(a.toKey) || s.el.querySelector(`[data-ss-el="${a.toKey}"]`)) : null));
    const REST = { dx: 0, dy: 0, angle: 0, factor: 1 };
    function stateAt(i, t, c0) {
      const a = acts[i];
      const from = i > 0 ? stateAt(i - 1, a.start, c0) : REST;
      const q = easing(a.ease, 'enter').fn(actP(a, t));
      const mix = (x, y) => x + (y - x) * q;
      const other = others[i];
      if (a.kind === 'travel') {
        if (!other) return from;
        const at = a.reverse ? 1 - q : q;
        const pt = pointOn(s, other, at);
        if (!pt) return from;
        let angle = from.angle;
        if (a.rotate) { // follow the direction of the path
          const p2 = pointOn(s, other, Math.min(1, at + 0.002)), p1 = pointOn(s, other, Math.max(0, at - 0.002));
          if (p1 && p2) angle = (Math.atan2(p2[1] - p1[1], p2[0] - p1[0]) * 180) / Math.PI + (a.reverse ? 180 : 0);
        }
        return { ...from, dx: pt[0] - c0[0], dy: pt[1] - c0[1], angle };
      }
      if (a.kind === 'turn') return { ...from, angle: mix(from.angle, from.angle + (a.angle || 0)) };
      if (a.kind === 'scale') return { ...from, factor: mix(from.factor, a.factor || 1) };
      let to;
      if (other) {
        const r = boxOf(s, other);
        if (!r) return from;
        const c1 = centerIn(r);
        to = [c1[0] - c0[0], c1[1] - c0[1]];
      } else to = [a.dx || 0, a.dy || 0]; // [move id dx,dy]: from its own place
      return { ...from, dx: mix(from.dx, to[0]), dy: mix(from.dy, to[1]) };
    }
    function clear() { if (anim) anim.cancel(); }
    return {
      apply(t) {
        const i = lastStarted(acts, t);
        clear();
        if (i < 0) return 0;
        const r0 = boxOf(s, el);
        if (!r0) return 0;
        const st = stateAt(i, t, centerIn(r0));
        const g = geometryOf(el);
        let css;
        if (el instanceof SVGGraphicsElement && !(el instanceof SVGSVGElement)) {
          const k = slideFrame(s).k; // the inverse screen CTM works in screen pixels
          css = moveBy(g, st.dx * k, st.dy * k);
        } else css = `translate(${n4(st.dx)}px, ${n4(st.dy)}px)`;
        if (st.angle || st.factor !== 1) {
          const b = g.content || g.box, px = n4(b.x + b.w / 2), py = n4(b.y + b.h / 2);
          css += ` translate(${px}px, ${py}px) rotate(${n4(st.angle)}deg) scale(${n4(st.factor)}) translate(${-px}px, ${-py}px)`;
        }
        const kf = [{ transform: css }, { transform: css }];
        if (!anim) anim = el.animate(kf, { duration: 1000, fill: 'both', composite: 'add' });
        else anim.effect.setKeyframes(kf);
        anim.pause();
        anim.currentTime = 500;
        return actP(acts[i], t);
      },
      clear,
    };
  }

  let scratch = null; // an off-screen <svg> to measure path data in
  const sampled = new Map();
  /** n points spread evenly along path data d (in its own coordinates). */
  function samplePath(d, n) {
    const key = `${n}|${d}`;
    if (sampled.has(key)) return sampled.get(key);
    if (!scratch) {
      scratch = svgEl('svg', { width: '0', height: '0', style: 'position:absolute;left:-9999px;width:0;height:0' });
      document.body.appendChild(scratch);
    }
    const p = svgEl('path', { d });
    scratch.appendChild(p);
    let pts = [];
    try {
      const len = p.getTotalLength();
      for (let i = 0; i < n; i++) { const q = p.getPointAtLength((len * i) / (n - 1)); pts.push([q.x, q.y]); }
    } catch (e) { pts = []; }
    scratch.removeChild(p);
    sampled.set(key, pts);
    return pts;
  }
  /** Start a closed shape's points where they best match the other shape, so the morph doesn't twist. */
  function align(a, b) {
    const n = b.length - 1; // the last point repeats the first one
    let best = 0, bestD = Infinity;
    for (let r = 0; r < n; r += Math.max(1, Math.floor(n / 72))) {
      let d = 0;
      for (let i = 0; i < n; i += 4) { const q = b[(i + r) % n]; d += (a[i][0] - q[0]) ** 2 + (a[i][1] - q[1]) ** 2; }
      if (d < bestD) { bestD = d; best = r; }
    }
    const out = [];
    for (let i = 0; i < n; i++) out.push(b[(i + best) % n]);
    out.push(out[0]);
    return out;
  }
  const MORPH_POINTS = 181;
  /** The shape of a <path>, <polygon> or <polyline> as path data. */
  function shapeData(n) {
    if (!n) return null;
    if (n.tagName === 'path') return n.getAttribute('d');
    const pts = (n.getAttribute('points') || '').trim();
    return pts ? `M ${pts}${n.tagName === 'polygon' ? ' Z' : ''}` : null;
  }
  /** [morph a to b] / data-morph: shape a takes on the shape of b (b may be hidden, e.g. inside <defs>). */
  function morpherFor(s, el, acts) {
    const poly = el.tagName === 'polygon' || el.tagName === 'polyline';
    const attr = poly ? 'points' : 'd';
    const orig = el.getAttribute(attr) || '';
    const origData = shapeData(el) || '';
    const targets = acts.map((a) => {
      if (a.original) return origData;
      if (a.toKey != null) return shapeData(s.elsByKey.get(a.toKey) || s.el.querySelector(`[data-ss-el="${a.toKey}"]`)) || origData;
      if (a.points) return `M ${a.points.trim()}${el.tagName === 'polygon' ? ' Z' : ''}`;
      return a.d || origData;
    });
    const closed = (d) => /z\s*$/i.test(d.trim());
    let shown = null;
    const put = (v) => { if (v !== shown) { el.setAttribute(attr, v); shown = v; } };
    const fromPts = (pts, z) => (poly ? pts.slice(0, z ? -1 : undefined).map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join(' ')
      : 'M' + pts.map(([x, y]) => `${x.toFixed(2)} ${y.toFixed(2)}`).join(' L') + (z ? ' Z' : ''));
    const setData = (d) => {
      if (d === origData) return put(orig);
      if (!poly) return put(d);
      put(fromPts(samplePath(d, MORPH_POINTS), closed(d)));
    };
    return {
      apply(t) {
        const i = lastStarted(acts, t);
        if (i < 0) { put(orig); return 0; }
        const from = i > 0 ? targets[i - 1] : origData, to = targets[i];
        const p = actP(acts[i], t);
        if (p >= 1) { setData(to); return 1; }
        if (p <= 0) { setData(from); return 0; }
        const q = easing(acts[i].ease, 'enter').fn(p);
        const a = samplePath(from, MORPH_POINTS);
        let b = samplePath(to, MORPH_POINTS);
        if (!a.length || !b.length) { setData(q < 0.5 ? from : to); return p; }
        const z = closed(from) && closed(to);
        if (z) b = align(a, b);
        put(fromPts(a.map((pa, k) => [pa[0] + (b[k][0] - pa[0]) * q, pa[1] + (b[k][1] - pa[1]) * q]), z));
        return p;
      },
      clear() { put(orig); },
    };
  }

  /** [read id]: each word of the element lights up while the voice says it (read-along). */
  function readerFor(s, el, acts) {
    const words = splitWords(el);
    const svg = (w) => w instanceof SVGElement;
    const reset = () => words.forEach((w) => { w.style.removeProperty(svg(w) ? 'fill' : 'background-color'); w.style.removeProperty('border-radius'); w.style.removeProperty('box-shadow'); });
    return {
      apply(t) {
        reset();
        const i = lastStarted(acts, t);
        if (i < 0) return 0;
        const a = acts[i];
        const color = a.color || getComputedStyle(el).getPropertyValue('--ss-mark-color').trim() || '#ffd23f';
        const cur = (a.words || []).find((w) => t >= w.start - 0.02 && t < w.end + 0.06);
        if (cur && words[cur.i]) {
          const w = words[cur.i];
          if (svg(w)) w.style.fill = color;
          else {
            w.style.backgroundColor = `color-mix(in srgb, ${color} 45%, transparent)`;
            w.style.borderRadius = '0.18em';
            w.style.boxShadow = `0 0 0 0.08em color-mix(in srgb, ${color} 45%, transparent)`;
          }
        }
        const p = actP(a, t);
        return cur ? Math.min(p, 0.9999) : p >= 1 ? 1 : 0;
      },
      clear: reset,
    };
  }

  // --- setup ---------------------------------------------------------------------------------
  const slides = TL.slides.map((s) => ({
    ...s, marks: s.marks || [], emphasis: s.emphasis || [], actions: s.actions || [], ambient: s.ambient || [],
    transition: s.transition || null, skipped: !!s.skipped,
    el: null, layer: null, dim: null, svg: null, items: [], focusItems: [], markItems: [], emphItems: [], actItems: [],
    ambientItems: [], morphEls: new Map(), elsByKey: new Map(), css: [], smil: [],
    orig: {}, backdrop: null, placeKey: null, hasTransform: false, dimKey: '0',
  }));
  let veil = null;
  let veilOp = '';
  let outline = null;
  // Inline style properties the runtime sets on a slide; the lesson's own values are put back after.
  const OWN_PROPS = ['transform', 'transform-origin', 'opacity', 'z-index', 'mask-image', '-webkit-mask-image',
    'background-color', 'background-image', 'background-size', 'background-position', 'background-repeat'];
  const itemsByKey = new Map();
  const cssAnims = [];
  const slideOf = (node) => { const sec = node && node.closest && node.closest('[data-ss-slide]'); return sec ? Number(sec.getAttribute('data-ss-slide')) : -1; };
  /** When a slide's own content starts: after its transition (for a dip, once the black is gone). */
  const contentStart = (s) => s.start + (s.transition ? s.transition.duration * (s.transition.effect === 'dip' ? 0.5 : 1) : 0);

  function enterStartOf(node) {
    for (let n = node; n && n !== document.body; n = n.parentElement || n.parentNode) {
      const k = n.getAttribute && n.getAttribute('data-ss-el');
      if (k == null) continue;
      const it = itemsByKey.get(Number(k));
      if (it) {
        const enter = it.events.find((e) => e.type === 'enter');
        if (enter) return enter.start;
      }
    }
    return null;
  }

  const opaque = (cs) => cs.backgroundImage !== 'none' || /^rgba?\(/.test(cs.backgroundColor) && !/,\s*0\)$/.test(cs.backgroundColor) && cs.backgroundColor !== 'transparent';

  /** What shows behind a transparent slide (the page background), so a fading slide covers the one below. */
  function backdropOf(section) {
    if (opaque(getComputedStyle(section))) return null;
    for (const host of [document.body, document.documentElement]) {
      const cs = getComputedStyle(host);
      if (opaque(cs)) {
        return { 'background-color': cs.backgroundColor, 'background-image': cs.backgroundImage,
          'background-size': cs.backgroundSize, 'background-position': cs.backgroundPosition, 'background-repeat': cs.backgroundRepeat };
      }
    }
    return { 'background-color': '#ffffff' };
  }

  function setStyle(s, prop, value) {
    for (const el of [s.el, s.layer]) {
      if (el === s.layer && prop.startsWith('background')) continue;
      if (value == null) {
        const o = el === s.el ? s.orig[prop] : null;
        if (o && o[0]) el.style.setProperty(prop, o[0], o[1]); else el.style.removeProperty(prop);
      } else el.style.setProperty(prop, value, 'important');
    }
  }

  // --- measuring, in slide coordinates (independent of camera and transition transforms) -------------
  function slideFrame(s) {
    const sr = s.el.getBoundingClientRect();
    return { sr, k: sr.width / W || 1 };
  }
  /** The element's box including descendants that overflow it (e.g. a fraction inside an inline span). */
  function boxOf(s, el) {
    const { sr, k } = slideFrame(s);
    let r = el.getBoundingClientRect();
    let x0 = r.left, y0 = r.top, x1 = r.right, y1 = r.bottom;
    if (r.width < 1 && r.height < 1) { x0 = y0 = Infinity; x1 = y1 = -Infinity; }
    if (el.childElementCount > 0) {
      const kids = el.querySelectorAll('*');
      for (let i = 0; i < kids.length && i < 400; i++) {
        const q = kids[i].getBoundingClientRect();
        if (q.width < 1 && q.height < 1) continue;
        x0 = Math.min(x0, q.left); y0 = Math.min(y0, q.top); x1 = Math.max(x1, q.right); y1 = Math.max(y1, q.bottom);
      }
    }
    if (!(x1 > x0)) return null;
    return { x: (x0 - sr.left) / k, y: (y0 - sr.top) / k, w: (x1 - x0) / k, h: (y1 - y0) / k };
  }
  /** The lines of text inside an element, in slide coordinates. Pieces that overlap vertically (a
   * numerator above its fraction bar, superscripts) belong to one line. */
  function textLines(s, el) {
    const { sr, k } = slideFrame(s);
    const range = document.createRange();
    range.selectNodeContents(el);
    const rects = Array.from(range.getClientRects()).filter((r) => r.width >= 1 && r.height >= 1)
      .map((r) => ({ left: r.left, right: r.right, top: r.top, bottom: r.bottom }));
    rects.sort((a, b) => a.top - b.top);
    const lines = [];
    for (const r of rects) {
      const h = r.bottom - r.top;
      const line = lines.find((l) => Math.min(l.bottom, r.bottom) - Math.max(l.top, r.top) > 0.25 * Math.min(l.bottom - l.top, h));
      if (line) {
        line.left = Math.min(line.left, r.left); line.right = Math.max(line.right, r.right);
        line.top = Math.min(line.top, r.top); line.bottom = Math.max(line.bottom, r.bottom);
      } else lines.push({ ...r });
    }
    // Merging can make two lines overlap now: merge again until stable.
    for (let i = 0; i < lines.length; i++) {
      for (let j = i + 1; j < lines.length; j++) {
        const a = lines[i], b = lines[j];
        if (Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0.25 * Math.min(a.bottom - a.top, b.bottom - b.top)) {
          a.left = Math.min(a.left, b.left); a.right = Math.max(a.right, b.right); a.top = Math.min(a.top, b.top); a.bottom = Math.max(a.bottom, b.bottom);
          lines.splice(j, 1); j = i;
        }
      }
    }
    lines.sort((a, b) => a.top - b.top);
    return lines.map((l) => ({ x: (l.left - sr.left) / k, y: (l.top - sr.top) / k, w: (l.right - l.left) / k, h: (l.bottom - l.top) / k }));
  }
  const rendered = (el) => !!(el && el.isConnected && (el.getClientRects().length || el instanceof SVGElement));

  // --- highlight marks ([mark id]) ---------------------------------------------------------------
  function svgEl(tag, attrs) {
    const n = document.createElementNS(SVGNS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    return n;
  }

  /** A mark; its shape is (re)built from the element's current geometry while it shows. */
  function makeMark(s, m) {
    const target = s.elsByKey.get(m.key) || s.el.querySelector(`[data-ss-el="${m.key}"]`);
    if (!target) return null;
    const g = svgEl('g', { opacity: '0' });
    s.svg.appendChild(g);
    let strokes = [], sweeps = [], total = 1, geomKey = null;
    let hidden = true, lastP = -1, lastFade = -1, lastGeom = null;
    const color = () => m.color || getComputedStyle(target).getPropertyValue('--ss-mark-color').trim() || (m.style === 'highlight' ? '#ffd23f' : '#f2542d');

    function build() {
      if (!rendered(target)) return false;
      const box = boxOf(s, target);
      if (!box || box.w < 2 || box.h < 2) return false;
      const lines = textLines(s, target);
      let key = `${Math.round(box.x)},${Math.round(box.y)},${Math.round(box.w)},${Math.round(box.h)}`;
      for (let i = 0; i < lines.length; i++) {
        const l = lines[i];
        key += `;${Math.round(l.x)},${Math.round(l.y)},${Math.round(l.w)},${Math.round(l.h)}`;
      }
      if (key === geomKey) return true;
      geomKey = key;
      while (g.firstChild) g.removeChild(g.firstChild);
      strokes = []; sweeps = [];
      const text = lines.length ? lines.reduce((a, l) => ({
        x: Math.min(a.x, l.x), y: Math.min(a.y, l.y), r: Math.max(a.r, l.x + l.w), b: Math.max(a.b, l.y + l.h),
      }), { x: Infinity, y: Infinity, r: -Infinity, b: -Infinity }) : null;
      const hugText = text && (m.style === 'underline' || m.style === 'highlight' || (m.text && m.fit !== 'block'));
      const area = hugText ? { x: text.x, y: text.y, w: text.r - text.x, h: text.b - text.y } : box;
      const c = color();
      const stroke = (d, width) => {
        const p = svgEl('path', { d, fill: 'none', stroke: c, 'stroke-width': String(width), 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
        g.appendChild(p);
        strokes.push({ node: p, len: p.getTotalLength() || 1 });
      };
      if (m.style === 'highlight') {
        for (const l of (lines.length ? lines : [area])) {
          const r = svgEl('rect', { x: String(l.x - 6), y: String(l.y + l.h * 0.06), height: String(l.h * 0.9), width: '0',
            rx: String(Math.min(6, l.h * 0.15)), fill: c, 'fill-opacity': '0.42' });
          g.appendChild(r);
          sweeps.push({ node: r, w: l.w + 12 });
        }
      } else if (m.style === 'underline') {
        for (const l of (lines.length ? lines : [area])) {
          const sw = Math.max(4, Math.min(12, l.h * 0.09));
          const y = l.y + l.h + sw * 0.9;
          stroke(`M ${l.x - 2} ${y} L ${l.x + l.w + 2} ${y}`, sw);
        }
      } else if (m.style === 'box') {
        const pad = 14, r = 14;
        const x0 = area.x - pad, y0 = area.y - pad, x1 = area.x + area.w + pad, y1 = area.y + area.h + pad;
        stroke(`M ${x0 + r} ${y0} L ${x1 - r} ${y0} Q ${x1} ${y0} ${x1} ${y0 + r} L ${x1} ${y1 - r} Q ${x1} ${y1} ${x1 - r} ${y1} ` +
          `L ${x0 + r} ${y1} Q ${x0} ${y1} ${x0} ${y1 - r} L ${x0} ${y0 + r} Q ${x0} ${y0} ${x0 + r} ${y0}`, 5);
      } else { // circle: an ellipse around the element, drawn once around with a small overlap
        const cx = area.x + area.w / 2, cy = area.y + area.h / 2;
        const rx = area.w / 2 * 1.12 + 18, ry = area.h / 2 * 1.3 + 16;
        const pts = [];
        for (let i = 0; i <= 72; i++) {
          const a = -Math.PI * 0.62 + (i / 72) * Math.PI * 2.08;
          pts.push(`${(cx + rx * Math.cos(a)).toFixed(1)} ${(cy + ry * Math.sin(a)).toFixed(1)}`);
        }
        stroke('M ' + pts.join(' L '), 5);
      }
      total = strokes.reduce((a, x) => a + x.len, 0) || sweeps.reduce((a, x) => a + x.w, 0) || 1;
      for (const st of strokes) st.node.style.strokeDasharray = `${st.len} ${st.len}`;
      return true;
    }

    return {
      m,
      apply(t) {
        if (t < m.start - 1e-6 || (m.out && t >= m.end + m.outDuration) || !build()) {
          if (!hidden) { g.setAttribute('opacity', '0'); hidden = true; lastP = -1; lastFade = -1; }
          return [0, 0];
        }
        const p = m.in <= 0 ? 1 : clamp01((t - m.start) / m.in);
        const fade = m.out && t > m.end ? 1 - clamp01((t - m.end) / m.outDuration) : 1;
        if (hidden || p !== lastP || fade !== lastFade || geomKey !== lastGeom) {
          let left = easeInOut(p) * total;
          for (const st of strokes) {
            const d = Math.max(0, Math.min(st.len, left));
            st.node.style.strokeDashoffset = String(st.len - d);
            st.node.style.visibility = d > 0 ? '' : 'hidden';
            left -= st.len;
          }
          for (const sw of sweeps) {
            sw.node.setAttribute('width', String(Math.max(0, Math.min(sw.w, left))));
            left -= sw.w;
          }
          g.setAttribute('opacity', String(fade));
          hidden = false;
          lastP = p;
          lastFade = fade;
          lastGeom = geomKey;
        }
        return [p, fade, geomKey];
      },
    };
  }

  function setup() {
    // The lesson's own CSS animations first: paused at their start, so nothing is measured mid-animation
    // on the real clock.
    const own = document.getAnimations().filter((a) => a.constructor && a.constructor.name === 'CSSAnimation');
    for (const a of own) { a.pause(); a.currentTime = 0; }
    for (const s of slides) {
      s.el = document.querySelector(`[data-ss-slide="${s.index}"]`);
      if (!s.el) continue;
      // A slide hidden by the lesson's own CSS would render as an empty frame: show it anyway.
      const cs = getComputedStyle(s.el);
      if (cs.display === 'none') s.el.style.setProperty('display', 'block', 'important');
      for (const p of OWN_PROPS) s.orig[p] = [s.el.style.getPropertyValue(p), s.el.style.getPropertyPriority(p)];
      s.backdrop = backdropOf(s.el);
      // A layer above each slide for its marks and the focus dimming; it moves with the slide.
      s.layer = document.createElement('div');
      s.layer.className = 'ss-layer ss-off';
      s.svg = svgEl('svg', { width: String(W), height: String(H), viewBox: `0 0 ${W} ${H}`, class: 'ss-marks' });
      s.layer.appendChild(s.svg);
      s.dim = document.createElement('div');
      s.dim.className = 'ss-dim';
      s.layer.appendChild(s.dim);
      document.body.appendChild(s.layer);
      for (const node of s.el.querySelectorAll('[data-ss-el]')) {
        const k = Number(node.getAttribute('data-ss-el'));
        if (!s.elsByKey.has(k)) s.elsByKey.set(k, node);
      }
      for (const f of s.focus) {
        const target = s.elsByKey.get(f.key);
        if (target) s.focusItems.push({ ...f, target, zoom: f.zoom || 2 });
      }
    }
    for (const s of slides) {
      if (!s.el) continue;
      for (const e of s.elements) {
        const el = s.elsByKey.get(e.key);
        if (!el) continue;
        const handlers = e.events.map((ev) => handlerFor(el, ev));
        const item = { ...e, el, handlers, spans: handlers.map((h, i) => h.span || e.events[i].duration), active: -1, lastP: -1 };
        s.items.push(item);
        itemsByKey.set(e.key, item);
      }
      for (const m of s.marks) { const mk = makeMark(s, m); if (mk) s.markItems.push(mk); }
      for (const e of s.emphasis) {
        const el = s.elsByKey.get(e.key);
        if (el) s.emphItems.push(emphasisHandler(el, e));
      }
      // Actions, one handler per element and kind (moves and travels share the element's position).
      const groups = new Map();
      for (const a of s.actions) {
        const g = `${a.key}|${a.kind === 'morph' || a.kind === 'read' ? a.kind : 'move'}`;
        if (!groups.has(g)) groups.set(g, []);
        groups.get(g).push(a);
      }
      for (const [g, acts] of groups) {
        const el = s.elsByKey.get(acts[0].key);
        if (!el) continue;
        acts.sort((x, y) => x.start - y.start);
        if (g.endsWith('|morph')) s.actItems.push(shapeData(el) != null ? morpherFor(s, el, acts) : null);
        else if (g.endsWith('|read')) s.actItems.push(readerFor(s, el, acts));
        else s.actItems.push(moverFor(s, el, acts));
      }
      s.actItems = s.actItems.filter(Boolean);
      for (const a of s.ambient) {
        const el = s.elsByKey.get(a.key);
        if (el) s.ambientItems.push(ambientHandler(s, el, a));
      }
      for (const mel of s.el.querySelectorAll('[data-morph-id]')) {
        const mid = (mel.getAttribute('data-morph-id') || '').trim();
        if (mid && !s.morphEls.has(mid)) s.morphEls.set(mid, mel);
      }
      // SVG animations (<animate>, <set>, ...) run on the slide's clock instead of the real one.
      for (const svg of s.el.querySelectorAll('svg')) {
        if (svg.ownerSVGElement || !svg.querySelector('animate,animateTransform,animateMotion,set')) continue;
        svg.pauseAnimations();
        s.smil.push({ svg, base: enterStartOf(svg) });
      }
    }
    for (const a of own) {
      const target = a.effect && a.effect.target;
      const si = slideOf(target);
      if (si < 0 || !slides[si] || !slides[si].el) continue;
      const enter = enterStartOf(target);
      const c = { a, slide: si, base: enter != null ? enter : contentStart(slides[si]), target };
      cssAnims.push(c);
      slides[si].css.push(c);
    }
    veil = document.createElement('div');
    veil.className = 'ss-veil';
    document.body.appendChild(veil);
    outline = document.createElement('div');
    outline.className = 'ss-outline';
    document.body.appendChild(outline);
  }

  // --- seek ----------------------------------------------------------------------------------
  let current = -1;
  let shown = [];
  let lastT = 0;

  function slideAt(t) {
    for (let i = slides.length - 1; i >= 0; i--) {
      if (!slides[i].skipped && t >= slides[i].start - 1e-6) return i;
    }
    const first = slides.findIndex((s) => !s.skipped);
    return first >= 0 ? first : 0;
  }

  function prevActive(si) {
    for (let i = si - 1; i >= 0; i--) if (!slides[i].skipped) return i;
    return -1;
  }

  /** Subtle deterministic ambient motion (data-ambient="ken-burns|zoom-in|zoom-out|pan-left|pan-right|float"). */
  function ambientHandler(s, el, amb) {
    const g = geometryOf(el);
    const kind = amb.kind;
    let frames;
    if (kind === 'zoom-out') {
      frames = [{ transform: scaleAt(g, 'center', 1.08, 1.08) }, { transform: scaleAt(g, 'center', 1, 1) }];
    } else if (kind === 'pan-left') {
      frames = [
        { transform: `${moveBy(g, g.box.w * 0.025, 0)} ${scaleAt(g, 'center', 1.06, 1.06)}` },
        { transform: `${moveBy(g, -g.box.w * 0.025, 0)} ${scaleAt(g, 'center', 1.06, 1.06)}` },
      ];
    } else if (kind === 'pan-right') {
      frames = [
        { transform: `${moveBy(g, -g.box.w * 0.025, 0)} ${scaleAt(g, 'center', 1.06, 1.06)}` },
        { transform: `${moveBy(g, g.box.w * 0.025, 0)} ${scaleAt(g, 'center', 1.06, 1.06)}` },
      ];
    } else if (kind === 'float') {
      frames = [
        { transform: moveBy(g, 0, -6) },
        { transform: moveBy(g, 0, 6) },
      ];
    } else { // ken-burns / zoom-in
      frames = [
        { transform: scaleAt(g, 'center', 1, 1) },
        { transform: `${moveBy(g, -g.box.w * 0.015, -g.box.h * 0.01)} ${scaleAt(g, 'center', 1.08, 1.08)}` },
      ];
    }
    const anim = el.animate(frames, { duration: 1000, fill: 'both', composite: 'add', easing: 'linear' });
    anim.pause();
    anim.currentTime = 0;
    const enter = enterStartOf(el);
    const start = enter != null ? enter : contentStart(s);
    const span = Math.max(0.5, s.start + s.duration - start);
    return {
      apply(t) {
        if (t < start) { anim.currentTime = 0; return 0; }
        if (kind === 'float') {
          const p = 0.5 + 0.5 * Math.sin((t - start) * 1.4);
          anim.currentTime = p * 1000;
          return Math.max(0.0001, Math.min(0.9999, p));
        }
        const p = clamp01((t - start) / span);
        anim.currentTime = p * 1000;
        return p;
      },
    };
  }

  // --- cross-slide Magic Move (data-morph-id) ---------------------------------------------------
  let activeMorphs = [];
  function clearMorphs() {
    for (const m of activeMorphs) {
      if (m.anim) m.anim.cancel();
      if (m.fromEl) m.fromEl.style.visibility = m.fromVis;
    }
    activeMorphs = [];
  }
  function applyMorphs(prev, s, q) {
    clearMorphs();
    if (!prev || !prev.morphEls.size || !s.morphEls.size) return '';
    const e = easeInOut(q);
    let key = '';
    for (const [mid, toEl] of s.morphEls) {
      const fromEl = prev.morphEls.get(mid);
      if (!fromEl) continue;
      const fb = boxOf(prev, fromEl);
      const tb = boxOf(s, toEl);
      if (!fb || !tb || tb.w < 1 || tb.h < 1) continue;
      const fromVis = fromEl.style.visibility;
      fromEl.style.visibility = 'hidden';
      const dx = (fb.x - tb.x) * (1 - e);
      const dy = (fb.y - tb.y) * (1 - e);
      const sx = 1 + (fb.w / tb.w - 1) * (1 - e);
      const sy = 1 + (fb.h / tb.h - 1) * (1 - e);
      const g = geometryOf(toEl);
      const b = g.box;
      const ox = n4(b.x), oy = n4(b.y);
      const tf = `${moveBy(g, dx, dy)} translate(${ox}px, ${oy}px) scale(${sx.toFixed(4)}, ${sy.toFixed(4)}) translate(${-ox}px, ${-oy}px)`;
      const anim = toEl.animate([{ transform: tf }, { transform: tf }], { duration: 1000, fill: 'both', composite: 'add' });
      anim.pause();
      anim.currentTime = 0;
      activeMorphs.push({ fromEl, fromVis, anim });
      key += `|M${mid}:${e.toFixed(4)}`;
    }
    return key;
  }

  function stateOf(item, t) {
    const evs = item.events;
    let idx = -1;
    for (let i = 0; i < evs.length; i++) if (evs[i].start <= t + 1e-6) idx = i;
    if (idx < 0) return evs[0].type === 'enter' ? [0, 0] : [-1, 1];
    const ev = evs[idx];
    const span = item.spans[idx];
    return [idx, span <= 0 ? 1 : clamp01((t - ev.start) / span)];
  }

  // --- camera ([focus]) ------------------------------------------------------------------------
  const IDENTITY = { cx: W / 2, cy: H / 2, sc: 1, rect: null, d: 0 };
  /** Where the camera looks when it focuses an element now (its current place), or null if it can't. */
  function cameraFor(s, f) {
    if (!rendered(f.target)) return null;
    const r = boxOf(s, f.target);
    if (!r || r.w < 4 || r.h < 4) return null; // invisible or tiny: no zoom into nothing
    // [focus id 1.6] zooms exactly that much; otherwise at most f.zoom and never more than fits the element.
    const sc = f.exact ? f.zoom : Math.max(1, Math.min(f.zoom, 0.72 * W / r.w, 0.72 * H / r.h));
    const d = f.dim === false ? 0 : f.dim == null || f.dim === true ? 1 : +f.dim; // [pan]: 0, [focus id dim=0.5]
    return { cx: r.x + r.w / 2, cy: r.y + r.h / 2, sc, rect: r, d };
  }
  function lerpCam(a, b, z) {
    if (z <= 0) return a;
    if (z >= 1) return b;
    const rect = a.rect && b.rect ? { x: a.rect.x + (b.rect.x - a.rect.x) * z, y: a.rect.y + (b.rect.y - a.rect.y) * z,
      w: a.rect.w + (b.rect.w - a.rect.w) * z, h: a.rect.h + (b.rect.h - a.rect.h) * z } : (b.rect || a.rect);
    return { cx: a.cx + (b.cx - a.cx) * z, cy: a.cy + (b.cy - a.cy) * z, sc: a.sc * Math.pow(b.sc / a.sc, z), rect,
      d: a.d + (b.d - a.d) * z };
  }
  /** The camera at time t, considering focus i and the ones before it: a focus starts from wherever the
   * camera is when it begins (so two focuses in a row pan from one to the other). */
  function cameraAt(s, t, upto = s.focusItems.length - 1) {
    for (let i = upto; i >= 0; i--) {
      const f = s.focusItems[i];
      const end = f.out ? f.end + f.outDuration : f.end;
      if (t < f.start - 1e-6 || t > end + 1e-6) continue;
      const target = cameraFor(s, f) || IDENTITY;
      const from = i > 0 ? cameraAt(s, f.start, i - 1) : IDENTITY;
      let cam = lerpCam(from, target, easeInOut(clamp01((t - f.start) / f.in)));
      if (f.out && t > f.end) cam = lerpCam(cam, IDENTITY, easeInOut(clamp01((t - f.end) / f.outDuration)));
      return cam;
    }
    return IDENTITY;
  }

  /** The camera transform (in slide coordinates), and the dimming around the focused element. */
  function focusTransform(s, cam) {
    if (cam.sc === 1 && cam.d <= 0) {
      if (s.dimKey !== '0') { s.dim.style.opacity = '0'; s.dimKey = '0'; }
      return { css: '', key: '' };
    }
    const sc = cam.sc;
    let tx = W / 2 - sc * cam.cx, ty = H / 2 - sc * cam.cy;
    // Never show outside the slide. At scale 1 there is nothing to pan.
    tx = Math.min(0, Math.max(W - sc * W, tx));
    ty = Math.min(0, Math.max(H - sc * H, ty));
    if (cam.rect) {
      // Room for a box mark's ring (14 px out, 5 px stroke) inside the bright area. The dim layer is scaled
      // with the slide, so this is in slide pixels and must not shrink with the zoom.
      const r = cam.rect, pad = 22;
      const dk = `${r.x.toFixed(2)},${r.y.toFixed(2)},${r.w.toFixed(2)},${r.h.toFixed(2)},${cam.d.toFixed(4)}`;
      if (s.dimKey !== dk) {
        Object.assign(s.dim.style, {
          left: `${r.x - pad}px`, top: `${r.y - pad}px`, width: `${r.w + 2 * pad}px`, height: `${r.h + 2 * pad}px`,
          borderRadius: '18px', opacity: String(cam.d),
        });
        s.dimKey = dk;
      }
    } else if (s.dimKey !== '0') {
      s.dim.style.opacity = '0';
      s.dimKey = '0';
    }
    const key = `f${sc.toFixed(4)}:${tx.toFixed(2)}:${ty.toFixed(2)}:${cam.d.toFixed(4)}` +
      (cam.rect ? `:${cam.rect.x.toFixed(1)},${cam.rect.y.toFixed(1)},${cam.rect.w.toFixed(1)},${cam.rect.h.toFixed(1)}` : '');
    return { css: `translate(${tx}px, ${ty}px) scale(${sc})`, key };
  }

  /** Put one slide into its state at time t (its own CSS/SVG animations at tAnim, default t). */
  function slideState(s, t, tAnim = t) {
    let key = '';
    let moving = false;
    for (const it of s.items) {
      const [idx, p] = stateOf(it, t);
      if (idx !== it.active) {
        if (it.active >= 0) it.handlers[it.active].clear();
        it.active = idx;
        it.lastP = -1;
      }
      if (idx >= 0 && p !== it.lastP) {
        it.handlers[idx].apply(p);
        it.lastP = p;
      }
      key += `|${idx}:${p > 0 && p < 1 ? p.toFixed(4) : p}`;
      if (p > 0 && p < 1) moving = true;
    }
    for (const c of s.css) {
      c.a.currentTime = Math.max(0, tAnim - c.base) * 1000;
      const ct = c.a.effect.getComputedTiming();
      if (ct.endTime === Infinity || (ct.localTime > ct.delay && ct.localTime < ct.endTime)) moving = true;
    }
    for (const sm of s.smil) {
      sm.svg.setCurrentTime(Math.max(0, tAnim - (sm.base != null ? sm.base : contentStart(s))));
      moving = true; // SMIL has no cheap "finished" test: render every frame of such a slide
    }
    for (const ac of s.actItems) {
      const p = ac.apply(t);
      key += `|a${p.toFixed(4)}`;
      if (p > 0 && p < 1) moving = true;
    }
    for (const em of s.emphItems) {
      const p = em.apply(t);
      if (p > 0 && p < 1) { moving = true; key += `|e${p.toFixed(4)}`; }
    }
    for (const am of s.ambientItems) {
      const p = am.apply(t);
      key += `|am${p.toFixed(4)}`;
      if (p > 0 && p < 1) moving = true;
    }
    // Marks and camera last: they measure elements in their state at t.
    for (const mk of s.markItems) {
      const [p, fade, geom] = mk.apply(t);
      key += `|m${p.toFixed(4)}:${fade.toFixed(4)}:${geom || ''}`;
      if ((p > 0 && p < 1) || (fade > 0 && fade < 1)) moving = true;
    }
    const cam = s.focusItems.length ? cameraAt(s, t) : IDENTITY;
    return { key, moving, cam };
  }

  const scaleAbout = (k) => `translate(${W / 2}px, ${H / 2}px) scale(${k}) translate(${-W / 2}px, ${-H / 2}px)`;
  const easeInOutSine = (p) => -(Math.cos(Math.PI * p) - 1) / 2;
  const TSOFT = 14; // soft edge of the slide wipe, in % of the width

  /** Styles for the outgoing and the incoming slide at progress q of a transition. */
  function transitionStyles(effect, q) {
    const out = {}, inc = {};
    let veilOpacity = 0;
    if (effect === 'fade') {
      inc.opacity = easeInOutSine(q); inc.backdrop = true;
    } else if (effect === 'dip') {
      if (q < 0.5) { inc.opacity = 0; veilOpacity = easeInOutSine(q * 2); } else { out.opacity = 0; veilOpacity = easeInOutSine((1 - q) * 2); }
    } else if (effect.startsWith('push-')) {
      const e = easeInOut(q);
      const [dx, dy] = { 'push-left': [-W, 0], 'push-right': [W, 0], 'push-up': [0, -H], 'push-down': [0, H] }[effect];
      out.transform = `translate(${dx * e}px, ${dy * e}px)`;
      inc.transform = `translate(${-dx * (1 - e)}px, ${-dy * (1 - e)}px)`;
    } else if (effect === 'zoom') {
      const e = easeInOutSine(q);
      out.transform = scaleAbout(1 + 0.1 * e);
      inc.transform = scaleAbout(0.94 + 0.06 * easeOutQuint(q));
      inc.opacity = e; inc.backdrop = true;
    } else if (effect === 'wipe') {
      const x = -TSOFT + (100 + TSOFT) * easeInOut(q);
      inc.mask = `linear-gradient(90deg, #000 ${x.toFixed(3)}%, transparent ${(x + TSOFT).toFixed(3)}%)`;
      inc.backdrop = true;
    } else if (effect === 'morph') {
      inc.opacity = easeInOutSine(q);
      inc.backdrop = true;
    }
    return { out, inc, veil: veilOpacity };
  }

  function place(s, focusCss, extra, z) {
    const tf = extra.transform ? (focusCss ? `${extra.transform} ${focusCss}` : extra.transform) : focusCss;
    const op = extra.opacity != null ? String(extra.opacity) : '';
    const mk = extra.mask || '';
    const bd = extra.backdrop ? '1' : '0';
    const pk = `${tf}|${op}|${mk}|${bd}|${z}`;
    if (s.placeKey === pk) return;
    s.placeKey = pk;
    s.hasTransform = !!tf;
    setStyle(s, 'transform-origin', tf ? '0 0' : null);
    setStyle(s, 'transform', tf || null);
    setStyle(s, 'opacity', op || null);
    setStyle(s, 'mask-image', mk || null);
    setStyle(s, '-webkit-mask-image', mk || null);
    for (const p of ['background-color', 'background-image', 'background-size', 'background-position', 'background-repeat']) {
      setStyle(s, p, extra.backdrop && s.backdrop && s.backdrop[p] ? s.backdrop[p] : null);
    }
    s.el.style.setProperty('z-index', String(z), 'important');
    s.layer.style.zIndex = String(z + 1);
  }

  function clearTransformForMeasure(s) {
    if (s.hasTransform && (s.focusItems.length || s.markItems.length || s.actItems.length)) {
      setStyle(s, 'transform-origin', null);
      setStyle(s, 'transform', null);
      s.hasTransform = false;
      s.placeKey = null;
    }
  }

  function seek(t) {
    if (activeMorphs.length) clearMorphs();
    t = Math.max(0, Math.min(t, Math.max(0, TL.duration - 1e-4)));
    lastT = t;
    const si = slideAt(t);
    const s = slides[si];
    const pi = prevActive(si);
    const prev = pi >= 0 && s && s.transition && t < s.start + s.transition.duration ? slides[pi] : null;
    const now = prev ? [pi, si] : [si];
    if (shown.length !== now.length || shown[0] !== now[0] || (now.length > 1 && shown[1] !== now[1])) {
      for (const i of shown) {
        const o = slides[i];
        if (!now.includes(i) && o && o.el) {
          place(o, '', {}, 1);
          setStyle(o, 'z-index', null);
          o.placeKey = null;
          if (o.dimKey !== '0') { o.dim.style.opacity = '0'; o.dimKey = '0'; }
        }
      }
      slides.forEach((o, i) => {
        if (o.el) o.el.classList.toggle('ss-off', !now.includes(i));
        if (o.layer) o.layer.classList.toggle('ss-off', !now.includes(i));
      });
      shown = now;
    }
    current = si;
    if (!s || !s.el) return `s${si}`;
    let key = `s${si}`;
    let moving = false;
    let tr = null;
    if (prev && prev.el) {
      clearTransformForMeasure(prev);
      const q = clamp01((t - s.start) / s.transition.duration);
      tr = transitionStyles(s.transition.effect, q);
      // The outgoing slide stays as it ended, but its own looping animations keep running.
      const ps = slideState(prev, s.start - 1e-4, t);
      // A camera still zoomed in at the slide's end eases back out during the first part of the transition.
      const pf = focusTransform(prev, lerpCam(ps.cam, IDENTITY, easeInOut(clamp01(q / 0.4))));
      place(prev, pf.css, tr.out, 1);
      key += `|P${ps.key}|${pf.key}|T${q.toFixed(4)}`;
      moving = true;
    }
    clearTransformForMeasure(s);
    const cs = slideState(s, t);
    const cf = focusTransform(s, cs.cam);
    place(s, cf.css, tr ? tr.inc : {}, 3);
    if (prev && prev.el && tr) {
      const q = clamp01((t - s.start) / s.transition.duration);
      key += applyMorphs(prev, s, q);
    }
    const nextVeil = tr ? String(tr.veil) : '0';
    if (veilOp !== nextVeil) { veil.style.opacity = nextVeil; veilOp = nextVeil; }
    key += cs.key + '|' + cf.key;
    moving = moving || cs.moving;
    return moving ? `${key}|t${t.toFixed(4)}` : key;
  }

  /** Run-length encoded unique frames for a slide: [[frameIndex, repeatCount], ...].
   * Runs inside JS without Playwright IPC roundtrips, returning exact seek() deduplication runs. */
  function planSlide(si, fps, totalFrames) {
    const s = slides[si];
    if (!s) return [];
    const n = totalFrames || Math.max(1, Math.round(s.duration * fps));
    const runs = [];
    let lastKey = null;
    for (let f = 0; f < n; f++) {
      const key = seek(s.start + f / fps);
      if (key !== lastKey || !runs.length) {
        runs.push([f, 1]);
        lastKey = key;
      } else {
        runs[runs.length - 1][1]++;
      }
    }
    return runs;
  }

  function planSlides(specs, fps) {
    const out = {};
    for (const [si, n] of specs) out[si] = planSlide(si, fps, n);
    return out;
  }

  // --- reports for Studio --------------------------------------------------------------------
  function label(el) {
    const txt = (el.getAttribute('aria-label') || el.getAttribute('alt') || el.textContent || '').trim().replace(/\s+/g, ' ');
    return txt ? txt.slice(0, 40) : el.id ? '#' + el.id : el.tagName.toLowerCase();
  }

  function cssAnimations() {
    return cssAnims.map((c) => {
      const ct = c.a.effect.getComputedTiming();
      const host = c.target.closest('[data-ss-el]');
      return {
        slide: c.slide, key: host ? Number(host.getAttribute('data-ss-el')) : null, label: label(c.target),
        name: c.a.animationName, start: c.base + (ct.delay || 0) / 1000,
        duration: ct.activeDuration === Infinity ? null : ct.activeDuration / 1000,
      };
    });
  }

  /** Elements outside the stage or clipped. Each slide is checked at the moments its elements have
   * fully entered and at its end, so the result doesn't depend on where the playhead is. */
  const SMALL_TEXT = 24; // px on a 1080-high stage: smaller is hard to read in a video
  const EDGE = 40; // px: text closer to the stage edge than this looks cramped (and TVs may crop it)
  function layoutReport() {
    const keep = lastT;
    const out = [];
    const seen = new Set(), soft = new Set(); // outside/clipped, and the design-rule warnings (small, edge)
    for (const s of slides) {
      if (!s.el) continue;
      const end = s.start + s.duration - 1e-3;
      const times = new Set([end]);
      for (const it of s.items) {
        it.events.forEach((ev, i) => { if (ev.type === 'enter') times.add(Math.min(end, ev.start + it.spans[i] + 1e-3)); });
      }
      // The lesson's own CSS animations: through one whole cycle (two if it alternates), so a loop that swings
      // off the stage at its furthest point is caught too.
      for (const c of s.css) {
        const ct = c.a.effect.getComputedTiming();
        const cycle = (ct.duration || 0) / 1000;
        if (!(cycle > 0)) continue;
        const from = c.base + (ct.delay || 0) / 1000;
        const dir = c.a.effect.getTiming().direction || 'normal';
        const span = Math.min(cycle * (dir.startsWith('alternate') ? 2 : 1) * Math.min(ct.iterations || 1, 2), end - from);
        for (let k = 1; k <= 16 && span > 0; k++) times.add(Math.min(end, from + (span * k) / 16));
      }
      for (const t of Array.from(times).sort((a, b) => a - b)) {
        seek(t);
        const { sr, k } = slideFrame(s);
        const reported = [];
        for (const el of s.el.querySelectorAll('[data-ss-el]')) {
          const key = Number(el.getAttribute('data-ss-el'));
          if (seen.has(key) || reported.some((r) => r.contains(el))) continue;
          // Only elements that are fully in at this moment (not entering, not gone).
          let hidden = false;
          for (let n = el; n && n !== s.el; n = n.parentElement) {
            const it = itemsByKey.get(Number(n.getAttribute('data-ss-el')));
            if (!it) continue;
            const [idx, p] = stateOf(it, t);
            if (idx < 0 ? it.events[0].type === 'enter' : (it.events[idx].type !== 'enter' || p < 1)) { hidden = true; break; }
          }
          if (hidden) continue;
          const r = el.getBoundingClientRect();
          if (r.width < 1 || r.height < 1) continue;
          const x = (r.left - sr.left) / k, y = (r.top - sr.top) / k, w = r.width / k, h = r.height / k;
          if (x < -2 || y < -2 || x + w > W + 2 || y + h > H + 2) {
            out.push({ slide: s.index, key, label: label(el), kind: 'outside' });
            reported.push(el); seen.add(key);
            continue;
          }
          const cs = getComputedStyle(el);
          if ((cs.overflowY !== 'visible' && el.scrollHeight > el.clientHeight + 2) ||
              (cs.overflowX !== 'visible' && el.scrollWidth > el.clientWidth + 2)) {
            out.push({ slide: s.index, key, label: label(el), kind: 'clipped' });
            reported.push(el); seen.add(key);
            continue;
          }
          // Design rules (SKILL.md): readable text, kept off the edges. Only for elements with text of their own,
          // measured on a 1080-high stage.
          const own = Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim());
          if (!own || el.closest('svg, math') || soft.has(key)) continue;
          const u = H / 1080, fs = parseFloat(cs.fontSize) / u;
          if (fs < SMALL_TEXT - 0.5) {
            out.push({ slide: s.index, key, label: label(el), kind: 'small', size: Math.round(fs) });
            soft.add(key);
          } else if (x < EDGE * u || y < EDGE * u || x + w > W - EDGE * u || y + h > H - EDGE * u) {
            out.push({ slide: s.index, key, label: label(el), kind: 'edge' });
            soft.add(key);
          }
        }
      }
    }
    seek(keep);
    return out;
  }

  function elementAt(x, y) {
    let el = document.elementFromPoint(x, y);
    while (el && !(el.hasAttribute && el.hasAttribute('data-ss-el'))) {
      if (el.hasAttribute && el.hasAttribute('data-ss-slide')) return null;
      el = el.parentElement;
    }
    return el ? Number(el.getAttribute('data-ss-el')) : null;
  }

  function highlight(key) {
    if (key == null || current < 0) { outline.style.display = 'none'; return; }
    const el = slides[current].elsByKey.get(key) || (slides[current].el && slides[current].el.querySelector(`[data-ss-el="${key}"]`));
    if (!el) { outline.style.display = 'none'; return; }
    const r = el.getBoundingClientRect();
    Object.assign(outline.style, { display: 'block', left: `${r.left - 6}px`, top: `${r.top - 6}px`,
      width: `${r.width + 12}px`, height: `${r.height + 12}px` });
  }

  function rectOf(key) {
    if (key == null || current < 0) return null;
    const el = slides[current].elsByKey.get(key) || (slides[current].el && slides[current].el.querySelector(`[data-ss-el="${key}"]`));
    if (!el) return null;
    const r = el.getBoundingClientRect();
    if (r.width < 1 && r.height < 1) return null;
    return { x: r.left, y: r.top, w: r.width, h: r.height };
  }

  function editableInfo(key) {
    if (key == null || current < 0) return null;
    const el = slides[current].elsByKey.get(key) || (slides[current].el && slides[current].el.querySelector(`[data-ss-el="${key}"]`));
    if (!el || el.children.length > 0 || el.closest('svg, math')) return null;
    const r = el.getBoundingClientRect();
    if (r.width < 1 && r.height < 1) return null;
    return { key, text: el.textContent || '', rect: { x: r.left, y: r.top, w: r.width, h: r.height } };
  }

  async function waitForAssets() {
    for (const img of document.images) img.loading = 'eager';
    const imgs = Array.from(document.images).map((img) => (img.complete ? null : img.decode().catch(() => null)));
    await Promise.all([document.fonts ? document.fonts.ready : null, ...imgs]);
  }

  const ready = (async () => {
    if (document.readyState === 'loading') await new Promise((r) => document.addEventListener('DOMContentLoaded', r, { once: true }));
    await waitForAssets();
    setup();
    seek(0);
    return true;
  })();

  window.eumolpus = {
    ready, seek, planSlide, planSlides, duration: TL.duration, timeline: TL, slideAt, cssAnimations, layoutReport, elementAt, highlight, rectOf, editableInfo,
    missingSlides: () => slides.filter((s) => !s.el).map((s) => s.index + 1),
  };
})();
