import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { urls } from './api';
import type { Clock } from './clock';
import type { CssAnimation, LayoutIssue } from './types';

interface Runtime {
  ready: Promise<boolean>;
  seek(t: number): string;
  cssAnimations(): CssAnimation[];
  layoutReport(): LayoutIssue[];
  elementAt(x: number, y: number): number | null;
  highlight(key: number | null): void;
  rectOf?(key: number | null): Rect | null; // older runtimes don't have it
}

type Rect = { x: number; y: number; w: number; h: number };

type Frame = { v: string; ready: boolean };

/**
 * The lesson as it will render, scaled to fit. A new timeline version loads in a hidden iframe and
 * replaces the visible one only once it is ready, so edits never flash.
 */
export function Preview({ lessonId, version, size, clock, selectedKey, onSelect, onReport, toolbar }: {
  /** Shown under the selected element (above it when there is no room below). */
  toolbar?: ReactNode;
  lessonId: string;
  version: string;
  size: [number, number];
  clock: Clock;
  selectedKey: number | null;
  onSelect: (key: number | null) => void;
  onReport: (r: { css: CssAnimation[]; layout: LayoutIssue[] }) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const tools = useRef<HTMLDivElement>(null);
  const [rect, setRect] = useState<Rect | null>(null);
  const [scale, setScale] = useState(0.4);
  const [frames, setFrames] = useState<Frame[]>([{ v: version, ready: false }]);
  const runtimes = useRef(new Map<string, Runtime>());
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

  useEffect(() => {
    if (!active) return;
    const rt = runtimes.current.get(active);
    if (!rt) return;
    return clock.addTarget((t) => {
      try {
        rt.seek(t);
        rt.highlight(selected.current);
        if (!clock.playing) measure(rt);
      } catch { /* the frame is being replaced */ }
    });
  }, [active, clock]); // eslint-disable-line react-hooks/exhaustive-deps

  /** Where the selected element is now, so the toolbar can sit next to it. */
  const measure = (rt: Runtime | undefined) => {
    let r: Rect | null = null;
    try { r = rt?.rectOf?.(selected.current) ?? null; } catch { r = null; }
    setRect((old) => (old && r && old.x === r.x && old.y === r.y && old.w === r.w && old.h === r.h ? old : r));
  };

  useEffect(() => {
    const rt = active ? runtimes.current.get(active) : undefined;
    try { rt?.highlight(selectedKey); } catch { /* ignore */ }
    measure(rt);
  }, [selectedKey, active]); // eslint-disable-line react-hooks/exhaustive-deps

  const loaded = async (v: string, iframe: HTMLIFrameElement) => {
    const win = iframe.contentWindow as (Window & { slidesync?: Runtime }) | null;
    const rt = win?.slidesync;
    if (!rt) return;
    await rt.ready;
    rt.seek(clock.t);
    runtimes.current.set(v, rt);
    win!.document.addEventListener('click', (e) => {
      e.preventDefault();
      onSelectRef.current(rt.elementAt(e.clientX, e.clientY));
    });
    // A click in the preview focuses its frame; pass keys on so Space, arrows, Esc and Ctrl+Z keep working.
    win!.document.addEventListener('keydown', (e) => {
      const fwd = new KeyboardEvent('keydown', {
        key: e.key, code: e.code, ctrlKey: e.ctrlKey, metaKey: e.metaKey, shiftKey: e.shiftKey, altKey: e.altKey, bubbles: true, cancelable: true,
      });
      document.body.dispatchEvent(fwd);
      if (fwd.defaultPrevented) e.preventDefault();
    });
    onReportRef.current({ css: rt.cssAnimations(), layout: rt.layoutReport() });
    setFrames((f) => {
      const i = f.findIndex((x) => x.v === v);
      if (i < 0) return f;
      for (const old of f.slice(0, i)) runtimes.current.delete(old.v);
      return f.slice(i).map((x) => (x.v === v ? { ...x, ready: true } : x));
    });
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

  return (
    <div className="preview" ref={box}>
      <div className="preview-stage" ref={stage} style={{ width: W * scale, height: H * scale }}>
        {frames.map((f) => (
          <iframe key={f.v} title="Lesson preview" src={urls.preview(lessonId, f.v)} sandbox="allow-scripts allow-same-origin"
            style={{ width: W, height: H, transform: `scale(${scale})`, opacity: f.v === active ? 1 : 0, zIndex: f.v === active ? 1 : 2 }}
            onLoad={(e) => loaded(f.v, e.currentTarget)} />
        ))}
        {!active && <div className="preview-loading">Loading preview…</div>}
      </div>
      {toolbar && toolPos && <div className="el-tools" ref={tools} style={toolPos}>{toolbar}</div>}
    </div>
  );
}
