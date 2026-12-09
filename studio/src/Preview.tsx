import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { urls } from './api';
import type { Clock } from './clock';
import type { CssAnimation, LayoutIssue } from './types';

/**
 * The lesson runs in a sandboxed iframe without allow-same-origin (an opaque origin), so Studio can't reach
 * into it. A small bridge in the preview page (PREVIEW_BRIDGE in server/app.py) drives `window.slidesync`
 * for us: we post `init`, `seek` and `highlight`; it answers `ready` and `rect`, and reports `select`
 * (a click) and `key` (a key press).
 */
class Link {
  constructor(readonly win: Window) {}
  post(msg: Record<string, unknown>) {
    // The frame's origin is opaque ("null"), so it can't be named as the target: the messages hold nothing secret.
    try { this.win.postMessage({ slidesync: 1, ...msg }, '*'); } catch { /* the frame is being replaced */ }
  }
}

type FromFrame =
  | { type: 'ready'; css: CssAnimation[]; layout: LayoutIssue[]; rect: Rect | null }
  | { type: 'rect'; rect: Rect | null }
  | { type: 'select'; key: number | null }
  | { type: 'editText'; key: number; text: string; rect: Rect }
  | { type: 'key'; key: string; code: string; ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; altKey: boolean };

type Rect = { x: number; y: number; w: number; h: number };

type Frame = { v: string; ready: boolean };

/**
 * The lesson as it will render, scaled to fit. A new timeline version loads in a hidden iframe and
 * replaces the visible one only once it is ready, so edits never flash.
 */
export function Preview({ lessonId, version, size, clock, selectedKey, onSelect, onReport, onSaveText, toolbar }: {
  /** Shown under the selected element (above it when there is no room below). */
  toolbar?: ReactNode;
  lessonId: string;
  version: string;
  size: [number, number];
  clock: Clock;
  selectedKey: number | null;
  onSelect: (key: number | null) => void;
  onReport: (r: { css: CssAnimation[]; layout: LayoutIssue[] }) => void;
  onSaveText?: (key: number, text: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const tools = useRef<HTMLDivElement>(null);
  const [rect, setRect] = useState<Rect | null>(null);
  const [editing, setEditing] = useState<{ key: number; text: string; orig: string; rect: Rect } | null>(null);
  const [scale, setScale] = useState(0.4);
  const [frames, setFrames] = useState<Frame[]>([{ v: version, ready: false }]);
  const links = useRef(new Map<string, Link>());
  const selected = useRef(selectedKey);
  selected.current = selectedKey;
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const onReportRef = useRef(onReport);
  onReportRef.current = onReport;
  const [W, H] = size;

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect();
      setScale(Math.max(0.05, Math.min(r.width / W, r.height / H)));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [W, H]);

  useEffect(() => {
    setFrames((f) => (f.some((x) => x.v === version) ? f : [...f.filter((x) => x.ready).slice(-1), { v: version, ready: false }]));
  }, [version]);

  const active = [...frames].reverse().find((f) => f.ready)?.v;
  const activeRef = useRef(active);
  activeRef.current = active;

  /** Where the selected element is now, so the toolbar can sit next to it. */
  const setMeasured = (r: Rect | null) =>
    setRect((old) => (old && r && old.x === r.x && old.y === r.y && old.w === r.w && old.h === r.h ? old : r));

  // Messages from the preview frames: only from one of our iframes, which are sandboxed (origin "null").
  useEffect(() => {
    const onMessage = (e: MessageEvent) => {
      const m = e.data as FromFrame & { slidesync?: number };
      if (!m || m.slidesync !== 1 || e.origin !== 'null') return;
      const v = [...links.current].find(([, l]) => l.win === e.source)?.[0];
      if (v === undefined) return;
      if (m.type === 'ready') {
        onReportRef.current({ css: m.css, layout: m.layout });
        setMeasured(m.rect);
        setFrames((f) => {
          const i = f.findIndex((x) => x.v === v);
          if (i < 0) return f;
          for (const old of f.slice(0, i)) links.current.delete(old.v);
          return f.slice(i).map((x) => (x.v === v ? { ...x, ready: true } : x));
        });
      } else if (v !== activeRef.current) {
        return; // a frame that is loading or being replaced
      } else if (m.type === 'rect') {
        setMeasured(m.rect);
      } else if (m.type === 'select') {
        setEditing(null);
        onSelectRef.current(m.key);
      } else if (m.type === 'editText') {
        onSelectRef.current(m.key);
        setEditing({ key: m.key, text: m.text, orig: m.text, rect: m.rect });
      } else if (m.type === 'key') {
        // A click in the preview focuses its frame; pass keys on so Space, arrows, Esc and Ctrl+Z keep working.
        document.body.dispatchEvent(new KeyboardEvent('keydown', {
          key: m.key, code: m.code, ctrlKey: m.ctrlKey, metaKey: m.metaKey, shiftKey: m.shiftKey, altKey: m.altKey,
          bubbles: true, cancelable: true,
        }));
      }
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, []);

  useEffect(() => {
    if (!active) return;
    const link = links.current.get(active);
    if (!link) return;
    return clock.addTarget((t) => link.post({ type: 'seek', t, key: selected.current, measure: !clock.playing }));
  }, [active, clock]);

  useEffect(() => {
    if (active) links.current.get(active)?.post({ type: 'highlight', key: selectedKey });
  }, [selectedKey, active]);

  const loaded = (v: string, iframe: HTMLIFrameElement) => {
    const win = iframe.contentWindow;
    if (!win) return;
    const link = new Link(win);
    links.current.set(v, link);
    link.post({ type: 'init', t: clock.t, key: selected.current });
  };

  // Toolbar position in the preview box: under the element, flipped above it near the bottom edge.
  let toolPos: { left: number; top: number } | null = null;
  if (toolbar && rect && stage.current) {
    const sx = stage.current.offsetLeft, sy = stage.current.offsetTop;
    const tw = tools.current?.offsetWidth ?? 320, th = tools.current?.offsetHeight ?? 34;
    const below = sy + (rect.y + rect.h) * scale + 10;
    const above = sy + rect.y * scale - th - 10;
    const boxH = box.current?.clientHeight ?? 0;
    const boxW = box.current?.clientWidth ?? 0;
    toolPos = {
      left: Math.max(4, Math.min(sx + rect.x * scale - 4, boxW - tw - 4)),
      top: below + th > Math.max(boxH, sy + H * scale) + 4 && above > 0 ? above : below,
    };
  }

  const commitText = () => {
    if (!editing) return;
    const { key, text, orig } = editing;
    setEditing(null);
    if (text !== orig && onSaveText) onSaveText(key, text);
  };

  // Inline text editor position over the double-clicked element.
  let editPos: { left: number; top: number; width: number } | null = null;
  if (editing && stage.current) {
    const sx = stage.current.offsetLeft, sy = stage.current.offsetTop;
    const boxW = box.current?.clientWidth ?? 400;
    const ew = Math.max(240, Math.min(460, editing.rect.w * scale + 40));
    editPos = {
      left: Math.max(8, Math.min(sx + editing.rect.x * scale - 4, boxW - ew - 8)),
      top: Math.max(8, sy + editing.rect.y * scale - 4),
      width: ew,
    };
  }

  return (
    <div className="preview" ref={box}>
      <div className="preview-stage" ref={stage} style={{ width: W * scale, height: H * scale }}>
        {/* No allow-same-origin: the lesson gets an opaque origin and talks to Studio only through the bridge. */}
        {frames.map((f) => (
          <iframe key={f.v} title="Lesson preview" src={urls.preview(lessonId, f.v)} sandbox="allow-scripts"
            style={{ width: W, height: H, transform: `scale(${scale})`, opacity: f.v === active ? 1 : 0, zIndex: f.v === active ? 1 : 2 }}
            onLoad={(e) => loaded(f.v, e.currentTarget)} />
        ))}
        {!active && <div className="preview-loading">Loading preview…</div>}
      </div>
      {editing && editPos && (
        <div className="inline-text-edit" style={editPos}>
          <input autoFocus value={editing.text}
            aria-label="Edit element text"
            onChange={(e) => setEditing((ed) => (ed ? { ...ed, text: e.target.value } : null))}
            onKeyDown={(e) => {
              if (e.key === 'Enter') { e.preventDefault(); commitText(); }
              if (e.key === 'Escape') { e.preventDefault(); setEditing(null); }
            }} />
          <div className="inline-text-actions">
            <span className="muted">Enter to save · Esc to cancel</span>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(null)}>Cancel</button>
            <button type="button" className="btn btn-primary btn-sm" onClick={commitText}>Save</button>
          </div>
        </div>
      )}
      {!editing && toolbar && toolPos && <div className="el-tools" ref={tools} style={toolPos}>{toolbar}</div>}
    </div>
  );
}
