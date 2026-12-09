import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';

// --- icons (24px grid, stroke) ---------------------------------------------------------------
const paths: Record<string, ReactNode> = {
  play: <path d="M7 5v14l12-7z" fill="currentColor" stroke="none" />,
  pause: <><rect x="6" y="5" width="4" height="14" rx="1" fill="currentColor" stroke="none" /><rect x="14" y="5" width="4" height="14" rx="1" fill="currentColor" stroke="none" /></>,
  prev: <><path d="M6 5v14" /><path d="M18 5 9 12l9 7z" fill="currentColor" /></>,
  next: <><path d="M18 5v14" /><path d="M6 5l9 7-9 7z" fill="currentColor" /></>,
  back: <path d="M15 5l-7 7 7 7" />,
  upload: <><path d="M12 16V4" /><path d="M7 9l5-5 5 5" /><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></>,
  download: <><path d="M12 4v12" /><path d="M7 11l5 5 5-5" /><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></>,
  film: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M7 5v14M17 5v14M3 9h4M3 15h4M17 9h4M17 15h4" /></>,
  undo: <><path d="M9 14 4 9l5-5" /><path d="M4 9h11a5 5 0 0 1 0 10h-3" /></>,
  redo: <><path d="m15 14 5-5-5-5" /><path d="M20 9H9a5 5 0 0 0 0 10h3" /></>,
  settings: <><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></>,
  trash: <><path d="M4 7h16" /><path d="M10 11v6M14 11v6" /><path d="M6 7l1 13h10l1-13" /><path d="M9 7V4h6v3" /></>,
  check: <path d="M5 12l5 5L20 7" />,
  warn: <><path d="M12 3 2 20h20z" /><path d="M12 10v4M12 17.5v.5" /></>,
  error: <><circle cx="12" cy="12" r="9" /><path d="M12 7v6M12 16.5v.5" /></>,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  volume: <><path d="M4 9v6h4l5 4V5L8 9z" fill="currentColor" /><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a7.5 7.5 0 0 1 0 11" /></>,
  mute: <><path d="M4 9v6h4l5 4V5L8 9z" fill="currentColor" /><path d="m16 9 5 6M21 9l-5 6" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  copy: <><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V5a1 1 0 0 1 1-1h10" /></>,
  export: <><path d="M14 4h6v6" /><path d="M20 4 11 13" /><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" /></>,
  minus: <path d="M5 12h14" />,
  history: <><path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><path d="M3 3v5h5" /><path d="M12 7v5l3 3" /></>,
  list: <><path d="M9 6h11M9 12h11M9 18h11" /><circle cx="4.5" cy="6" r="1" /><circle cx="4.5" cy="12" r="1" /><circle cx="4.5" cy="18" r="1" /></>,
  mic: <><rect x="9" y="3" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></>,
  fit: <><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" /></>,
  more: <><circle cx="5" cy="12" r="1.5" fill="currentColor" /><circle cx="12" cy="12" r="1.5" fill="currentColor" /><circle cx="19" cy="12" r="1.5" fill="currentColor" /></>,
  sliders: <><path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0" /><circle cx="16" cy="6" r="2" /><circle cx="10" cy="12" r="2" /><circle cx="18" cy="18" r="2" /></>,
  pen: <><path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" /></>,
  book: <><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z" /><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5" /></>,
  checkCircle: <><circle cx="12" cy="12" r="9" /><path d="m8.5 12 2.5 2.5 4.5-5" /></>,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  moon: <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />,
  sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.5 9a2.5 2.5 0 0 1 4.9.8c0 1.7-2.4 2.2-2.4 3.7M12 17h.01" /></>,
  expand: <path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M16 21h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3" />,
  repeat: <><path d="m17 2 4 4-4 4" /><path d="M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4" /><path d="M21 13v1a4 4 0 0 1-4 4H3" /></>,
  transition: <><rect x="3" y="5" width="8" height="14" rx="1.5" /><rect x="13" y="5" width="8" height="14" rx="1.5" strokeDasharray="2 2" /></>,
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
  down: <path d="m6 9 6 6 6-6" />,
  layers: <><path d="m12 2 10 5-10 5L2 7z" /><path d="m2 17 10 5 10-5" /><path d="m2 12 10 5 10-5" /></>,
  text: <path d="M4 7V4h16v3M9 20h6M12 4v16" />,
  cue: <><circle cx="12" cy="12" r="4" /><path d="M12 2v4M12 18v4" /></>,
  sparkle: <path d="M12 3v4M12 17v4M3 12h4M17 12h4M6.3 6.3l2.5 2.5M15.2 15.2l2.5 2.5M6.3 17.7l2.5-2.5M15.2 8.8l2.5-2.5" />,
  camera: <><path d="M3 8a2 2 0 0 1 2-2h2l2-2h6l2 2h2a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /><circle cx="12" cy="13" r="3.5" /></>,
  marker: <><path d="m9 11-6 6v3h9l3-3" /><path d="m22 12-4.6 4.6a2 2 0 0 1-2.8 0l-5.2-5.2a2 2 0 0 1 0-2.8L14 4" /></>,
  grid: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
  panelLeft: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M9 4v16" /></>,
  grip: <><circle cx="9" cy="7" r="1.2" fill="currentColor" stroke="none" /><circle cx="15" cy="7" r="1.2" fill="currentColor" stroke="none" /><circle cx="9" cy="12" r="1.2" fill="currentColor" stroke="none" /><circle cx="15" cy="12" r="1.2" fill="currentColor" stroke="none" /><circle cx="9" cy="17" r="1.2" fill="currentColor" stroke="none" /><circle cx="15" cy="17" r="1.2" fill="currentColor" stroke="none" /></>,
  rotateCcw: <><path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><path d="M3 3v5h5" /></>,
  keyboard: <><rect x="2" y="5" width="20" height="14" rx="2" /><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8" /></>,
  zoomSlide: <><rect x="4" y="6" width="16" height="12" rx="2" /><path d="M9 12h6M12 9v6" /></>,
  sort: <><path d="M4 7h12M4 12h8M4 17h4M18 7v10M15 14l3 3 3-3" /></>,
};

export function Icon({ name, size = 18 }: { name: keyof typeof paths | string; size?: number }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

// --- buttons -----------------------------------------------------------------------------------
type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  icon?: string;
  variant?: 'default' | 'primary' | 'ghost' | 'danger';
  small?: boolean;
  /** A short tooltip (also the accessible name of icon-only buttons). */
  tip?: string;
};

export function Button({ icon, variant = 'default', small, children, className = '', tip, ...rest }: BtnProps) {
  return (
    <button type="button" className={`btn btn-${variant}${small ? ' btn-sm' : ''}${children ? '' : ' btn-icon'} ${className}`}
      data-tip={tip} aria-label={rest['aria-label'] ?? (!children ? tip : undefined)} {...rest}>
      {icon && <Icon name={icon} size={small ? 15 : 16} />}
      {children && <span className="label">{children}</span>}
    </button>
  );
}

/** A segmented control: one of a few options. */
export function Seg<T extends string | number>({ value, options, onChange, className = '', label }: {
  value: T | null; options: { value: T; label: ReactNode; title?: string; disabled?: boolean }[]; onChange: (v: T) => void; className?: string; label?: string;
}) {
  return (
    <div className={`seg ${className}`} role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={String(o.value)} type="button" role="radio" aria-checked={o.value === value} title={o.title} disabled={o.disabled}
          className={o.value === value ? 'active' : ''} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

// --- theme: light / dark, following the system until the user picks one ---------------------------
type Theme = 'light' | 'dark';
const THEME_KEY = 'eumolpus.theme';
const themeListeners = new Set<() => void>();
const dark = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

let pageTheme: Theme | null | undefined; // used only when localStorage is blocked

function storedTheme(): Theme | null {
  if (pageTheme !== undefined) return pageTheme;
  try {
    const v = localStorage.getItem(THEME_KEY);
    return v === 'light' || v === 'dark' ? v : null;
  } catch {
    return null;
  }
}

function applyTheme() {
  const t = storedTheme();
  if (t) document.documentElement.dataset.theme = t;
  else delete document.documentElement.dataset.theme;
}

export function currentTheme(): Theme {
  return storedTheme() ?? (dark?.matches ? 'dark' : 'light');
}

export function setTheme(t: Theme) {
  try {
    if (t === (dark?.matches ? 'dark' : 'light')) localStorage.removeItem(THEME_KEY); // back to following the system
    else localStorage.setItem(THEME_KEY, t);
  } catch { /* storage blocked: the choice lasts for this page only */
    pageTheme = t;
  }
  applyTheme();
  themeListeners.forEach((l) => l());
}

if (typeof document !== 'undefined') {
  applyTheme();
  dark?.addEventListener('change', () => themeListeners.forEach((l) => l()));
}

export function useTheme(): Theme {
  return useSyncExternalStore((fn) => { themeListeners.add(fn); return () => { themeListeners.delete(fn); }; }, currentTheme);
}

export function ThemeButton() {
  const theme = useTheme();
  return <Button icon={theme === 'dark' ? 'sun' : 'moon'} variant="ghost" tip={theme === 'dark' ? 'Light mode' : 'Dark mode'}
    onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} />;
}

// --- modal -------------------------------------------------------------------------------------
export function Modal({ title, onClose, children, footer, wide }: {
  title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  // Focus moves into the dialog, Tab stays inside it, and focus returns to the opener afterwards.
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const focusable = () => Array.from(box.current?.querySelectorAll<HTMLElement>(
      'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])') ?? []);
    const body = box.current?.querySelector<HTMLElement>('.modal-body');
    const inBody = focusable().filter((el) => body?.contains(el));
    (body?.querySelector<HTMLElement>('[autofocus]') ?? inBody[0] ?? focusable().find((el) => !el.closest('.modal-head')) ?? box.current)?.focus();
    const k = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close.current();
      if (e.key !== 'Tab') return;
      const els = focusable();
      if (!els.length) return;
      const first = els[0], last = els[els.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    window.addEventListener('keydown', k);
    return () => { window.removeEventListener('keydown', k); opener?.focus?.(); };
  }, []);
  return (
    <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} tabIndex={-1} className={`modal${wide ? ' modal-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
        <header className="modal-head">
          <h2>{title}</h2>
          <Button icon="close" variant="ghost" onClick={onClose} aria-label="Close" />
        </header>
        <div className="modal-body">{children}</div>
        {footer && <footer className="modal-foot">{footer}</footer>}
      </div>
    </div>
  );
}

export function ConfirmModal({ title, message, confirmLabel = 'Confirm', cancelLabel = 'Cancel', danger = false, onConfirm, onCancel }: {
  title: string; message: ReactNode; confirmLabel?: string; cancelLabel?: string; danger?: boolean; onConfirm: () => void; onCancel: () => void;
}) {
  return (
    <Modal title={title} onClose={onCancel}
      footer={<>
        <div className="grow" />
        <Button onClick={onCancel}>{cancelLabel}</Button>
        <Button variant={danger ? 'danger' : 'primary'} className={danger ? 'btn-danger-solid' : ''} autoFocus onClick={onConfirm}>{confirmLabel}</Button>
      </>}>
      <p style={{ margin: '4px 0', lineHeight: 1.55 }}>{message}</p>
    </Modal>
  );
}

// --- popover / context menu --------------------------------------------------------------------
export function Popover({ x, y, onClose, children, className = '' }: {
  x: number; y: number; onClose: () => void; children: ReactNode; className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ x, y });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    // Measure again when the content grows (e.g. a voice list that loads after opening).
    const place = () => {
      const r = el.getBoundingClientRect();
      setPos({
        x: Math.max(8, Math.min(x, window.innerWidth - r.width - 8)),
        y: y + r.height + 8 > window.innerHeight ? Math.max(8, y - r.height) : y,
      });
    };
    place();
    const ro = new ResizeObserver(place);
    ro.observe(el);
    return () => ro.disconnect();
  }, [x, y]);
  useEffect(() => {
    const down = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) onClose(); };
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    const t = setTimeout(() => window.addEventListener('mousedown', down), 0);
    window.addEventListener('keydown', key);
    return () => { clearTimeout(t); window.removeEventListener('mousedown', down); window.removeEventListener('keydown', key); };
  }, [onClose]);
  return <div ref={ref} className={`popover ${className}`} style={{ left: pos.x, top: pos.y }}>{children}</div>;
}

export function MenuItem({ children, onClick, active, danger, disabled, hint }: {
  children: ReactNode; onClick?: () => void; active?: boolean; danger?: boolean; disabled?: boolean; hint?: string;
}) {
  return (
    <button type="button" className={`menu-item${active ? ' active' : ''}${danger ? ' danger' : ''}`} onClick={onClick} disabled={disabled}>
      <span className="menu-check">{active ? <Icon name="check" size={14} /> : null}</span>
      <span className="menu-label">{children}</span>
      {hint && <span className="menu-hint">{hint}</span>}
    </button>
  );
}

// --- number field that commits on Enter or blur -------------------------------------------------
let measure: CanvasRenderingContext2D | null | undefined; // one canvas to measure text widths
export function NumberField({ value, onCommit, step = 0.1, min, max, suffix, placeholder, disabled }: {
  value: number | null; onCommit: (v: number | null) => void; step?: number; min?: number; max?: number;
  suffix?: string; placeholder?: string; disabled?: boolean;
}) {
  const [text, setText] = useState(value === null ? '' : String(value));
  const input = useRef<HTMLInputElement>(null);
  const [unitLeft, setUnitLeft] = useState<number | null>(null);
  useLayoutEffect(() => {
    const el = input.current;
    if (!el || !suffix) return;
    const cs = getComputedStyle(el);
    const ctx = (measure ??= document.createElement('canvas').getContext('2d'));
    if (!ctx) return;
    ctx.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    setUnitLeft(parseFloat(cs.paddingLeft) + ctx.measureText(text).width + 4);
  }, [text, suffix]);
  useEffect(() => { setText(value === null ? '' : String(value)); }, [value]);
  const commit = () => {
    if (text.trim() === '') { if (value !== null) onCommit(null); return; }
    const v = Number(text);
    if (!Number.isFinite(v)) { setText(value === null ? '' : String(value)); return; }
    const c = Math.min(max ?? Infinity, Math.max(min ?? -Infinity, v));
    if (c !== value) onCommit(Math.round(c * 100) / 100);
    else setText(String(value));
  };
  return (
    <span className="numfield">
      <input ref={input} type="number" value={text} step={step} min={min} max={max} placeholder={placeholder} disabled={disabled}
        onChange={(e) => setText(e.target.value)} onBlur={commit}
        onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur(); }} />
      {/* The unit sits right after the number (digits are tabular, so 1ch each), not at the far edge. */}
      {suffix && text !== '' && unitLeft !== null && <span className="numfield-suffix" style={{ left: unitLeft }}>{suffix}</span>}
    </span>
  );
}

// --- toasts ------------------------------------------------------------------------------------
type Toast = { id: number; text: string; kind: 'info' | 'error' };
let toastId = 0;
const toastListeners = new Set<(t: Toast[]) => void>();
let toasts: Toast[] = [];

export function dismissToast(id: number) {
  toasts = toasts.filter((x) => x.id !== id);
  toastListeners.forEach((l) => l(toasts));
}

export function toast(text: string, kind: 'info' | 'error' = 'info') {
  const t = { id: ++toastId, text, kind };
  toasts = [...toasts, t];
  toastListeners.forEach((l) => l(toasts));
  setTimeout(() => dismissToast(t.id), kind === 'error' ? 7000 : 3500);
}

export function Toasts() {
  const [list, setList] = useState<Toast[]>([]);
  useEffect(() => {
    toastListeners.add(setList);
    return () => { toastListeners.delete(setList); };
  }, []);
  return (
    <div className="toasts" role="status">
      {list.map((t) => (
        <div key={t.id} className={`toast toast-${t.kind}`} onClick={() => dismissToast(t.id)} title="Click to dismiss">
          <Icon name={t.kind === 'error' ? 'error' : 'checkCircle'} size={16} />
          <span>{t.text}</span>
          <button type="button" className="toast-x" aria-label="Dismiss notification" onClick={(e) => { e.stopPropagation(); dismissToast(t.id); }}>
            <Icon name="close" size={13} />
          </button>
        </div>
      ))}
    </div>
  );
}

export function Progress({ value, indeterminate = false }: { value: number; indeterminate?: boolean }) {
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)));
  return (
    <div className={`progress${indeterminate ? ' progress-indeterminate' : ''}`} role="progressbar"
      aria-valuenow={indeterminate ? undefined : pct} aria-valuemin={0} aria-valuemax={100}>
      <div className="progress-bar" style={indeterminate ? undefined : { width: `${pct}%` }} />
    </div>
  );
}

/** Smoothly interpolates progress between discrete server updates using the remaining-time estimate.
 *  Never jumps backwards within a run, and shows an indeterminate bar while ETA is unknown at 0%. */
export function SmoothProgress({ value, remaining, indeterminate = false }: {
  value: number; remaining?: number | null; indeterminate?: boolean;
}) {
  const [shown, setShown] = useState(value);
  const shownRef = useRef(value);
  shownRef.current = shown;

  const anchor = useRef<{ base: number; at: number; rem: number | null }>({
    base: value, at: Date.now(), rem: remaining ?? null,
  });

  useEffect(() => {
    const now = Date.now();
    // Reset only on completion or when a brand-new job starts near 0.
    const base = value >= 1 ? 1 : (value < shownRef.current - 0.35 ? value : Math.max(shownRef.current, value));
    anchor.current = { base, at: now, rem: remaining ?? null };
    setShown(base);
  }, [value, remaining]);

  useEffect(() => {
    if (value >= 1 || remaining == null || remaining <= 0) return;
    const id = setInterval(() => {
      const a = anchor.current;
      if (a.rem == null || a.rem <= 0) return;
      const dt = (Date.now() - a.at) / 1000;
      // Ease smoothly toward 0.96 over the estimated remaining time, never stalling abruptly.
      const cap = Math.max(a.base, 0.96);
      const frac = 1 - Math.exp((-2.2 * dt) / Math.max(a.rem, 0.4));
      const next = Math.min(cap, a.base + (cap - a.base) * frac);
      setShown((prev) => (next > prev ? next : prev));
    }, 80);
    return () => clearInterval(id);
  }, [value, remaining]);

  const showIndeterminate = indeterminate && shown <= 0.001 && (remaining == null || remaining <= 0);
  return <Progress value={shown} indeterminate={showIndeterminate} />;
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(2)} GB`;
}

export function timeAgo(t: number): string {
  const s = Date.now() / 1000 - t;
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 2 * 86400) return 'yesterday';
  if (s < 7 * 86400) return `${Math.floor(s / 86400)} days ago`;
  return new Date(t * 1000).toLocaleDateString();
}

export function Spinner({ size = 16 }: { size?: number }) {
  return <span className="spinner" style={{ width: size, height: size }} aria-hidden="true" />;
}

/** Time left until `until` (client-anchored epoch seconds), counting down smoothly. */
export function Remaining({ until }: { until: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(t);
  }, []);
  const left = until - now / 1000;
  return <span className="remaining">{left < 0.5 ? 'almost done' : `about ${fmtLeft(left)} left`}</span>;
}

export function fmtLeft(s: number): string {
  if (s < 60) return `${Math.max(1, Math.ceil(s))} s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

/** Whole seconds since `since` (client-anchored ms timestamp), updated every 250 ms. */
export function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(t);
  }, []);
  return <span className="elapsed">{Math.max(0, Math.floor((now - since) / 1000))} s</span>;
}
