import { useEffect, useRef, useState } from 'react';
import type { Clock } from './clock';
import { useClock } from './clock';
import { Preview } from './Preview';
import { fmtTime, slideAt, wordAt } from './timelineMath';
import type { ReviewNote, Timeline } from './types';
import { Button } from './ui';

const NOTES_PREFIX = 'slidesync.notes.';

export function loadReviewNotes(lessonId: string): ReviewNote[] {
  try {
    const raw = localStorage.getItem(NOTES_PREFIX + lessonId);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function saveReviewNotes(lessonId: string, notes: ReviewNote[]): void {
  try {
    localStorage.setItem(NOTES_PREFIX + lessonId, JSON.stringify(notes));
  } catch { /* storage unavailable */ }
}

/**
 * Full-screen watch-through overlay: watch the video end-to-end and press M (or click Add note) to drop
 * timestamped review notes that automatically flow into the Export-for-Copilot dialog.
 */
export function ReviewModal({ lessonId, version, tl, clock, notes, onChangeNotes, onExport, onClose }: {
  lessonId: string;
  version: string;
  tl: Timeline;
  clock: Clock;
  notes: ReviewNote[];
  onChangeNotes: (notes: ReviewNote[]) => void;
  onExport: () => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState('');
  const [adding, setAdding] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const t = useClock(clock, (c) => c.t);
  const playing = useClock(clock, (c) => c.playing);
  const curIdx = slideAt(tl, t);
  const slide = tl.slides[curIdx] ?? tl.slides[0];

  const startNote = () => {
    if (clock.playing) clock.pause();
    setAdding(true);
    requestAnimationFrame(() => inputRef.current?.focus());
  };

  const submitNote = () => {
    const text = draft.trim();
    if (!text) { setAdding(false); return; }
    const wi = slide ? wordAt(slide, clock.t) : null;
    const quote = slide && wi !== null
      ? slide.words.slice(Math.max(0, wi - 2), wi + 4).map((w) => w.text).join(' ').trim()
      : undefined;
    const note: ReviewNote = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      slide: slide ? slide.number : 1,
      time: Math.round(clock.t * 10) / 10,
      text,
      quote,
      done: false,
    };
    onChangeNotes([...notes, note].sort((a, b) => a.time - b.time));
    setDraft('');
    setAdding(false);
  };

  const toggleDone = (id: string) => {
    onChangeNotes(notes.map((n) => (n.id === id ? { ...n, done: !n.done } : n)));
  };

  const removeNote = (id: string) => {
    onChangeNotes(notes.filter((n) => n.id !== id));
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest('input, textarea')) return;
      if (e.key === 'Escape') { e.preventDefault(); onClose(); }
      else if (e.key === ' ') { e.preventDefault(); clock.toggle(); }
      else if (e.key === 'm' || e.key === 'M') { e.preventDefault(); startNote(); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); clock.seek(clock.t - (e.shiftKey ? 5 : 1)); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); clock.seek(clock.t + (e.shiftKey ? 5 : 1)); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [clock, onClose]);

  const openCount = notes.filter((n) => !n.done).length;

  return (
    <div className="review-overlay" role="dialog" aria-modal="true" aria-label="Review mode">
      <header className="review-head">
        <strong>Review Mode</strong>
        {slide && <span className="muted">Slide {slide.number}: {slide.title}</span>}
        <div className="grow" />
        <span className="muted review-hint"><kbd>Space</kbd> play · <kbd>M</kbd> add note · <kbd>Esc</kbd> exit</span>
        {openCount > 0 && (
          <Button small variant="primary" icon="export" onClick={() => { onClose(); onExport(); }}>
            Export with {openCount} note{openCount > 1 ? 's' : ''}
          </Button>
        )}
        <Button small variant="ghost" icon="close" onClick={onClose}>Exit</Button>
      </header>
      <div className="review-body">
        <div className="review-stage">
          <Preview lessonId={lessonId} version={version} size={tl.size} clock={clock}
            selectedKey={null} onSelect={() => {}} onReport={() => {}} />
          <div className="review-controls">
            <Button small variant="ghost" icon={playing ? 'pause' : 'play'} onClick={() => clock.toggle()} />
            <span className="mono">{fmtTime(t)}</span>
            <input type="range" className="review-scrub" min={0} max={Math.max(tl.duration, 0.01)} step={0.05}
              value={Math.min(t, tl.duration)} aria-label="Seek video"
              onChange={(e) => clock.seek(Number(e.target.value))} />
            <span className="mono muted">{fmtTime(tl.duration)}</span>
            <Button small variant="primary" icon="pen" onClick={startNote}>Add note (M)</Button>
          </div>
          {adding && (
            <div className="review-composer">
              <span className="mono review-ts">Slide {slide?.number ?? 1} · {fmtTime(clock.t)}</span>
              <input ref={inputRef} value={draft} placeholder="What should change here? (e.g. diagram too small, shorten bullet)"
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') { e.preventDefault(); submitNote(); }
                  if (e.key === 'Escape') { e.preventDefault(); setAdding(false); setDraft(''); }
                }} />
              <Button small variant="ghost" onClick={() => { setAdding(false); setDraft(''); }}>Cancel</Button>
              <Button small variant="primary" onClick={submitNote}>Save note</Button>
            </div>
          )}
        </div>
        <aside className="review-notes" aria-label="Review notes">
          <div className="review-notes-head">
            <h3>Notes</h3>
            <span className="muted">{openCount} open</span>
            <div className="grow" />
            {notes.length > 0 && (
              <button type="button" className="link-btn" onClick={() => { if (window.confirm('Clear all review notes for this lesson?')) onChangeNotes([]); }}>Clear</button>
            )}
          </div>
          {notes.length === 0 ? (
            <p className="hint">Watch the video and press <kbd>M</kbd> whenever you spot something to improve. Your timestamped notes will be included automatically when you Export for Copilot.</p>
          ) : (
            <ul className="review-notes-list">
              {notes.map((n) => (
                <li key={n.id} className={n.done ? 'done' : undefined}>
                  <div className="row gap-s">
                    <input type="checkbox" checked={!!n.done} aria-label="Mark note resolved" onChange={() => toggleDone(n.id)} />
                    <button type="button" className="review-jump mono" onClick={() => clock.seek(n.time)}>
                      Slide {n.slide} · {fmtTime(n.time)}
                    </button>
                    <div className="grow" />
                    <button type="button" className="review-del" aria-label="Delete note" onClick={() => removeNote(n.id)}>×</button>
                  </div>
                  <p className="review-note-text">{n.text}</p>
                  {n.quote && <small className="muted">“…{n.quote}…”</small>}
                </li>
              ))}
            </ul>
          )}
        </aside>
      </div>
    </div>
  );
}
