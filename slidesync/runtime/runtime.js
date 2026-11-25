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
  const slides = TL.slides.map((s) => ({ ...s, el: null, items: [], focusItems: [], css: [] }));
  let dim = null;
  let outline = null;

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

  function setup() {
    sections = Array.from(document.querySelectorAll('[data-ss-slide]'));
    slides.forEach((s) => { s.el = document.querySelector(`[data-ss-slide="${s.index}"]`); });
    // The lesson's own CSS animations, before we add ours.
    const own = document.getAnimations().filter((a) => a.constructor && a.constructor.name === 'CSSAnimation');
    for (const s of slides) {
      if (!s.el) continue;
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
    dim = document.createElement('div');
    dim.className = 'ss-dim';
    document.body.appendChild(dim);
    outline = document.createElement('div');
    outline.className = 'ss-outline';
    document.body.appendChild(outline);
  }

  // --- seek ----------------------------------------------------------------------------------
  let current = -1;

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

  function applyFocus(s, fz) {
    if (!fz || fz.z <= 0) {
      s.el.style.removeProperty('transform');
      s.el.style.removeProperty('transform-origin');
      dim.style.opacity = '0';
      return '';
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
    s.el.style.setProperty('transform-origin', '0 0', 'important');
    s.el.style.setProperty('transform', `translate(${tx}px, ${ty}px) scale(${sc})`, 'important');
    const pad = 14;
    dim.style.left = `${tx + sc * r.x - pad}px`;
    dim.style.top = `${ty + sc * r.y - pad}px`;
    dim.style.width = `${sc * r.w + 2 * pad}px`;
    dim.style.height = `${sc * r.h + 2 * pad}px`;
    dim.style.opacity = String(z);
    return `f${f.key}:${z.toFixed(4)}`;
  }

  function seek(t) {
    t = Math.max(0, Math.min(t, TL.duration - 1e-4));
    const si = slideAt(t);
    if (si !== current) {
      sections.forEach((el, i) => el.classList.toggle('ss-off', i !== si));
      if (current >= 0 && slides[current] && slides[current].el) applyFocus(slides[current], null);
      current = si;
    }
    const s = slides[si];
    if (!s || !s.el) return `s${si}`;
    let key = `s${si}`;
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
    key += '|' + applyFocus(s, focusAt(s, t));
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
    ready, seek, duration: TL.duration, timeline: TL, slideAt, cssAnimations, layoutReport, elementAt, highlight,
  };
})();
