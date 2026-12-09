import { useEffect, useRef, useState } from 'react';
import { PLAYBACK_RATES, type Clock } from './clock';
import { useClock } from './clock';
import { Preview } from './Preview';
import { fmtTime, slideAt, wordAt } from './timelineMath';
import type { ReviewNote, Timeline } from './types';
import { Button, ConfirmModal } from './ui';

const NOTES_PREFIX = 'eumolpus.notes.';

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
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState('');
  const [confirmClear, setConfirmClear] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const t = useClock(clock, (c) => c.t);
  const playing = useClock(clock, (c) => c.playing);
  const rate = useClock(clock, (c) => c.playbackRate);
  const muted = useClock(clock, (c) => c.muted);
  const curIdx = slideAt(tl, t);
  const slide = tl.slides[curIdx] ?? tl.slides[0];
  const cycleRate = () => {
    const idx = PLAYBACK_RATES.indexOf(rate as (typeof PLAYBACK_RATES)[number]);
    clock.setPlaybackRate(PLAYBACK_RATES[(idx + 1) % PLAYBACK_RATES.length]);
  };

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

  const commitEditNote = (id: string) => {
    const trimmed = editText.trim();
    if (trimmed) onChangeNotes(notes.map((n) => (n.id === id ? { ...n, text: trimmed } : n)));
    setEditingId(null);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest('input, textarea') || document.querySelector('.modal')) return;
      if (e.key === 'Escape') { e.preventDefault(); onClose(); }
      else if (e.key === ' ') { e.preventDefault(); clock.toggle(); }
      else if (e.key === 'm' || e.key === 'M') { e.preventDefault(); startNote(); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); clock.seek(clock.t - (e.shiftKey ? 5 : 1)); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); clock.seek(clock.t + (e.shiftKey ? 5 : 1)); }
      else if (e.key === 'PageUp' || e.key === 'PageDown') {
        e.preventDefault();
        const next = slideAt(tl, clock.t) + (e.key === 'PageDown' ? 1 : -1);
        if (tl.slides[next]) clock.seek(tl.slides[next].start);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [clock, onClose, tl]);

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
            <Button small variant="ghost" icon={playing ? 'pause' : 'play'} tip={playing ? 'Pause · Space' : 'Play · Space'} className="tip-up" onClick={() => clock.toggle()} />
            <Button small variant="ghost" icon="prev" tip="Previous slide · PgUp" className="tip-up"
              onClick={() => clock.seek(tl.slides[Math.max(0, (clock.t - tl.slides[curIdx].start > 0.5 ? curIdx : curIdx - 1))].start)} />
            <Button small variant="ghost" icon="next" tip="Next slide · PgDn" className="tip-up" disabled={!tl.slides[curIdx + 1]}
              onClick={() => tl.slides[curIdx + 1] && clock.seek(tl.slides[curIdx + 1].start)} />
            <span className="mono">{fmtTime(t)}</span>
            <div className="review-scrub-wrap">
              <div className="review-markers" aria-hidden="true">
                {tl.slides.slice(1).map((s) => (
                  <span key={`sl-${s.number}`} className="review-slide-tick" style={{ left: `${(s.start / Math.max(tl.duration, 0.01)) * 100}%` }} />
                ))}
                {notes.map((n) => (
                  <button key={n.id} type="button" className={`review-note-pin${n.done ? ' done' : ''}`}
                    style={{ left: `${Math.min(100, (n.time / Math.max(tl.duration, 0.01)) * 100)}%` }}
                    title={`Slide ${n.slide} (${fmtTime(n.time)}): ${n.text}`}
                    onClick={() => clock.seek(n.time)} />
                ))}
              </div>
              <input type="range" className="review-scrub" min={0} max={Math.max(tl.duration, 0.01)} step={0.05}
                value={Math.min(t, tl.duration)} aria-label="Seek video"
                onChange={(e) => clock.seek(Number(e.target.value))} />
            </div>
            <span className="mono muted">{fmtTime(tl.duration)}</span>
            <Button small variant="ghost" className="tip-up rate-btn" tip="Preview playback speed" onClick={cycleRate}>{rate}×</Button>
            <Button small variant="ghost" icon={muted ? 'mute' : 'volume'} className="tip-up" tip={muted ? 'Unmute' : 'Mute'} onClick={() => clock.toggleMute()} />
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
              <button type="button" className="link-btn" onClick={() => setConfirmClear(true)}>Clear</button>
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
                    <button type="button" className="review-edit-btn" aria-label="Edit note" title="Edit note"
                      onClick={() => { setEditingId(n.id); setEditText(n.text); }}>✎</button>
                    <button type="button" className="review-del" aria-label="Delete note" onClick={() => removeNote(n.id)}>×</button>
                  </div>
                  {editingId === n.id ? (
                    <input autoFocus className="review-note-edit" value={editText} aria-label="Edit review note"
                      onChange={(e) => setEditText(e.target.value)}
                      onBlur={() => commitEditNote(n.id)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') { e.preventDefault(); commitEditNote(n.id); }
                        if (e.key === 'Escape') { e.preventDefault(); setEditingId(null); }
                      }} />
                  ) : (
                    <p className="review-note-text" title="Click to edit" onClick={() => { setEditingId(n.id); setEditText(n.text); }}>{n.text}</p>
                  )}
                  {n.quote && <small className="muted">“…{n.quote}…”</small>}
                </li>
              ))}
            </ul>
          )}
        </aside>
      </div>
      {confirmClear && (
        <ConfirmModal title="Clear review notes" danger confirmLabel="Clear all"
          message="Remove all review notes for this lesson? This cannot be undone."
          onConfirm={() => { onChangeNotes([]); setConfirmClear(false); }}
          onCancel={() => setConfirmClear(false)} />
      )}
    </div>
  );
}
