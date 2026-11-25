import { useEffect, useLayoutEffect, useRef, useState } from 'react';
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
}

type Frame = { v: string; ready: boolean };

/**
 * The lesson as it will render, scaled to fit. A new timeline version loads in a hidden iframe and
 * replaces the visible one only once it is ready, so edits never flash.
 */
export function Preview({ lessonId, version, size, clock, selectedKey, onSelect, onReport }: {
  lessonId: string;
  version: string;
  size: [number, number];
  clock: Clock;
  selectedKey: number | null;
  onSelect: (key: number | null) => void;
  onReport: (r: { css: CssAnimation[]; layout: LayoutIssue[] }) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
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
      } catch { /* the frame is being replaced */ }
    });
  }, [active, clock]);

  useEffect(() => {
    const rt = active ? runtimes.current.get(active) : undefined;
    try { rt?.highlight(selectedKey); } catch { /* ignore */ }
  }, [selectedKey, active]);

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
    onReportRef.current({ css: rt.cssAnimations(), layout: rt.layoutReport() });
    setFrames((f) => {
      const i = f.findIndex((x) => x.v === v);
      if (i < 0) return f;
      for (const old of f.slice(0, i)) runtimes.current.delete(old.v);
      return f.slice(i).map((x) => (x.v === v ? { ...x, ready: true } : x));
    });
  };

  return (
    <div className="preview" ref={box}>
      <div className="preview-stage" style={{ width: W * scale, height: H * scale }}>
        {frames.map((f) => (
          <iframe key={f.v} title="Lesson preview" src={urls.preview(lessonId, f.v)} sandbox="allow-scripts allow-same-origin"
            style={{ width: W, height: H, transform: `scale(${scale})`, opacity: f.v === active ? 1 : 0, zIndex: f.v === active ? 1 : 2 }}
            onLoad={(e) => loaded(f.v, e.currentTarget)} />
        ))}
        {!active && <div className="preview-loading">Loading preview…</div>}
      </div>
    </div>
  );
}
