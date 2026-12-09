import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { Clock } from './clock';
import { useClock } from './clock';
import { clickOrderOk, cueAnchor, dropCue, fmtTime, niceStep, packLanes, round2, slideAt, stickyOffset } from './timelineMath';
import type { AnimElement, AnimEvent, CssAnimation, Cue, EditCommand, SlideTimeline, Timeline as TL } from './types';
import { EFFECTS, MARK_STYLES, TRANSITIONS } from './types';
import { useVoices } from './Settings';
import { urls } from './api';
import { Button, Icon, MenuItem, NumberField, Popover, Seg, useTheme } from './ui';

export type Selection =
  | { kind: 'slide'; slide: number }
  | { kind: 'element'; slide: number; key: number }
  | { kind: 'cue'; slide: number; cue: number }
  | { kind: 'pause'; slide: number; pause: number }
  | { kind: 'words'; slide: number; from: number; to: number }
  | null;

const LABEL_W = 112;
const H = { ruler: 26, slides: 40, voice: 46, words: 25, cues: 28, lane: 22, camera: 24, marks: 24 };
/** A label may run past its bar, but not into the next slide's lane: it is clipped at the slide's end (never below the bar). */
export const labelRoom = (toSlideEnd: number, bar: number) => Math.max(8, bar, Math.min(260, toSlideEnd));
/** Start time (s) of what is selected, or null. */
export function selectionStart(tl: TL, sel: Selection): number | null {
  if (!sel) return null;
  const s = tl.slides[sel.slide];
  if (!s) return null;
  if (sel.kind === 'cue') return s.cues[sel.cue]?.time ?? s.start;
  if (sel.kind === 'words') return s.words[sel.from]?.start ?? s.start;
  return s.start;
}
/** Room an animation label takes on the timeline (it is cut off with … beyond 260 px). */
const labelWidth = (label: string) => Math.min(260, label.length * 6 + 24);

type Drag =
  | { type: 'cue'; slide: number; cue: number; t: number; free: boolean }
  | { type: 'dur'; slide: number; key: number; ev: number; t: number }
  | { type: 'delay'; slide: number; key: number; ev: number; t: number; grab: number }
  | { type: 'pause'; slide: number; pause: number; t: number }
  | { type: 'lead'; slide: number; t: number; grab: number }
  | { type: 'tail'; slide: number; t: number; grab: number }
  | { type: 'trans'; slide: number; t: number }
  | { type: 'scrub' };

type Menu = { x: number; y: number; body: 'cue' | 'pause' | 'words' | 'element' | 'slide' | 'passage' | 'transition'; slide: number; index: number; ev?: number };

/** Short name of a Kokoro voice for the timeline: "am_michael" -> "Michael". */
const voiceName = (id: string) => (id.split('_')[1] ?? id).replace(/^./, (c) => c.toUpperCase());

export function Timeline({ tl, peaks, clock, selection, onSelect, onEdit, css, selectedKey, wordToSay, loop, setLoop, thumbs, lessonId, flags, onHelp }: {
  tl: TL;
  loop: [number, number] | null;
  setLoop: (r: [number, number] | null) => void;
  /** Version of the slide pictures, for the slide bars (null: none yet). */
  thumbs: number | null;
  lessonId: string;
  flags: Record<number, 'bad' | 'warn'>;
  peaks: { perSecond: number; peaks: number[] } | null;
  clock: Clock;
  selection: Selection;
  onSelect: (s: Selection) => void;
  onEdit: (cmd: EditCommand) => Promise<boolean>;
  css: CssAnimation[];
  selectedKey: number | null;
  wordToSay: (slide: number, word: number) => void;
  onHelp?: () => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [view, setView] = useState({ left: 0, width: 800 });
  const [pps, setPps] = useState(60); // pixels per second
  const [drag, setDrag] = useState<Drag | null>(null);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [free, setFree] = useState(false); // cues land between words instead of snapping to them
  const [hoverTime, setHoverTime] = useState<number | null>(null);
  const theme = useTheme();
  const fitted = useRef(false);
  const dragEnded = useRef(0); // a click right after a drag must not open a menu
  const justDragged = () => Date.now() - dragEnded.current < 300;
  const t = useClock(clock, (c) => c.t);
  const playing = useClock(clock, (c) => c.playing);
  const X = useCallback((sec: number) => sec * pps, [pps]);
  const width = tl.duration * pps + 200;

  // Animations share lanes when they don't overlap (labels included), so the track stays compact.
  const packed = useMemo(() => {
    const lane = new Map<string, number>();
    let most = 1;
    for (const s of tl.slides) {
      const items: [number, number][] = [];
      const keys: string[] = [];
      for (const el of s.elements) {
        el.events.forEach((ev, k) => {
          // The label continues past a short bar, so a lane must have room for it.
          items.push([ev.start, ev.start + Math.max(ev.span ?? ev.duration, labelWidth(el.label) / pps)]);
          keys.push(`${el.key}-${k}`);
        });
      }
      const r = packLanes(items, 4 / pps);
      keys.forEach((k, i) => lane.set(k, r.lane[i]));
      most = Math.max(most, r.lanes);
    }
    return { lane, lanes: most };
  }, [tl, pps]);
  // The lesson's own CSS animations get their own lanes below, packed the same way (several per slide).
  const cssPacked = useMemo(() => packLanes(css.map((c) => {
    const s = tl.slides[c.slide];
    const end = !s ? c.start : c.duration === null ? s.start + s.duration : Math.min(c.start + c.duration, s.start + s.duration);
    return [c.start, Math.max(end, c.start + labelWidth(`CSS ${c.name}: ${c.label}`) / pps)] as [number, number];
  }), 4 / pps), [css, tl, pps]);
  const lanes = packed.lanes + (css.length ? cssPacked.lanes : 0);
  const hasCamera = tl.slides.some((s) => s.focus.length);
  const hasMarks = tl.slides.some((s) => (s.marks ?? []).length);
  const heights = {
    ruler: H.ruler, slides: H.slides, voice: H.voice, words: H.words, cues: H.cues,
    anims: lanes * H.lane + 6, camera: hasCamera ? H.camera : 0, marks: hasMarks ? H.marks : 0,
  };
  const top = {
    ruler: 0, slides: heights.ruler, voice: heights.ruler + heights.slides,
    words: heights.ruler + heights.slides + heights.voice,
    cues: heights.ruler + heights.slides + heights.voice + heights.words,
    anims: heights.ruler + heights.slides + heights.voice + heights.words + heights.cues,
  };
  const cameraTop = top.anims + heights.anims;
  const marksTop = cameraTop + heights.camera;
  const total = marksTop + heights.marks + 6;

  // --- view tracking, fitting, zoom ------------------------------------------------------------
  const onScroll = () => {
    const el = scroller.current;
    if (!el) return;
    const left = el.scrollLeft;
    const w = el.clientWidth - LABEL_W;
    setView((prev) => (prev.left === left && prev.width === w ? prev : { left, width: w }));
  };
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const ro = new ResizeObserver(onScroll);
    ro.observe(el);
    onScroll();
    return () => ro.disconnect();
  }, []);
  const fit = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    setPps(Math.max(4, (el.clientWidth - LABEL_W - 40) / Math.max(tl.duration, 1)));
    el.scrollLeft = 0;
  }, [tl.duration]);
  const fitSlide = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    const idx = selection && 'slide' in selection ? selection.slide : slideAt(tl, clock.t);
    const s = tl.slides[idx] ?? tl.slides[0];
    if (!s) return;
    const next = Math.max(12, Math.min(320, (el.clientWidth - LABEL_W - 48) / Math.max(s.duration, 0.5)));
    setPps(next);
    requestAnimationFrame(() => { el.scrollLeft = Math.max(0, s.start * next - 16); });
  }, [tl, selection, clock]);
  useEffect(() => {
    if (!fitted.current && view.width > 100) {
      fitted.current = true;
      const el = scroller.current!;
      // Close enough to read words and labels; the minimap shows the rest. Start at the playhead.
      const next = Math.min(110, Math.max(88, (el.clientWidth - LABEL_W - 40) / Math.max(tl.duration, 1)));
      setPps(next);
      requestAnimationFrame(() => { el.scrollLeft = Math.max(0, clock.t * next - (el.clientWidth - LABEL_W) * 0.4); });
    }
  }, [view.width, tl.duration]);
  /** Where the zoom buttons zoom around: the playhead if visible, else the selection start, else the view centre (x in the scroller). */
  const focusX = (): number | undefined => {
    const el = scroller.current;
    if (!el) return undefined;
    const inView = (sec: number) => X(sec) >= el.scrollLeft && X(sec) <= el.scrollLeft + el.clientWidth - LABEL_W;
    const screen = (sec: number) => X(sec) - el.scrollLeft + LABEL_W;
    if (inView(t)) return screen(t);
    const sec = selectionStart(tl, selection);
    if (sec !== null && inView(sec)) return screen(sec);
    return undefined;
  };
  const zoom = useCallback((factor: number, anchorX?: number) => {
    const el = scroller.current;
    if (!el) return;
    const ax = anchorX ?? el.clientWidth / 2;
    const tAt = (el.scrollLeft + ax - LABEL_W) / pps;
    const next = Math.max(4, Math.min(600, pps * factor));
    setPps(next);
    requestAnimationFrame(() => { el.scrollLeft = Math.max(0, tAt * next - ax + LABEL_W); });
  }, [pps]);
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault();
        zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - el.getBoundingClientRect().left);
      } else if (e.shiftKey && e.deltaY !== 0) {
        e.preventDefault();
        el.scrollLeft += e.deltaY;
      } else if (e.deltaY !== 0 && e.deltaX === 0 && el.scrollHeight <= el.clientHeight + 2) {
        e.preventDefault();
        el.scrollLeft += e.deltaY;
      }
    };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }, [zoom]);
  // Keep the playhead in view: while playing it pages along; a jump (slide strip, keys) centres it.
  useEffect(() => {
    const el = scroller.current;
    if (!el || drag) return;
    const x = X(t);
    const w = el.clientWidth - LABEL_W;
    if (x >= el.scrollLeft && x <= el.scrollLeft + w - 40) return;
    el.scrollLeft = Math.max(0, playing ? x - 80 : x - w * 0.4);
  }, [t, playing, X]); // eslint-disable-line react-hooks/exhaustive-deps

  // --- waveform ----------------------------------------------------------------------------------
  // Precompute normalized bar peaks per visible pixel only when peaks, scroll viewport or zoom changes.
  const waveBars = useMemo(() => {
    const w = Math.max(0, Math.ceil(view.width));
    if (!peaks || w === 0) return null;
    const bars = new Float32Array(w);
    const data = peaks.peaks;
    const len = data.length;
    const rate = peaks.perSecond;
    const invPps = 1 / pps;
    for (let px = 0; px < w; px++) {
      const i0 = Math.floor((view.left + px) * invPps * rate);
      const i1 = Math.max(i0 + 1, Math.floor((view.left + px + 1) * invPps * rate));
      let m = 0;
      const hi = i1 < len ? i1 : len;
      for (let i = i0; i < hi; i++) if (data[i] > m) m = data[i];
      bars[px] = m;
    }
    return bars;
  }, [peaks, view.left, view.width, pps]);

  const waveColors = useRef<{ theme: string; played: string; rest: string }>({ theme: '', played: '#6b8afd', rest: '#6b8afd' });

  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    const cw = Math.max(1, Math.round(view.width * dpr));
    const ch = Math.round((H.voice - 8) * dpr);
    if (c.width !== cw) c.width = cw;
    if (c.height !== ch) c.height = ch;
    const g = c.getContext('2d')!;
    g.clearRect(0, 0, cw, ch);
    if (!waveBars) return;
    if (waveColors.current.theme !== theme) {
      const cs = getComputedStyle(c);
      const played = cs.getPropertyValue('--wave').trim() || '#6b8afd';
      const rest = cs.getPropertyValue('--wave-rest').trim() || played;
      waveColors.current = { theme, played, rest };
    }
    const { played, rest } = waveColors.current;
    const mid = ch / 2;
    const scale = mid * 0.0095;
    const barW = Math.max(1, dpr);
    const split = Math.max(0, Math.min(waveBars.length, Math.ceil(t * pps - view.left)));

    if (split > 0) {
      g.fillStyle = played;
      g.beginPath();
      for (let px = 0; px < split; px++) {
        const m = waveBars[px];
        if (m <= 0) continue;
        const h = Math.max(1, m * scale);
        g.rect(px * dpr, mid - h, barW, h * 2);
      }
      g.fill();
    }
    if (split < waveBars.length) {
      g.fillStyle = rest;
      g.beginPath();
      for (let px = split; px < waveBars.length; px++) {
        const m = waveBars[px];
        if (m <= 0) continue;
        const h = Math.max(1, m * scale);
        g.rect(px * dpr, mid - h, barW, h * 2);
      }
      g.fill();
    }
  }, [waveBars, view.left, view.width, pps, t, theme]);

  // --- dragging ----------------------------------------------------------------------------------
  const timeFromEvent = (e: { clientX: number }) => {
    const el = scroller.current!;
    return (e.clientX - el.getBoundingClientRect().left + el.scrollLeft - LABEL_W) / pps;
  };

  const startDrag = (e: React.PointerEvent, d: Drag) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    e.preventDefault();
    (e.currentTarget as Element).setPointerCapture(e.pointerId);
    setMenu(null);
    setDrag(d);
  };

  const onPointerMove = (e: React.PointerEvent) => {
    if (!drag) return;
    const tt = timeFromEvent(e);
    if (drag.type === 'scrub') { clock.seek(tt); return; }
    setDrag({ ...drag, t: tt, ...(drag.type === 'cue' ? { free: free !== e.altKey } : {}) } as Drag);
  };

  const preview = useMemo(() => dragPreview(tl, drag), [tl, drag]);

  const onPointerUp = async () => {
    const d = drag;
    setDrag(null);
    if (!d || d.type === 'scrub') return;
    dragEnded.current = Date.now();
    const p = dragPreview(tl, d);
    if (!p || !p.cmd) return;
    await onEdit(p.cmd);
  };

  // --- menus -------------------------------------------------------------------------------------
  const openMenu = (e: React.MouseEvent, m: Omit<Menu, 'x' | 'y'>) => {
    e.preventDefault();
    e.stopPropagation();
    setMenu({ x: e.clientX, y: e.clientY, ...m });
  };

  const visible = (a: number, b: number) => X(b) >= view.left - 50 && X(a) <= view.left + view.width + 50;
  const t0 = view.left / pps;
  const t1 = (view.left + view.width) / pps;
  const step = niceStep(pps);
  const ticks: number[] = [];
  for (let s = Math.floor(t0 / step) * step; s <= t1 + step; s += step) if (s >= 0 && s <= tl.duration + step) ticks.push(s);

  const selWords = selection?.kind === 'words' ? selection : null;

  return (
    <div className="timeline">
      <div className="timeline-tools">
        <h3>Timeline</h3>
        <Minimap tl={tl} t={t} view={view} pps={pps} flags={flags} onJump={(sec) => {
          const el = scroller.current;
          if (el) el.scrollLeft = Math.max(0, sec * pps - (el.clientWidth - LABEL_W) / 2);
        }} />
        {loop && (
          <span className="loop-pill"><Icon name="repeat" size={13} /> Looping {fmtTime(loop[0], true)}–{fmtTime(loop[1], true)}
            <Button icon="close" small variant="ghost" tip="Stop looping" onClick={() => setLoop(null)} /></span>
        )}
        <div className="grow" />
        <Seg value={free ? 'free' : 'snap'} onChange={(v) => setFree(v === 'free')} label="Cue dragging" options={[
          { value: 'snap', label: 'Snap', title: 'Dragged cues land on the nearest word (hold Alt for free)' },
          { value: 'free', label: 'Free', title: 'Dragged cues land exactly where you drop them (hold Alt to snap)' },
        ]} />
        <Button icon="minus" small variant="ghost" tip="Zoom out" onClick={() => zoom(1 / 1.5, focusX())} />
        <Button icon="plus" small variant="ghost" tip="Zoom in" onClick={() => zoom(1.5, focusX())} />
        <Button icon="zoomSlide" small variant="ghost" tip="Zoom to current slide" onClick={fitSlide}>Slide</Button>
        <Button icon="fit" small variant="ghost" tip="Fit entire lesson" onClick={fit}>Fit</Button>
        <Button icon="help" small variant="ghost" tip="Shortcuts & tips · ?" className="tip-left" onClick={onHelp} />
      </div>
      <div className="timeline-scroll" ref={scroller} onScroll={onScroll}
        onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={() => setDrag(null)}>
        <div className="timeline-inner" style={{ width: width + LABEL_W, height: total }}>
          <div className="tl-labels" style={{ height: total }}>
            <div style={{ top: top.slides, height: heights.slides }}><Icon name="layers" size={14} />Slides</div>
            <div style={{ top: top.voice, height: heights.voice }}><Icon name="mic" size={14} />Voice</div>
            <div style={{ top: top.words, height: heights.words }}><Icon name="text" size={14} />Words</div>
            <div style={{ top: top.cues, height: heights.cues }}><Icon name="cue" size={14} />Cues</div>
            <div style={{ top: top.anims, height: H.lane + 6 }}><Icon name="sparkle" size={14} />Animations</div>
            {hasCamera && <div style={{ top: cameraTop, height: heights.camera }}><Icon name="camera" size={14} />Camera</div>}
            {hasMarks && <div style={{ top: marksTop, height: heights.marks }}><Icon name="marker" size={14} />Marks</div>}
          </div>
          <div className="tl-content" style={{ left: LABEL_W, width, height: total }}
            onPointerDown={(e) => {
              if (e.button !== 0) return;
              (e.currentTarget as Element).setPointerCapture(e.pointerId);
              clock.seek(timeFromEvent(e));
              setDrag({ type: 'scrub' });
              onSelect(null);
              setMenu(null);
            }}>
            {/* ruler */}
            <div className="tl-ruler" style={{ height: H.ruler }}
              onPointerMove={(e) => setHoverTime(Math.max(0, Math.min(tl.duration, timeFromEvent(e))))}
              onPointerLeave={() => setHoverTime(null)}
              onPointerDown={(e) => {
                if (e.button !== 0) return;
                e.stopPropagation();
                (e.currentTarget as Element).setPointerCapture(e.pointerId);
                clock.seek(timeFromEvent(e));
                setDrag({ type: 'scrub' });
                setMenu(null);
              }}>
              {ticks.map((s) => (
                <div key={s} className="tl-tick" style={{ left: X(s) }}><span>{fmtTime(s, step < 1)}</span></div>
              ))}
              {hoverTime !== null && !drag && (
                <div className="tl-hover-pill" style={{ left: X(hoverTime) }}>{fmtTime(hoverTime, true)}</div>
              )}
            </div>

            {/* slides with lead-in / tail */}
            {tl.slides.map((s, i) => {
              if (!visible(s.start, s.start + s.duration)) return null;
              const end = s.start + s.duration;
              const p = preview?.slide === i ? preview : null;
              const lead = p?.lead ?? s.leadIn;
              const tail = p?.tail ?? s.tail;
              const sel = selection?.kind === 'slide' && selection.slide === i;
              const now = t >= s.start && t < end;
              const w = Math.max(2, X(s.duration) - 3);
              const labelW = Math.min(w - 6, (thumbs ? 58 : 6) + 26 + s.title.length * 6.4);
              return (
                <div key={i} className={`tl-slide${sel ? ' selected' : now ? ' current' : ''}${s.error || flags[s.number] === 'bad' ? ' has-error' : ''}`}
                  style={{ top: top.slides + 4, left: X(s.start), width: w, height: H.slides - 8 }}
                  onPointerDown={(e) => { e.stopPropagation(); onSelect({ kind: 'slide', slide: i }); }}
                  onDoubleClick={() => clock.seek(s.start)}
                  onContextMenu={(e) => openMenu(e, { body: 'slide', slide: i, index: i })}>
                  <div className="tl-lead" style={{ width: X(lead) }} title={`Lead-in ${lead.toFixed(2)} s`} />
                  {i > 0 && (() => {
                    const tr = s.transition;
                    const dur = p?.trans ?? tr?.duration ?? 0;
                    return (
                      <div className={`tl-trans${tr ? '' : ' none'}`} style={{ width: tr ? Math.max(10, X(dur)) : 12 }}
                        title={tr ? `${TRANSITIONS.find((x) => x.id === tr.effect)?.label ?? tr.effect} transition, ${dur.toFixed(2)} s. Click to change.` : 'Cut. Click to add a transition.'}
                        onPointerDown={(e) => e.stopPropagation()}
                        onClick={(e) => { if (!justDragged()) { onSelect({ kind: 'slide', slide: i }); openMenu(e, { body: 'transition', slide: i, index: i }); } }}>
                        {tr && <div className="tl-handle tl-handle-end" title="Drag: length of the transition"
                          onPointerDown={(e) => startDrag(e, { type: 'trans', slide: i, t: s.start + tr.duration })} />}
                      </div>
                    );
                  })()}
                  <div className="tl-tail" style={{ width: X(tail) }} title={`Tail ${tail.toFixed(2)} s`} />
                  <span className="tl-slide-label" style={{ transform: `translateX(${stickyOffset(X(s.start), w, view.left, labelW)}px)` }}>
                    {thumbs && w > 90 && <span className="tl-slide-thumb"><img src={urls.slideThumb(lessonId, s.number, thumbs)} alt="" loading="lazy" draggable={false} /></span>}
                    <span className="tl-slide-num">{s.number}</span>
                    <span className="tl-slide-title">{s.title}</span>
                  </span>
                  <div className="tl-handle tl-handle-lead" style={{ left: X(lead) - 4 }} title="Drag: silence before the narration"
                    onPointerDown={(e) => startDrag(e, { type: 'lead', slide: i, t: s.start + s.leadIn, grab: s.start + s.leadIn })} />
                  <div className="tl-handle tl-handle-tail" style={{ right: -4 }} title="Drag: silence after the narration"
                    onPointerDown={(e) => startDrag(e, { type: 'tail', slide: i, t: end, grab: end })} />
                  {p && (p.lead !== undefined || p.tail !== undefined || p.trans !== undefined) && <div className="tl-drag-label">{p.label}</div>}
                </div>
              );
            })}

            {/* voice */}
            <canvas ref={canvas} className="tl-wave" style={{ top: top.voice + 4, left: view.left, width: view.width, height: H.voice - 8 }} />
            {tl.slides.map((s, i) => s.pauses.map((p, k) => {
              if (!visible(p.start, p.end)) return null;
              const pv = preview?.type === 'pause' && preview.slide === i && preview.index === k ? preview : null;
              const secs = pv?.seconds ?? p.seconds;
              const sel = selection?.kind === 'pause' && selection.slide === i && selection.pause === k;
              return (
                <div key={`p${i}-${k}`} className={`tl-pause${sel ? ' selected' : ''}`}
                  style={{ top: top.voice + 4, left: X(p.start), width: Math.max(4, X(secs)), height: H.voice - 8 }}
                  title={`Pause ${secs.toFixed(2)} s`}
                  onPointerDown={(e) => { e.stopPropagation(); onSelect({ kind: 'pause', slide: i, pause: k }); }}
                  onContextMenu={(e) => openMenu(e, { body: 'pause', slide: i, index: k })}
                  onClick={(e) => { if (!justDragged()) openMenu(e, { body: 'pause', slide: i, index: k }); }}>
                  <span>{secs.toFixed(1)}s</span>
                  <div className="tl-handle tl-handle-end" onPointerDown={(e) => startDrag(e, { type: 'pause', slide: i, pause: k, t: p.end })} />
                </div>
              );
            }))}

            {tl.slides.map((s, i) => (s.passages ?? []).map((p, k) => {
              if (!visible(p.start, p.end)) return null;
              return (
                <div key={`v${i}-${k}`} className="tl-passage" style={{ top: top.voice + 2, left: X(p.start), width: Math.max(6, X(p.end - p.start)) }}
                  title={`Spoken by ${p.voice}. Click to change.`}
                  onPointerDown={(e) => e.stopPropagation()}
                  onClick={(e) => openMenu(e, { body: 'passage', slide: i, index: k })}>
                  <span>{voiceName(p.voice)}</span>
                </div>
              );
            }))}

            {/* words */}
            {tl.slides.map((s, i) => s.words.map((w, k) => {
              if (w.p || !visible(w.start, w.end)) return null;
              const inSel = selWords && selWords.slide === i && k >= selWords.from && k <= selWords.to;
              const playingWord = t >= w.start && t < w.end;
              const past = !playingWord && w.end <= t && t < s.start + s.duration;
              const target = preview?.type === 'cue' && preview.slide === i && preview.word === k;
              return (
                <div key={`w${i}-${k}`} className={`tl-word${X(w.end - w.start) < 9 ? ' tiny' : ''}${inSel ? ' selected' : ''}${playingWord ? ' playing' : past ? ' past' : ''}${target ? ' target' : ''}`}
                  style={{ top: top.words + 4, left: X(w.start), width: Math.max(2, X(w.end - w.start) - 1), height: H.words - 8 }}
                  title={w.text}
                  onPointerDown={(e) => e.stopPropagation()}
                  onClick={(e) => {
                    if (justDragged()) return;
                    const sel: Selection = e.shiftKey && selWords && selWords.slide === i
                      ? { kind: 'words', slide: i, from: Math.min(selWords.from, k), to: Math.max(selWords.to, k) }
                      : { kind: 'words', slide: i, from: k, to: k };
                    onSelect(sel);
                    clock.seek(w.start);
                    openMenu(e, { body: 'words', slide: i, index: k });
                  }}
                  onContextMenu={(e) => { onSelect({ kind: 'words', slide: i, from: k, to: k }); openMenu(e, { body: 'words', slide: i, index: k }); }}>
                  {X(w.end - w.start) >= w.text.length * 5.6 + 7 ? w.text : ''}
                </div>
              );
            }))}

            {/* cues */}
            {tl.slides.map((s, i) => s.cues.map((c, k) => {
              const pv = preview?.type === 'cue' && preview.slide === i && preview.index === k ? preview : null;
              const time = pv ? pv.time! : c.time;
              if (!visible(time - 1, time + 1)) return null;
              const sel = selection?.kind === 'cue' && selection.slide === i && selection.cue === k;
              const label = cueLabel(s, c, k);
              const next = s.cues.reduce((m, x) => (x.time > c.time + 1e-6 && x.time < m ? x.time : m), s.start + s.duration + 1);
              const tight = X(next - time) < label.length * 6.2 + 26;
              return (
                <div key={`c${i}-${k}`}>
                  {pv && <div className={`tl-guide${pv.ok ? '' : ' bad'}`} style={{ left: X(time), top: top.words, height: total - top.words }} />}
                  <div className={`tl-cue kind-${c.kind}${sel ? ' selected' : ''}${pv && !pv.ok ? ' bad' : ''}${tight && !pv ? ' tight' : ''}`}
                    style={{ top: top.cues + 4, left: X(time) - 9 }}
                    title={cueTitle(s, c)}
                    onPointerDown={(e) => { onSelect({ kind: 'cue', slide: i, cue: k }); startDrag(e, { type: 'cue', slide: i, cue: k, t: c.time, free: e.altKey }); }}
                    onContextMenu={(e) => openMenu(e, { body: 'cue', slide: i, index: k })}
                    onDoubleClick={(e) => openMenu(e, { body: 'cue', slide: i, index: k })}>
                    <span className="dot" />
                    <span className="tl-cue-label">{label}</span>
                  </div>
                  {pv && <div className="tl-drag-label" style={{ left: X(time) + 12, top: top.cues - 20 }}>{pv.label}</div>}
                </div>
              );
            }))}

            {/* animations */}
            {tl.slides.map((s, i) => s.elements.map((el) => el.events.map((ev, k) => {
              const lane = packed.lane.get(`${el.key}-${k}`) ?? 0;
              const pv = preview && (preview.type === 'dur' || preview.type === 'delay') && preview.key === el.key && preview.ev === k ? preview : null;
              const start = pv?.start ?? ev.start;
              const extra = (ev.span ?? ev.duration) - ev.duration; // data-stagger: the later children
              const dur = (pv?.duration ?? ev.duration) + extra;
              if (!visible(start, start + dur + 0.5)) return null;
              const sel = selectedKey === el.key;
              return (
                <div key={`a${el.key}-${k}`} className={`tl-anim type-${ev.type}${sel ? ' selected' : ''}`}
                  style={{ top: top.anims + 3 + lane * H.lane, left: X(start), width: Math.max(8, X(dur)), height: H.lane - 3 }}
                  title={`${el.label}: ${ev.type === 'enter' ? 'enters' : 'leaves'} with ${ev.effect}, ${extra > 0 ? `${(dur - extra).toFixed(2)} s each, ${dur.toFixed(2)} s for the group` : `${dur.toFixed(2)} s`}${ev.delay ? `, ${ev.delay.toFixed(2)} s after its cue` : ''}`}
                  onPointerDown={(e) => {
                    onSelect({ kind: 'element', slide: i, key: el.key });
                    if (ev.type === 'enter' && ev.cue !== null) startDrag(e, { type: 'delay', slide: i, key: el.key, ev: k, t: timeFromEvent(e), grab: timeFromEvent(e) });
                    else e.stopPropagation();
                  }}
                  onContextMenu={(e) => { onSelect({ kind: 'element', slide: i, key: el.key }); openMenu(e, { body: 'element', slide: i, index: el.key, ev: k }); }}>
                  <span className="tl-anim-label" style={{ '--bar': `${Math.max(8, X(dur))}px`, maxWidth: labelRoom(X(s.start + s.duration - start), X(dur)) } as React.CSSProperties}>{ev.type === 'exit' ? '↗ ' : ''}{el.label}</span>
                  <div className="tl-handle tl-handle-end" onPointerDown={(e) => { onSelect({ kind: 'element', slide: i, key: el.key }); startDrag(e, { type: 'dur', slide: i, key: el.key, ev: k, t: ev.start + ev.duration + extra }); }} />
                  {pv && <div className="tl-drag-label">{pv.label}</div>}
                </div>
              );
            })))}
            {css.map((c, k) => {
              const s = tl.slides[c.slide];
              if (!s) return null;
              const end = c.duration === null ? s.start + s.duration : Math.min(c.start + c.duration, s.start + s.duration);
              if (!visible(c.start, end)) return null;
              return (
                <div key={`css${k}`} className="tl-anim type-css" title={`Own CSS animation "${c.name}" on ${c.label}${c.duration === null ? ' (repeats)' : ''}`}
                  style={{ top: top.anims + 3 + (packed.lanes + cssPacked.lane[k]) * H.lane, left: X(c.start), width: Math.max(8, X(end - c.start)), height: H.lane - 3 }}
                  onPointerDown={(e) => e.stopPropagation()}>
                  <span className="tl-anim-label" style={{ '--bar': `${Math.max(8, X(end - c.start))}px`, maxWidth: labelRoom(X(s.start + s.duration - c.start), X(end - c.start)) } as React.CSSProperties}>CSS {c.name}: {c.label}</span>
                </div>
              );
            })}

            {/* camera */}
            {hasCamera && tl.slides.map((s, i) => s.focus.map((f, k) => {
              const end = f.out ? f.end + f.outDuration : f.end;
              if (!visible(f.start, end)) return null;
              return (
                <div key={`f${i}-${k}`} className="tl-focus" style={{ top: cameraTop + 3, left: X(f.start), width: Math.max(8, X(end - f.start)), height: H.camera - 6 }}
                  title={`${!f.dim ? 'Pan to' : 'Focus on'} #${f.target}`} onPointerDown={(e) => { e.stopPropagation(); onSelect({ kind: 'cue', slide: i, cue: f.cue }); }}>
                  <span>{!f.dim ? 'pan' : 'focus'} #{f.target}</span>
                </div>
              );
            }))}

            {/* marks */}
            {hasMarks && tl.slides.map((s, i) => (s.marks ?? []).map((m, k) => {
              const end = m.out ? m.end + m.outDuration : m.end;
              if (!visible(m.start, end)) return null;
              return (
                <div key={`m${i}-${k}`} className={`tl-mark${selectedKey === m.key ? ' selected' : ''}`}
                  style={{ top: marksTop + 3, left: X(m.start), width: Math.max(8, X(end - m.start)), height: H.marks - 6 }}
                  title={`${m.style} on #${m.target}`} onPointerDown={(e) => { e.stopPropagation(); onSelect({ kind: 'cue', slide: i, cue: m.cue }); }}
                  onContextMenu={(e) => { onSelect({ kind: 'element', slide: i, key: m.key }); openMenu(e, { body: 'cue', slide: i, index: m.cue }); }}>
                  <span>{m.style} #{m.target}</span>
                </div>
              );
            }))}

            {/* slide boundaries, hover guide and playhead */}
            {tl.slides.map((s, i) => i > 0 && visible(s.start, s.start) ? <div key={`b${i}`} className="tl-boundary" style={{ left: X(s.start), top: H.ruler, height: total - H.ruler }} /> : null)}
            {hoverTime !== null && !drag && <div className="tl-hover-line" style={{ left: X(hoverTime), top: H.ruler, height: total - H.ruler }} />}
            <div className="tl-playhead" style={{ left: X(t), height: total }}><span /></div>
          </div>
        </div>
      </div>

      {menu && (
        <Popover x={menu.x} y={menu.y} onClose={() => setMenu(null)} className="tl-menu">
          <TimelineMenu menu={menu} tl={tl} selection={selection} selectedKey={selectedKey}
            close={() => setMenu(null)} onEdit={onEdit} wordToSay={wordToSay} setLoop={setLoop} />
        </Popover>
      )}
    </div>
  );
}

// --- overview of the whole lesson, with the visible part and the playhead --------------------------
function Minimap({ tl, t, view, pps, flags, onJump }: {
  tl: TL; t: number; view: { left: number; width: number }; pps: number; flags: Record<number, 'bad' | 'warn'>; onJump: (sec: number) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const D = Math.max(tl.duration, 0.01);
  const total = D * pps;
  const jump = (e: React.PointerEvent) => {
    const r = box.current!.getBoundingClientRect();
    onJump(((e.clientX - r.left) / r.width) * D);
  };
  const pct = (sec: number) => `${(sec / D) * 100}%`;
  return (
    <div className="minimap" ref={box} title="The whole lesson. Click or drag to scroll the timeline."
      onPointerDown={(e) => { (e.currentTarget as Element).setPointerCapture(e.pointerId); jump(e); }}
      onPointerMove={(e) => { if (e.buttons & 1) jump(e); }}>
      {tl.slides.map((s, i) => (
        <span key={i} className={`mm-s${t >= s.start && t < s.start + s.duration ? ' current' : ''}${flags[s.number] === 'bad' ? ' bad' : ''}`}
          style={{ left: `calc(${pct(s.start)} + 1px)`, width: `calc(${pct(s.duration)} - 2px)` }} />
      ))}
      {total > view.width + 1 && <span className="mm-view" style={{ left: `${(view.left / total) * 100}%`, width: `${Math.min(1, view.width / total) * 100}%` }} />}
      <span className="mm-head" style={{ left: pct(Math.min(t, D)) }} />
    </div>
  );
}

// --- live drag result ---------------------------------------------------------------------------
type Preview = {
  type: Drag['type']; slide: number; index?: number; key?: number; ev?: number; label: string; cmd: EditCommand | null;
  time?: number; word?: number | null; ok?: boolean; start?: number; duration?: number; seconds?: number; lead?: number; tail?: number;
  trans?: number;
};

function dragPreview(tl: TL, d: Drag | null): Preview | null {
  if (!d || d.type === 'scrub') return null;
  const s = tl.slides[d.slide];
  if (!s) return null;
  const clamp = (x: number) => Math.max(s.start, Math.min(s.start + s.duration, x));
  if (d.type === 'cue') {
    const cue = s.cues[d.cue];
    const drop = dropCue(s, clamp(d.t), tl.clickLead, d.free);
    if (!drop) return null;
    const ok = cue.kind !== 'click' || clickOrderOk(s, d.cue, drop.time);
    const same = drop.word === cue.word && Math.abs(drop.offset - cue.offset) < 0.005;
    const word = drop.word !== null ? s.words[drop.word].text : 'end';
    return {
      type: 'cue', slide: d.slide, index: d.cue, time: drop.time, word: drop.word, ok,
      label: `before “${word}”${drop.offset ? ` ${drop.offset > 0 ? '+' : ''}${drop.offset.toFixed(2)} s` : ''}`,
      cmd: ok && !same ? { op: 'moveCue', slide: d.slide, cue: d.cue, word: drop.word, offset: drop.offset } : null,
    };
  }
  if (d.type === 'dur' || d.type === 'delay') {
    const el = s.elements.find((e) => e.key === d.key);
    const ev = el?.events[d.ev];
    if (!el || !ev) return null;
    if (d.type === 'dur') {
      const extra = (ev.span ?? ev.duration) - ev.duration; // the handle sits at the end of a staggered group
      const duration = Math.max(0, Math.round((d.t - ev.start - extra) * 20) / 20);
      return { type: 'dur', slide: d.slide, key: d.key, ev: d.ev, start: ev.start, duration, label: `${duration.toFixed(2)} s`,
        cmd: Math.abs(duration - ev.duration) >= 0.01 ? { op: 'setElementAttr', key: d.key, name: 'duration', value: duration } : null };
    }
    const cueTime = ev.start - ev.delay;
    const delay = Math.max(0, Math.round((ev.start + (d.t - d.grab) - cueTime) * 20) / 20);
    return { type: 'delay', slide: d.slide, key: d.key, ev: d.ev, start: cueTime + delay, duration: ev.duration,
      label: `+${delay.toFixed(2)} s after cue`,
      cmd: Math.abs(delay - ev.delay) >= 0.01 ? { op: 'setElementAttr', key: d.key, name: 'delay', value: delay || null } : null };
  }
  if (d.type === 'pause') {
    const p = s.pauses[d.pause];
    const seconds = Math.max(0.05, Math.round((d.t - p.start) * 20) / 20);
    return { type: 'pause', slide: d.slide, index: d.pause, seconds, label: `${seconds.toFixed(2)} s`,
      cmd: Math.abs(seconds - p.seconds) >= 0.01 ? { op: 'setPause', slide: d.slide, pause: d.pause, seconds } : null };
  }
  if (d.type === 'trans') {
    const tr = s.transition;
    if (!tr) return null;
    const dur = Math.max(0.1, Math.min(3, Math.round((d.t - s.start) * 20) / 20));
    return { type: 'trans', slide: d.slide, trans: dur, label: `transition ${dur.toFixed(2)} s`,
      cmd: Math.abs(dur - tr.duration) >= 0.01 ? { op: 'setSlideAttr', slide: d.slide, name: 'transition-duration', value: dur } : null };
  }
  if (d.type === 'lead') {
    const lead = Math.max(0, Math.min(30, round2(Math.round((s.leadIn + d.t - d.grab) * 20) / 20)));
    return { type: 'lead', slide: d.slide, lead, label: `lead-in ${lead.toFixed(2)} s`,
      cmd: Math.abs(lead - s.leadIn) >= 0.01 ? { op: 'setSlideAttr', slide: d.slide, name: 'lead-in', value: lead } : null };
  }
  const tail = Math.max(0, Math.min(30, round2(Math.round((s.tail + d.t - d.grab) * 20) / 20)));
  return { type: 'tail', slide: d.slide, tail, label: `tail ${tail.toFixed(2)} s`,
    cmd: Math.abs(tail - s.tail) >= 0.01 ? { op: 'setSlideAttr', slide: d.slide, name: 'tail', value: tail } : null };
}

function cueLabel(s: SlideTimeline, c: Cue, k: number): string {
  if (c.kind === 'click') return String(s.cues.slice(0, k + 1).filter((x) => x.kind === 'click').length);
  if (c.kind === 'unfocus') return 'unfocus';
  if (c.kind === 'unmark') return c.target ? `unmark ${c.target}` : 'unmark';
  if (c.to) return `${c.kind} ${c.target} → ${c.to}`;
  const o = c.opts ?? {};
  if (c.kind === 'move' && o.dx !== undefined) return `move ${c.target} ${o.dx},${o.dy}`;
  if (c.kind === 'turn' || c.kind === 'scale') return `${c.kind} ${c.target} ${o.angle ?? `×${o.factor}`}`;
  return `${c.kind} ${c.target}`;
}

function cueTitle(s: SlideTimeline, c: Cue): string {
  const w = c.word !== null ? `before “${s.words[c.word].text}”` : 'at the end of the narration';
  return `[${c.kind}${c.target ? ' ' + c.target : ''}${c.to ? ` ${c.kind === 'travel' ? 'along' : 'to'} ${c.to}` : ''}] ${w}${c.offset ? `, shifted ${c.offset.toFixed(2)} s` : ''}. Drag to move.`;
}

// --- context menus ------------------------------------------------------------------------------
function TimelineMenu({ menu, tl, selection, selectedKey, close, onEdit, wordToSay, setLoop }: {
  menu: Menu; tl: TL; selection: Selection; selectedKey: number | null; close: () => void;
  onEdit: (cmd: EditCommand) => Promise<boolean>; wordToSay: (slide: number, word: number) => void;
  setLoop: (r: [number, number] | null) => void;
}) {
  const s = tl.slides[menu.slide];
  const voices = useVoices();
  const run = async (cmd: EditCommand) => { close(); await onEdit(cmd); };
  if (menu.body === 'transition') {
    const tr = s.transition;
    return (
      <div className="menu">
        <div className="menu-title">Into slide {s.number}</div>
        <div className="menu-chips">
          {TRANSITIONS.map((x) => (
            <button key={x.id} type="button" className={`chip${(tr?.effect ?? 'none') === x.id ? ' active' : ''}`}
              onClick={() => run({ op: 'setSlideAttr', slide: menu.slide, name: 'transition', value: x.id })}>{x.label}</button>
          ))}
        </div>
        {tr && <label className="menu-field">Length
          <NumberField value={tr.duration} step={0.1} min={0.1} max={3} suffix="s"
            onCommit={(v) => run({ op: 'setSlideAttr', slide: menu.slide, name: 'transition-duration', value: v })} />
        </label>}
        <div className="menu-note">For every slide at once: select nothing and choose the lesson's transition in the Edit tab.</div>
      </div>
    );
  }
  if (menu.body === 'passage') {
    const p = (s.passages ?? [])[menu.index];
    if (!p) return null;
    return (
      <div className="menu">
        <div className="menu-title">Spoken by {voiceName(p.voice)}</div>
        <label className="menu-field">Voice
          <select value={p.voice} onChange={(e) => run({ op: 'setPassageVoice', slide: menu.slide, passage: menu.index, voice: e.target.value })}>
            {voices.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>
        </label>
        <MenuItem onClick={() => { close(); setLoop([Math.max(s.start, p.start - 0.3), Math.min(s.start + s.duration, p.end + 0.3)]); }}>Play this passage in a loop</MenuItem>
        <MenuItem danger onClick={() => run({ op: 'removePassage', slide: menu.slide, passage: menu.index })}>Back to the slide's voice ({voiceName(s.voice)})</MenuItem>
      </div>
    );
  }
  if (menu.body === 'cue') {
    const c = s.cues[menu.index];
    return (
      <div className="menu">
        <div className="menu-title">{cueTitle(s, c).replace(' Drag to move.', '')}</div>
        <label className="menu-field">Shift
          <NumberField value={c.offset} step={0.05} min={-10} max={10} suffix="s"
            onCommit={(v) => run({ op: 'setCueOffset', slide: menu.slide, cue: menu.index, offset: v ?? 0 })} />
        </label>
        {c.offset !== 0 && <MenuItem onClick={() => run({ op: 'setCueOffset', slide: menu.slide, cue: menu.index, offset: 0 })}>Snap back to its word</MenuItem>}
        <MenuItem hint={`${(c.time - cueAnchor(s, c, tl.clickLead)).toFixed(2)} s`} disabled>Offset from word</MenuItem>
        {c.kind !== 'click'
          ? <MenuItem danger onClick={() => run({ op: 'removeCue', slide: menu.slide, cue: menu.index })}>Remove cue</MenuItem>
          : <div className="menu-note">A [click] starts its step. To remove it, remove the step in the HTML.</div>}
      </div>
    );
  }
  if (menu.body === 'pause') {
    const p = s.pauses[menu.index];
    return (
      <div className="menu">
        <div className="menu-title">Pause</div>
        <label className="menu-field">Length
          <NumberField value={p.seconds} step={0.1} min={0.05} max={30} suffix="s"
            onCommit={(v) => v !== null && run({ op: 'setPause', slide: menu.slide, pause: menu.index, seconds: v })} />
        </label>
        <MenuItem danger onClick={() => run({ op: 'removePause', slide: menu.slide, pause: menu.index })} hint="Del">Remove pause</MenuItem>
      </div>
    );
  }
  if (menu.body === 'words') {
    const range = selection?.kind === 'words' && selection.slide === menu.slide ? selection : { from: menu.index, to: menu.index };
    const w = s.words[menu.index];
    const el = selectedKey !== null ? s.elements.find((e) => e.key === selectedKey) : undefined;
    const anyEl = selectedKey !== null;
    return (
      <div className="menu">
        <div className="menu-title">“{range.from === range.to ? w.text : `${s.words[range.from].text} … ${s.words[range.to].text}`}”</div>
        <div className="menu-sub">Timing & playback</div>
        <MenuItem onClick={() => run({ op: 'insertPause', slide: menu.slide, word: menu.index, seconds: 0.5 })}>Insert pause before (0.5 s)</MenuItem>
        <MenuItem onClick={() => run({ op: 'insertPause', slide: menu.slide, word: menu.index, seconds: 1 })}>Insert pause before (1 s)</MenuItem>
        {range.from === range.to && <MenuItem onClick={() => { close(); wordToSay(menu.slide, menu.index); }}>Pronunciation…</MenuItem>}
        <MenuItem onClick={() => { close(); setLoop([Math.max(s.start, s.words[range.from].start - 0.6), Math.min(s.start + s.duration, s.words[range.to].end + 0.6)]); }}>
          Loop {range.from === range.to ? 'around this word' : 'this passage'}</MenuItem>
        <div className="menu-sep" />
        <div className="menu-sub">Speaking speed <span className="muted">(Shift-click for range)</span></div>
        <div className="menu-chips">
          {[0.8, 0.9, 1, 1.1, 1.2].map((v) => (
            <button key={v} type="button" className="chip" onClick={() => run({ op: 'setSpeed', slide: menu.slide, from: range.from, to: range.to, speed: v })}>{v.toFixed(1)}×</button>
          ))}
        </div>
        <div className="menu-sep" />
        <label className="menu-field">Voice
          <select value="" onChange={(e) => e.target.value && run({ op: 'setVoice', slide: menu.slide, from: range.from, to: range.to, voice: e.target.value })}>
            <option value="">Speak {range.from === range.to ? 'this word' : 'the selection'} with…</option>
            {voices.filter((v) => v.id !== s.voice).map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>
        </label>
        {anyEl && (
          <>
            <div className="menu-sep" />
            <div className="menu-sub">Selected element: {el ? el.label : 'from the preview'}</div>
            <MenuItem disabled={!!el?.step} onClick={() => run({ op: 'addCue', slide: menu.slide, kind: 'show', key: selectedKey!, word: menu.index })}>Show it here</MenuItem>
            <MenuItem onClick={() => run({ op: 'addCue', slide: menu.slide, kind: 'hide', key: selectedKey!, word: menu.index })}>Hide it here</MenuItem>
            <MenuItem onClick={() => run({ op: 'addCue', slide: menu.slide, kind: 'mark', key: selectedKey!, word: menu.index })}>Mark it here</MenuItem>
            <MenuItem onClick={() => run({ op: 'addCue', slide: menu.slide, kind: 'focus', key: selectedKey!, word: menu.index })}>Zoom to it here</MenuItem>
          </>
        )}
        {s.focus.length > 0 && <MenuItem onClick={() => run({ op: 'addCue', slide: menu.slide, kind: 'unfocus', word: menu.index })}>Zoom back out here</MenuItem>}
        {(s.marks ?? []).length > 0 && <MenuItem onClick={() => run({ op: 'addCue', slide: menu.slide, kind: 'unmark', word: menu.index })}>Remove the marks here</MenuItem>}
        {!anyEl && <div className="menu-note">Tip: click an element in the preview first to show, hide, mark or zoom to it at a word.</div>}
      </div>
    );
  }
  if (menu.body === 'element') {
    const el = s.elements.find((e) => e.key === menu.index) as AnimElement;
    const ev = el.events[menu.ev ?? 0] as AnimEvent;
    const attr = ev.type === 'enter' ? 'enter' : 'exit';
    const steps = s.cues.filter((c) => c.kind === 'click').length;
    return (
      <div className="menu menu-cols">
        <div className="menu-title">{el.label}</div>
        <div className="menu-sub">{ev.type === 'enter' ? 'Enters with' : 'Leaves with'}</div>
        <div className="menu-chips">
          {EFFECTS.map((fx) => (
            <button key={fx} type="button" className={`chip${ev.effect === fx ? ' active' : ''}`}
              onClick={() => run({ op: 'setElementAttr', key: el.key, name: attr, value: fx })}>{fx}</button>
          ))}
        </div>
        {ev.type === 'enter' && steps > 0 && (
          <>
            <div className="menu-sub">Leaves at step</div>
            <div className="menu-chips">
              {Array.from({ length: steps }, (_, i) => i + 1).filter((n) => !el.step || n > el.step).map((n) => (
                <button key={n} type="button" className="chip" onClick={() => run({ op: 'setElementAttr', key: el.key, name: 'out', value: n })}>{n}</button>
              ))}
            </div>
          </>
        )}
        {(s.marks ?? []).some((m) => m.key === el.key) && (
          <>
            <div className="menu-sub">Mark style</div>
            <div className="menu-chips">
              {MARK_STYLES.map((m) => (
                <button key={m} type="button" className={`chip${s.marks.find((x) => x.key === el.key)?.style === m ? ' active' : ''}`}
                  onClick={() => run({ op: 'setElementAttr', key: el.key, name: 'mark', value: m })}>{m}</button>
              ))}
            </div>
          </>
        )}
        {ev.type === 'exit' && ev.cue !== null && s.cues[ev.cue]?.kind === 'click' &&
          <MenuItem danger onClick={() => run({ op: 'setElementAttr', key: el.key, name: 'out', value: null })}>Don't leave</MenuItem>}
        {ev.cue !== null && s.cues[ev.cue]?.kind !== 'click' &&
          <MenuItem danger onClick={() => run({ op: 'removeCue', slide: menu.slide, cue: ev.cue! })}>Remove this cue</MenuItem>}
      </div>
    );
  }
  // slide
  return (
    <div className="menu">
      <div className="menu-title">Slide {s.number}: {s.title}</div>
      <label className="menu-field">Lead-in
        <NumberField value={s.leadIn} step={0.1} min={0} max={30} suffix="s" onCommit={(v) => run({ op: 'setSlideAttr', slide: menu.slide, name: 'lead-in', value: v })} />
      </label>
      <label className="menu-field">Tail
        <NumberField value={s.tail} step={0.1} min={0} max={30} suffix="s" onCommit={(v) => run({ op: 'setSlideAttr', slide: menu.slide, name: 'tail', value: v })} />
      </label>
      <MenuItem onClick={() => run({ op: 'insertPause', slide: menu.slide, word: null, seconds: 1 })}>Add 1 s pause at the end of the narration</MenuItem>
      <MenuItem onClick={() => { close(); setLoop([s.start, s.start + s.duration]); }}>Play this slide in a loop</MenuItem>
    </div>
  );
}
