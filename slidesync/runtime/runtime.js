/* SlideSync runtime: lays out the slides of a lesson and puts the page into the exact state of any
 * point in time. Preview (Studio) and render (headless Chromium) use the same code, so what the
 * timeline shows is what the video shows.
 *
 *   slidesync.ready            Promise, resolves when fonts, images and animations are set up
 *   slidesync.seek(t)          show time t (seconds); returns a key that changes only when the frame does
 *   slidesync.duration         length of the lesson
 *   slidesync.cssAnimations()  the lesson's own CSS animations, for the timeline
 *   slidesync.layoutReport()   elements outside the stage or clipped
 *   slidesync.elementAt(x, y)  element key under a stage point (preview selection)
 *   slidesync.highlight(key)   outline an element (preview), null to clear
 *   slidesync.rectOf(key)      where an element is on the stage now ({x, y, w, h}), or null
 *
 * Each slide gets a layer above it (marks, focus dimming) that moves with the slide, so slide
 * transitions, camera moves and marks compose.
 *
 * Injected by SlideSync; lessons never include it themselves. No dependencies.
 */
(() => {
  'use strict';
  const CFG = window.__SLIDESYNC__ || {};
  const TL = CFG.timeline;
  const [W, H] = TL.size;
  const EASE_IN = 'cubic-bezier(0.22, 1, 0.36, 1)';   // entrances: fast start, soft landing
  const EASE_OUT = 'cubic-bezier(0.55, 0, 1, 0.45)';  // exits: accelerate away
  const easeOutQuint = (p) => 1 - Math.pow(1 - p, 5);
  const easeInOut = (p) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2);
  const clamp01 = (x) => (x < 0 ? 0 : x > 1 ? 1 : x);

  document.documentElement.style.setProperty('--ss-w', W + 'px');
  document.documentElement.style.setProperty('--ss-h', H + 'px');
  document.documentElement.classList.add('ss-' + (CFG.mode || 'preview'));

  // Keyframes per effect (entrance direction). "replace" properties override the element's own
  // value; "add" (transform) is composited on top of the element's own transform.
  const EFFECTS = {
    fade: { replace: [{ opacity: 0 }, { opacity: 1 }] },
    appear: { replace: [{ opacity: 0 }, { opacity: 1 }] },
    wipe: { replace: [{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)' }] },
    'slide-left': { replace: [{ opacity: 0 }, { opacity: 1 }], add: [{ transform: 'translateX(90px)' }, { transform: 'translateX(0px)' }] },
    'slide-right': { replace: [{ opacity: 0 }, { opacity: 1 }], add: [{ transform: 'translateX(-90px)' }, { transform: 'translateX(0px)' }] },
    'slide-up': { replace: [{ opacity: 0 }, { opacity: 1 }], add: [{ transform: 'translateY(70px)' }, { transform: 'translateY(0px)' }] },
    'slide-down': { replace: [{ opacity: 0 }, { opacity: 1 }], add: [{ transform: 'translateY(-70px)' }, { transform: 'translateY(0px)' }] },
    zoom: { replace: [{ opacity: 0 }, { opacity: 1 }], add: [{ transform: 'scale(0.85)' }, { transform: 'scale(1)' }] },
    pop: {
      replace: [{ opacity: 0, offset: 0 }, { opacity: 1, offset: 0.6 }, { opacity: 1, offset: 1 }],
      add: [{ transform: 'scale(0.55)', offset: 0 }, { transform: 'scale(1.07)', offset: 0.65 }, { transform: 'scale(1)', offset: 1 }],
    },
  };

  const reverse = (frames) => frames.slice().reverse().map((f) => ({ ...f, offset: f.offset == null ? null : 1 - f.offset }));
  const ms = (s) => Math.max(s, 0.001) * 1000;

  // --- one handler per animation event -------------------------------------------------------
  function waapiHandler(el, effect, type, duration) {
    const def = EFFECTS[effect] || EFFECTS.fade;
    const easing = type === 'enter' ? EASE_IN : EASE_OUT;
    const anims = [];
    const make = (frames, composite) => {
      const kf = type === 'enter' ? frames : reverse(frames);
      const a = el.animate(kf.map((f) => { const g = { ...f }; if (g.offset == null) delete g.offset; return g; }),
        { duration: ms(duration), fill: 'both', easing, composite });
      a.pause();
      a.cancel();
      anims.push(a);
    };
    if (def.replace) make(def.replace, 'replace');
    if (def.add) make(def.add, 'add');
    return {
      apply(p) { for (const a of anims) { a.currentTime = p * ms(duration); } },
      clear() { for (const a of anims) a.cancel(); },
    };
  }

  const GEOMETRY = 'path,line,polyline,polygon,circle,ellipse,rect';
  function drawHandler(el, type, duration) {
    const shapes = (el.matches(GEOMETRY) ? [el] : []).concat(Array.from(el.querySelectorAll(GEOMETRY)));
    const items = [];
    for (const s of shapes) {
      let len = 0;
      try { len = s.getTotalLength(); } catch (e) { len = 0; }
      if (len > 0) items.push({ s, len, dash: s.style.strokeDasharray, off: s.style.strokeDashoffset, fo: s.style.fillOpacity });
    }
    if (!items.length) return waapiHandler(el, 'wipe', type, duration);
    const orig = el.style.opacity;
    return {
      apply(p) {
        const q = type === 'enter' ? easeInOut(p) : 1 - easeInOut(p);
        el.style.opacity = q <= 0 ? '0' : orig;
        for (const it of items) {
          it.s.style.strokeDasharray = `${it.len} ${it.len}`;
          it.s.style.strokeDashoffset = String(it.len * (1 - q));
          it.s.style.fillOpacity = String(clamp01((q - 0.6) / 0.4));
        }
      },
      clear() {
        el.style.opacity = orig;
        for (const it of items) {
          it.s.style.strokeDasharray = it.dash; it.s.style.strokeDashoffset = it.off; it.s.style.fillOpacity = it.fo;
        }
      },
    };
  }

  const typed = new WeakMap();
  function typeHandler(el, type, duration) {
    let chars = typed.get(el);
    if (!chars) {
      chars = [];
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      const nodes = [];
      while (walker.nextNode()) if (walker.currentNode.nodeValue.trim()) nodes.push(walker.currentNode);
      for (const node of nodes) {
        const frag = document.createDocumentFragment();
        for (const ch of node.nodeValue) {
          if (/\s/.test(ch)) { frag.appendChild(document.createTextNode(ch)); continue; }
          const span = document.createElement('span');
          span.className = 'ss-ch';
          span.textContent = ch;
          frag.appendChild(span);
          chars.push(span);
        }
        node.parentNode.replaceChild(frag, node);
      }
      typed.set(el, chars);
    }
    if (!chars.length) return waapiHandler(el, 'fade', type, duration);
    return {
      apply(p) {
        const n = Math.round((type === 'enter' ? p : 1 - p) * chars.length);
        chars.forEach((c, i) => { c.style.visibility = i < n ? '' : 'hidden'; });
      },
      clear() { chars.forEach((c) => { c.style.visibility = ''; }); },
    };
  }

  function handlerFor(el, ev) {
    if (ev.effect === 'draw') return drawHandler(el, ev.type, ev.duration);
    if (ev.effect === 'type') return typeHandler(el, ev.type, ev.duration);
    return waapiHandler(el, ev.effect, ev.type, ev.duration);
  }

  // --- setup ---------------------------------------------------------------------------------
  let sections = [];
  const slides = TL.slides.map((s) => ({
    ...s, marks: s.marks || [], transition: s.transition || null,
    el: null, layer: null, dim: null, svg: null, items: [], focusItems: [], markItems: [], css: [], orig: {}, backdrop: null,
  }));
  let veil = null;
  let outline = null;
  const SVGNS = 'http://www.w3.org/2000/svg';
  // Inline style properties the runtime sets on a slide; the lesson's own values are put back after.
  const OWN_PROPS = ['transform', 'transform-origin', 'opacity', 'z-index', 'mask-image', '-webkit-mask-image',
    'background-color', 'background-image', 'background-size', 'background-position', 'background-repeat'];

  function enterStartOf(node) {
    for (let n = node; n && n !== document.body; n = n.parentElement) {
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

  const itemsByKey = new Map();
  let cssAnims = [];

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

  // --- highlight marks ([mark id]) ---------------------------------------------------------------
  /** The lines of text inside an element, in slide coordinates. */
  function textLines(el, sr) {
    const range = document.createRange();
    range.selectNodeContents(el);
    const lines = [];
    for (const r of range.getClientRects()) {
      if (r.width < 1 || r.height < 1) continue;
      const mid = (r.top + r.bottom) / 2;
      const line = lines.find((l) => Math.abs((l.top + l.bottom) / 2 - mid) < Math.min(l.bottom - l.top, r.height) / 2);
      if (line) {
        line.left = Math.min(line.left, r.left); line.right = Math.max(line.right, r.right);
        line.top = Math.min(line.top, r.top); line.bottom = Math.max(line.bottom, r.bottom);
      } else lines.push({ left: r.left, right: r.right, top: r.top, bottom: r.bottom });
    }
    lines.sort((a, b) => a.top - b.top);
    return lines.map((l) => ({ x: l.left - sr.left, y: l.top - sr.top, w: l.right - l.left, h: l.bottom - l.top }));
  }

  function svgEl(tag, attrs) {
    const n = document.createElementNS(SVGNS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    return n;
  }

  function makeMark(s, m) {
    const target = s.el.querySelector(`[data-ss-el="${m.key}"]`);
    if (!target) return null;
    const sr = s.el.getBoundingClientRect();
    const er = target.getBoundingClientRect();
    const box = { x: er.left - sr.left, y: er.top - sr.top, w: er.width, h: er.height };
    const lines = textLines(target, sr);
    const text = lines.length ? lines.reduce((a, l) => ({
      x: Math.min(a.x, l.x), y: Math.min(a.y, l.y), r: Math.max(a.r, l.x + l.w), b: Math.max(a.b, l.y + l.h),
    }), { x: Infinity, y: Infinity, r: -Infinity, b: -Infinity }) : null;
    const area = text && m.style !== 'box' && m.style !== 'circle' ? { x: text.x, y: text.y, w: text.r - text.x, h: text.b - text.y } : box;
    const own = getComputedStyle(target).getPropertyValue('--ss-mark-color').trim();
    const color = m.color || own || (m.style === 'highlight' ? '#ffd23f' : '#f2542d');
    const g = svgEl('g', { opacity: '0' });
    s.svg.appendChild(g);
    const strokes = []; // {node, len}
    const sweeps = []; // highlighter rectangles {node, w}
    const stroke = (d, width) => {
      const p = svgEl('path', { d, fill: 'none', stroke: color, 'stroke-width': String(width), 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
      g.appendChild(p);
      strokes.push({ node: p, len: p.getTotalLength() || 1 });
    };
    if (m.style === 'highlight') {
      for (const l of (lines.length ? lines : [area])) {
        const r = svgEl('rect', { x: String(l.x - 6), y: String(l.y + l.h * 0.06), height: String(l.h * 0.9), width: '0',
          rx: String(Math.min(6, l.h * 0.15)), fill: color, 'fill-opacity': '0.42' });
        g.appendChild(r);
        sweeps.push({ node: r, w: l.w + 12 });
      }
    } else if (m.style === 'underline') {
      for (const l of (lines.length ? lines : [area])) {
        const sw = Math.max(4, Math.min(12, l.h * 0.11));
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
    const total = strokes.reduce((a, x) => a + x.len, 0) || sweeps.reduce((a, x) => a + x.w, 0) || 1;
    for (const st of strokes) st.node.style.strokeDasharray = `${st.len} ${st.len}`;
    return {
      m,
      apply(t) {
        if (t < m.start - 1e-6 || (m.out && t >= m.end + m.outDuration)) { g.setAttribute('opacity', '0'); return [0, 0]; }
        const p = m.in <= 0 ? 1 : clamp01((t - m.start) / m.in);
        const fade = m.out && t > m.end ? 1 - clamp01((t - m.end) / m.outDuration) : 1;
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
        return [p, fade];
      },
    };
  }

  function setup() {
    sections = Array.from(document.querySelectorAll('[data-ss-slide]'));
    slides.forEach((s) => { s.el = document.querySelector(`[data-ss-slide="${s.index}"]`); });
    // The lesson's own CSS animations, before we add ours.
    const own = document.getAnimations().filter((a) => a.constructor && a.constructor.name === 'CSSAnimation');
    for (const s of slides) {
      if (!s.el) continue;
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
      for (const f of s.focus) {
        const target = s.el.querySelector(`[data-ss-el="${f.key}"]`);
        if (!target) continue;
        const r = target.getBoundingClientRect();
        const sr = s.el.getBoundingClientRect();
        s.focusItems.push({ ...f, rect: { x: r.left - sr.left, y: r.top - sr.top, w: r.width, h: r.height } });
      }
    }
    for (const s of slides) {
      if (!s.el) continue;
      for (const e of s.elements) {
        const el = s.el.querySelector(`[data-ss-el="${e.key}"]`);
        if (!el) continue;
        const item = { ...e, el, handlers: e.events.map((ev) => handlerFor(el, ev)), active: -1 };
        s.items.push(item);
        itemsByKey.set(e.key, item);
      }
      // Marks are measured with every element in its final place (no animation applied yet).
      for (const m of s.marks) { const mk = makeMark(s, m); if (mk) s.markItems.push(mk); }
    }
    for (const a of own) {
      const target = a.effect && a.effect.target;
      if (!target) continue;
      const sec = target.closest('[data-ss-slide]');
      const si = sec ? sections.indexOf(sec) : -1;
      if (si < 0) continue;
      const enter = enterStartOf(target);
      const base = enter != null ? enter : slides[si].start;
      a.pause();
      cssAnims.push({ a, slide: si, base, target });
      slides[si].css.push(cssAnims[cssAnims.length - 1]);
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

  function slideAt(t) {
    for (let i = slides.length - 1; i >= 0; i--) if (t >= slides[i].start - 1e-6) return i;
    return 0;
  }

  function stateOf(item, t) {
    const evs = item.events;
    let idx = -1;
    for (let i = 0; i < evs.length; i++) if (evs[i].start <= t + 1e-6) idx = i;
    if (idx < 0) return evs[0].type === 'enter' ? [0, 0] : [-1, 1];
    const ev = evs[idx];
    return [idx, ev.duration <= 0 ? 1 : clamp01((t - ev.start) / ev.duration)];
  }

  function focusAt(s, t) {
    for (const f of s.focusItems) {
      const outEnd = f.out ? f.end + f.outDuration : f.end;
      if (t < f.start || t > outEnd + 1e-6) continue;
      let z = 1;
      if (t < f.start + f.in) z = easeInOut(clamp01((t - f.start) / f.in));
      else if (f.out && t > f.end) z = 1 - easeInOut(clamp01((t - f.end) / f.outDuration));
      return { f, z };
    }
    return null;
  }

  /** The camera transform of a focus (in slide coordinates), and the dimming around its element. */
  function focusTransform(s, fz) {
    if (!fz || fz.z <= 0) {
      s.dim.style.opacity = '0';
      return { css: '', key: '' };
    }
    const { f, z } = fz;
    const r = f.rect;
    const target = Math.max(1, Math.min(3, 0.72 * W / Math.max(r.w, 1), 0.72 * H / Math.max(r.h, 1)));
    const sc = 1 + (target - 1) * z;
    const cx = r.x + r.w / 2, cy = r.y + r.h / 2;
    let tx = cx + (W / 2 - cx) * z - sc * cx;
    let ty = cy + (H / 2 - cy) * z - sc * cy;
    tx = Math.min(0, Math.max(W - sc * W, tx));
    ty = Math.min(0, Math.max(H - sc * H, ty));
    const pad = 14 / sc;
    Object.assign(s.dim.style, {
      left: `${r.x - pad}px`, top: `${r.y - pad}px`, width: `${r.w + 2 * pad}px`, height: `${r.h + 2 * pad}px`,
      borderRadius: `${16 / sc}px`, opacity: String(z),
    });
    return { css: `translate(${tx}px, ${ty}px) scale(${sc})`, key: `f${f.key}:${z.toFixed(4)}` };
  }

  /** Put one slide into its state at time t. */
  function slideState(s, t) {
    let key = '';
    let moving = false;
    for (const it of s.items) {
      const [idx, p] = stateOf(it, t);
      if (idx !== it.active) {
        if (it.active >= 0) it.handlers[it.active].clear();
        it.active = idx;
      }
      if (idx >= 0) it.handlers[idx].apply(p);
      key += `|${idx}:${p > 0 && p < 1 ? p.toFixed(4) : p}`;
      if (p > 0 && p < 1) moving = true;
    }
    for (const c of s.css) {
      c.a.currentTime = Math.max(0, t - c.base) * 1000;
      const ct = c.a.effect.getComputedTiming();
      if (ct.endTime === Infinity || (ct.localTime > ct.delay && ct.localTime < ct.endTime)) moving = true;
    }
    for (const mk of s.markItems) {
      const [p, fade] = mk.apply(t);
      key += `|m${p.toFixed(4)}:${fade.toFixed(4)}`;
      if ((p > 0 && p < 1) || (fade > 0 && fade < 1)) moving = true;
    }
    return { key, moving, focus: focusAt(s, t) };
  }

  const scaleAbout = (k) => `translate(${W / 2}px, ${H / 2}px) scale(${k}) translate(${-W / 2}px, ${-H / 2}px)`;
  const easeInOutSine = (p) => -(Math.cos(Math.PI * p) - 1) / 2;
  const SOFT = 14; // soft edge of the wipe, in % of the width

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
      const x = -SOFT + (100 + SOFT) * easeInOut(q);
      inc.mask = `linear-gradient(90deg, #000 ${x.toFixed(3)}%, transparent ${(x + SOFT).toFixed(3)}%)`;
      inc.backdrop = true;
    }
    return { out, inc, veil: veilOpacity };
  }

  function place(s, focusCss, extra, z) {
    const tf = [extra.transform || '', focusCss].filter(Boolean).join(' ');
    setStyle(s, 'transform-origin', tf ? '0 0' : null);
    setStyle(s, 'transform', tf || null);
    setStyle(s, 'opacity', extra.opacity != null ? String(extra.opacity) : null);
    setStyle(s, 'mask-image', extra.mask || null);
    setStyle(s, '-webkit-mask-image', extra.mask || null);
    for (const p of ['background-color', 'background-image', 'background-size', 'background-position', 'background-repeat']) {
      setStyle(s, p, extra.backdrop && s.backdrop && s.backdrop[p] ? s.backdrop[p] : null);
    }
    s.el.style.setProperty('z-index', String(z), 'important');
    s.layer.style.zIndex = String(z + 1);
  }

  function seek(t) {
    t = Math.max(0, Math.min(t, TL.duration - 1e-4));
    const si = slideAt(t);
    const s = slides[si];
    const prev = si > 0 && s.transition && t < s.start + s.transition.duration ? slides[si - 1] : null;
    const now = prev ? [si - 1, si] : [si];
    if (now.join() !== shown.join()) {
      for (const i of shown) {
        const o = slides[i];
        if (!now.includes(i) && o && o.el) { place(o, '', {}, 1); setStyle(o, 'z-index', null); o.dim.style.opacity = '0'; }
      }
      sections.forEach((el, i) => el.classList.toggle('ss-off', !now.includes(i)));
      slides.forEach((o, i) => { if (o.layer) o.layer.classList.toggle('ss-off', !now.includes(i)); });
      shown = now;
    }
    current = si;
    if (!s || !s.el) return `s${si}`;
    let key = `s${si}`;
    let moving = false;
    let tr = null;
    if (prev && prev.el) {
      const q = clamp01((t - s.start) / s.transition.duration);
      tr = transitionStyles(s.transition.effect, q);
      const ps = slideState(prev, s.start - 1e-4);
      const pf = focusTransform(prev, ps.focus);
      place(prev, pf.css, tr.out, 1);
      key += `|P${ps.key}|${pf.key}|T${q.toFixed(4)}`;
      moving = true;
    }
    const cs = slideState(s, t);
    const cf = focusTransform(s, cs.focus);
    place(s, cf.css, tr ? tr.inc : {}, 3);
    veil.style.opacity = tr ? String(tr.veil) : '0';
    key += cs.key + '|' + cf.key;
    moving = moving || cs.moving;
    return moving ? `${key}|t${t.toFixed(4)}` : key;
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

  function layoutReport() {
    const out = [];
    for (const s of slides) {
      if (!s.el) continue;
      const sr = s.el.getBoundingClientRect();
      const reported = [];
      for (const el of s.el.querySelectorAll('[data-ss-el]')) {
        if (reported.some((r) => r.contains(el))) continue;
        const r = el.getBoundingClientRect();
        if (r.width < 1 || r.height < 1) continue;
        const x = r.left - sr.left, y = r.top - sr.top;
        if (x < -2 || y < -2 || x + r.width > W + 2 || y + r.height > H + 2) {
          out.push({ slide: s.index, key: Number(el.getAttribute('data-ss-el')), label: label(el), kind: 'outside' });
          reported.push(el);
          continue;
        }
        const cs = getComputedStyle(el);
        if ((cs.overflowY !== 'visible' && el.scrollHeight > el.clientHeight + 2) ||
            (cs.overflowX !== 'visible' && el.scrollWidth > el.clientWidth + 2)) {
          out.push({ slide: s.index, key: Number(el.getAttribute('data-ss-el')), label: label(el), kind: 'clipped' });
          reported.push(el);
        }
      }
    }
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
    const el = slides[current].el && slides[current].el.querySelector(`[data-ss-el="${key}"]`);
    if (!el) { outline.style.display = 'none'; return; }
    const r = el.getBoundingClientRect();
    Object.assign(outline.style, { display: 'block', left: `${r.left - 6}px`, top: `${r.top - 6}px`,
      width: `${r.width + 12}px`, height: `${r.height + 12}px` });
  }

  function rectOf(key) {
    if (key == null || current < 0) return null;
    const el = slides[current].el && slides[current].el.querySelector(`[data-ss-el="${key}"]`);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    if (r.width < 1 && r.height < 1) return null;
    return { x: r.left, y: r.top, w: r.width, h: r.height };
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

  window.slidesync = {
    ready, seek, duration: TL.duration, timeline: TL, slideAt, cssAnimations, layoutReport, elementAt, highlight, rectOf,
  };
})();
