import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { api, urls } from './api';
import type { Clock } from './clock';
import { useClock } from './clock';
import { playSample, useVoices } from './Settings';
import type { Selection } from './Timeline';
import { dedentNarration, fmtTime, wordAt } from './timelineMath';
import type { EditCommand, HistoryEntry, Issue, Job, LayoutIssue, LessonState, RenderInfo, SlideTimeline, Timeline, UploadDiff } from './types';
import { EFFECTS, MARK_STYLES, TRANSITIONS } from './types';
import { Button, Elapsed, Icon, Modal, NumberField, Progress, Spinner, fmtBytes, timeAgo, toast } from './ui';
import type { Processing } from './Editor';

// --- narration editor -------------------------------------------------------------------------
const TOKEN_RE = /<!--[\s\S]*?-->|\[[^\[\]]*\](?!\()/g;

function highlight(raw: string, now: [number, number] | null): ReactNode[] {
  const out: ReactNode[] = [];
  let pos = 0;
  const push = (text: string, start: number) => {
    if (!text) return;
    if (now && now[0] < start + text.length && now[1] > start) {
      const a = Math.max(0, now[0] - start);
      const b = Math.min(text.length, now[1] - start);
      out.push(text.slice(0, a), <mark key={`n${start}`} className="tok-now">{text.slice(a, b)}</mark>, text.slice(b));
    } else out.push(text);
  };
  for (const m of raw.matchAll(TOKEN_RE)) {
    push(raw.slice(pos, m.index), pos);
    const tok = m[0];
    const kind = tok.startsWith('<!--') ? 'comment' : (tok.match(/^\[\s*\/?(\w+)/)?.[1] ?? 'x').toLowerCase();
    out.push(<span key={m.index} className={`tok tok-${kind}`}>{tok}</span>);
    pos = m.index! + tok.length;
  }
  push(raw.slice(pos), pos);
  out.push('\n');
  return out;
}

export function NarrationPanel({ slide, clock, onEdit, processing, lastResult }: {
  slide: SlideTimeline; clock: Clock; onEdit: (cmd: EditCommand) => Promise<boolean>;
  processing: Processing | null; lastResult: string;
}) {
  const busy = processing !== null;
  const speakingHere = !!processing?.speaking && (processing.slide === null || processing.slide === slide.index);
  const [applied, setApplied] = useState(false); // show the result line right after an apply
  const shown = useMemo(() => dedentNarration(slide.narration), [slide.narration]);
  const [draft, setDraft] = useState(shown.text);
  const [error, setError] = useState<string | null>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const mirror = useRef<HTMLDivElement>(null);
  const dirty = draft !== shown.text;
  const nowWord = useClock(clock, (c) => (c.t >= slide.start && c.t < slide.start + slide.duration ? wordAt(slide, c.t) : null));

  useEffect(() => { setDraft(shown.text); setError(null); }, [slide.index, shown]);
  useEffect(() => { if (dirty) setApplied(false); }, [dirty]);
  useEffect(() => { setApplied(false); }, [slide.index]);

  const now: [number, number] | null = !dirty && nowWord !== null
    ? [shown.toText(slide.words[nowWord].src), shown.toText(slide.words[nowWord].srcEnd)] : null;
  const nodes = useMemo(() => highlight(draft, now), [draft, now?.[0], now?.[1]]); // eslint-disable-line react-hooks/exhaustive-deps

  const apply = async () => {
    setError(null);
    const ok = await onEdit({ op: 'setNarration', slide: slide.index, text: shown.toRaw(draft) });
    if (!ok) setError('Not applied: see the message above.');
    setApplied(ok);
  };
  const insert = (token: string) => {
    const el = area.current;
    if (!el) return;
    const a = el.selectionStart, b = el.selectionEnd;
    const before = draft.slice(0, a);
    const sep = before && !/\s$/.test(before) ? ' ' : '';
    const next = before + sep + token + ' ' + draft.slice(b);
    setDraft(next);
    requestAnimationFrame(() => { el.focus(); el.selectionStart = el.selectionEnd = a + sep.length + token.length + 1; });
  };

  return (
    <div className="narration">
      <div className="panel-head">
        <h3>Narration <span className="muted">· slide {slide.number}</span></h3>
        <div className="row gap-s">
          <Button small onClick={() => insert('[click]')}>[click]</Button>
          <Button small onClick={() => insert('[pause 1]')}>[pause]</Button>
        </div>
      </div>
      {slide.error && <div className="note note-error"><Icon name="error" size={15} /> {slide.error}</div>}
      {!slide.hasNarration && !dirty && <p className="hint">This slide has no narration yet. Type it here; it is added to the HTML as <code>&lt;aside data-narration&gt;</code>.</p>}
      {speakingHere && processing && (
        <div className="note note-processing" role="status">
          <Spinner size={15} />
          <span><b>Kokoro is speaking the new text…</b> <Elapsed since={processing.since} /><br />
            Changed passages are spoken in full, so this takes a few seconds. Preview, audio and timeline update when it's done.</span>
        </div>
      )}
      {!busy && applied && !dirty && lastResult && <div className="note note-done"><Icon name="check" size={15} /> {lastResult}</div>}
      <div className={`code-edit${speakingHere ? ' is-processing' : ''}`}>
        <div className="code-mirror" ref={mirror} aria-hidden="true">{nodes}</div>
        <textarea ref={area} value={draft} spellCheck readOnly={busy} aria-busy={busy}
          onChange={(e) => setDraft(e.target.value)}
          onScroll={(e) => { if (mirror.current) mirror.current.scrollTop = e.currentTarget.scrollTop; }}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); if (dirty) apply(); }
            if (e.key === 'Escape') setDraft(shown.text);
          }} />
      </div>
      {error && <p className="note note-error">{error}</p>}
      <div className="row gap-s">
        <span className="hint">{busy ? 'Editing is paused while the narration updates.' : dirty
          ? 'Ctrl+Enter applies. Passages whose text changed are spoken again.' : 'The highlighted word is playing.'}</span>
        <div className="grow" />
        <Button small disabled={!dirty || busy} onClick={() => setDraft(shown.text)}>Revert</Button>
        <Button small variant="primary" disabled={!dirty || busy} onClick={apply}>{speakingHere ? 'Speaking…' : 'Apply'}</Button>
      </div>
    </div>
  );
}

// --- inspector ---------------------------------------------------------------------------------
export function Inspector({ tl, state, selection, onEdit, onSelect }: {
  tl: Timeline; state: LessonState; selection: Selection; onEdit: (cmd: EditCommand) => Promise<boolean>; onSelect: (s: Selection) => void;
}) {
  const voices = useVoices();
  if (selection?.kind === 'element') {
    const s = tl.slides[selection.slide];
    const el = s?.elements.find((e) => e.key === selection.key);
    if (!s) return null;
    if (!el) {
      return (
        <div className="inspector">
          <h3>Element</h3>
          <p className="hint">This element has no animation. Click a word in the timeline and choose <b>Show it here</b> to
            make it appear on that word, or <b>Zoom to it here</b> to focus the camera on it.</p>
        </div>
      );
    }
    const enter = el.events.find((e) => e.type === 'enter');
    const exit = el.events.find((e) => e.type === 'exit');
    const steps = s.cues.filter((c) => c.kind === 'click').length;
    return (
      <div className="inspector">
        <h3>{el.label} <span className="muted">&lt;{el.tag}{el.id ? ` #${el.id}` : ''}&gt;</span></h3>
        <div className="grid2">
          <label>Enters<select value={el.enter} onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'enter', value: e.target.value })}>
            {EFFECTS.map((f) => <option key={f}>{f}</option>)}</select></label>
          <label>at<span className="value">{el.step ? `step ${el.step}` : enter?.cue != null ? `[show]` : enter ? 'slide start' : '—'}</span></label>
          <label>Duration<NumberField value={enter?.duration ?? null} min={0} max={60} step={0.05} suffix="s"
            onCommit={(v) => onEdit({ op: 'setElementAttr', key: el.key, name: 'duration', value: v })} /></label>
          <label>Delay<NumberField value={enter?.delay ?? 0} min={0} max={60} step={0.05} suffix="s"
            onCommit={(v) => onEdit({ op: 'setElementAttr', key: el.key, name: 'delay', value: v || null })} /></label>
          <label>Leaves<select value={el.exit} onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'exit', value: e.target.value })}>
            {EFFECTS.map((f) => <option key={f}>{f}</option>)}</select></label>
          {(s.marks ?? []).some((m) => m.key === el.key) && (
            <label>Mark<select value={s.marks.find((m) => m.key === el.key)!.style}
              onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'mark', value: e.target.value })}>
              {MARK_STYLES.map((m) => <option key={m}>{m}</option>)}</select></label>
          )}
          <label>at<select value={exit && exit.cue != null && s.cues[exit.cue].kind === 'click' ? String(s.cues.slice(0, exit.cue + 1).filter((c) => c.kind === 'click').length) : ''}
            onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'out', value: e.target.value || null })}>
            <option value="">{exit ? '[hide] cue' : 'never'}</option>
            {Array.from({ length: steps }, (_, i) => i + 1).filter((n) => !el.step || n > el.step).map((n) => <option key={n} value={n}>step {n}</option>)}
          </select></label>
        </div>
      </div>
    );
  }
  if (selection?.kind === 'slide') {
    const s = tl.slides[selection.slide];
    if (!s) return null;
    return (
      <div className="inspector">
        <h3>Slide {s.number} <span className="muted">{s.title}</span></h3>
        <div className="grid2">
          <label>Lead-in<NumberField value={s.leadIn} min={0} max={30} step={0.1} suffix="s"
            onCommit={(v) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'lead-in', value: v })} /></label>
          <label>Tail<NumberField value={s.tail} min={0} max={30} step={0.1} suffix="s"
            onCommit={(v) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'tail', value: v })} /></label>
          <label>Voice<select value={s.voice} onChange={(e) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'voice', value: e.target.value === state.voice ? null : e.target.value })}>
            {voices.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
          <label>Speed<NumberField value={s.speed} min={0.5} max={2} step={0.05} suffix="×"
            onCommit={(v) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'speed', value: v })} /></label>
          {s.index > 0 && <>
            <label>Transition in<select value={s.transition?.effect ?? 'none'}
              onChange={(e) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'transition', value: e.target.value === (state.transition ?? 'none') ? null : e.target.value })}>
              {TRANSITIONS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</select></label>
            <label>Length<NumberField value={s.transition?.duration ?? null} placeholder="—" min={0.1} max={3} step={0.1} suffix="s"
              onCommit={(v) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'transition-duration', value: v })} /></label>
          </>}
        </div>
      </div>
    );
  }
  if (selection?.kind === 'cue') {
    const s = tl.slides[selection.slide];
    const c = s?.cues[selection.cue];
    if (!c) return null;
    return (
      <div className="inspector">
        <h3>Cue <span className="muted">[{c.kind}{c.target ? ` ${c.target}` : ''}]</span></h3>
        <p className="hint">Fires {c.word !== null ? <>before “{s.words[c.word].text}”</> : 'at the end of the narration'} at {fmtTime(c.time, true)}.
          Drag the ◆ in the timeline onto another word, or shift it in seconds:</p>
        <div className="grid2">
          <label>Shift<NumberField value={c.offset} min={-10} max={10} step={0.05} suffix="s"
            onCommit={(v) => onEdit({ op: 'setCueOffset', slide: s.index, cue: selection.cue, offset: v ?? 0 })} /></label>
          {c.target && <label>Element<Button small onClick={() => {
            const el = s.elements.find((e) => e.id === c.target) ?? s.focus.find((f) => f.target === c.target);
            if (el) onSelect({ kind: 'element', slide: s.index, key: el.key });
          }}>#{c.target}</Button></label>}
        </div>
        {c.kind !== 'click' && <Button small variant="danger" icon="trash" onClick={() => onEdit({ op: 'removeCue', slide: s.index, cue: selection.cue })}>Remove cue</Button>}
      </div>
    );
  }
  if (selection?.kind === 'pause') {
    const s = tl.slides[selection.slide];
    const p = s?.pauses[selection.pause];
    if (!p) return null;
    return (
      <div className="inspector">
        <h3>Pause</h3>
        <div className="row gap">
          <NumberField value={p.seconds} min={0.05} max={30} step={0.1} suffix="s"
            onCommit={(v) => v !== null && onEdit({ op: 'setPause', slide: s.index, pause: selection.pause, seconds: v })} />
          <Button small variant="danger" icon="trash" onClick={() => onEdit({ op: 'removePause', slide: s.index, pause: selection.pause })}>Remove</Button>
        </div>
      </div>
    );
  }
  return (
    <div className="inspector">
      <h3>Lesson</h3>
      <div className="grid2">
        <label>Voice<select value={state.voice ?? ''} onChange={(e) => onEdit({ op: 'setLessonAttr', name: 'voice', value: e.target.value || null })}>
          <option value="">Default (settings)</option>
          {voices.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
        <label>Speed<NumberField value={state.speed ? Number(state.speed) : null} placeholder="default" min={0.5} max={2} step={0.05} suffix="×"
          onCommit={(v) => onEdit({ op: 'setLessonAttr', name: 'speed', value: v })} /></label>
        <label>Transitions<select value={state.transition ?? 'none'} onChange={(e) => onEdit({ op: 'setLessonAttr', name: 'transition', value: e.target.value === 'none' ? null : e.target.value })}>
          {TRANSITIONS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</select></label>
        <label>Length<NumberField value={state.transitionDuration ? Number(state.transitionDuration) : null}
          placeholder={String(TRANSITIONS.find((t) => t.id === (state.transition ?? 'none'))?.duration || '—')} min={0.1} max={3} step={0.1} suffix="s"
          onCommit={(v) => onEdit({ op: 'setLessonAttr', name: 'transition-duration', value: v })} /></label>
      </div>
      <p className="hint">The lesson's transition plays between all slides; a slide can choose its own (click the slide's left edge in the timeline).
        Select a slide, cue, pause or animation in the timeline, or click an element in the preview.</p>
    </div>
  );
}

// --- check report ------------------------------------------------------------------------------
export function CheckPanel({ issues, layout, tl, onGo, onTerms }: {
  issues: Issue[]; layout: LayoutIssue[]; tl: Timeline | null; onGo: (slide: number | null, key: number | null) => void; onTerms?: () => void;
}) {
  const all: (Issue & { layout?: boolean })[] = [
    ...issues,
    ...layout.map((l) => ({
      level: 'warning' as const, slide: l.slide + 1, line: null, key: l.key, layout: true,
      message: l.kind === 'outside' ? `“${l.label}” reaches outside the ${tl ? `${tl.size[0]}×${tl.size[1]}` : ''} slide.` : `“${l.label}” is cut off (its content doesn't fit).`,
    })),
  ];
  const errors = all.filter((i) => i.level === 'error');
  if (!all.length) return <div className="check-ok"><Icon name="check" size={22} /> No problems found.</div>;
  return (
    <div className="issues">
      {errors.length > 0 && <p className="note note-error">{errors.length} error(s) must be fixed before rendering. Fix them in the HTML and upload it again, or edit the narration here.</p>}
      {all.sort((a, b) => (a.level === b.level ? (a.slide ?? 0) - (b.slide ?? 0) : a.level === 'error' ? -1 : 1)).map((i, k) => (
        <button type="button" key={k} className={`issue issue-${i.level}`} onClick={() => (i.kind === 'terms' && onTerms ? onTerms() : onGo(i.slide, i.key))}>
          <Icon name={i.level === 'error' ? 'error' : 'warn'} size={16} />
          <span className="issue-where">{i.slide ? `Slide ${i.slide}` : 'Lesson'}{i.line ? ` · line ${i.line}` : ''}</span>
          <span className="issue-msg">{i.message}</span>
        </button>
      ))}
    </div>
  );
}

// --- renders -----------------------------------------------------------------------------------
const FILE_LABELS: Record<string, string> = { video: 'MP4', srt: 'SRT', vtt: 'VTT', mp3: 'MP3', wav: 'WAV', thumbnail: 'PNG' };

export function RendersPanel({ id, job, canRender, version }: { id: string; job: Job | null; canRender: boolean; version: number }) {
  const [renders, setRenders] = useState<RenderInfo[] | null>(null);
  const [height, setHeight] = useState(1080);
  useEffect(() => { api.renders(id).then(setRenders).catch(() => setRenders([])); }, [id, version]);
  const start = async () => {
    try {
      await api.render(id, height);
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };
  const remove = async (r: RenderInfo) => {
    await api.deleteRender(id, r.id);
    setRenders((x) => x?.filter((y) => y.id !== r.id) ?? null);
  };
  return (
    <div className="renders">
      <div className="render-start">
        <select value={height} onChange={(e) => setHeight(Number(e.target.value))} aria-label="Resolution">
          <option value={720}>720p</option><option value={1080}>1080p</option><option value={2160}>4K</option>
        </select>
        <Button variant="primary" icon="film" disabled={!!job || !canRender} onClick={start}>Render video</Button>
      </div>
      {!canRender && <p className="hint">Fix the errors in the check report first.</p>}
      {job && (
        <div className="render-job">
          <div className="row"><strong>{job.status === 'queued' ? 'Waiting…' : job.message}</strong><div className="grow" />
            <span>{Math.round(job.progress * 100)}%{eta(job) ? ` · ${eta(job)} left` : ''}</span>
            <Button small variant="ghost" icon="close" aria-label="Cancel" onClick={() => api.cancelJob(job.id)} /></div>
          <Progress value={job.progress} />
          <p className="hint">Only slides that changed since the last render are rendered again.</p>
        </div>
      )}
      {renders === null ? <p className="muted">Loading…</p> : renders.length === 0 && !job ? <p className="hint">No videos yet.</p> : (
        renders.map((r) => (
          <div key={r.id} className="render-item">
            <video src={urls.renderFile(id, r.id, r.files.video)} poster={r.files.thumbnail ? urls.renderFile(id, r.id, r.files.thumbnail) : undefined} controls preload="none">
              {r.files.vtt && <track kind="subtitles" src={urls.renderFile(id, r.id, r.files.vtt)} srcLang="en" label="English" />}
            </video>
            <div className="render-meta">
              <strong>{r.height === 2160 ? '4K' : `${r.height}p`} · {fmtTime(r.duration)}</strong>
              <span className="muted">{timeAgo(r.created)} · {r.seconds.toFixed(0)} s{r.cached ? `, ${r.cached} slide(s) reused` : ''}</span>
            </div>
            <div className="render-files">
              {Object.entries(r.files).map(([kind, name]) => (
                <a key={kind} className="chip" href={urls.renderFile(id, r.id, name, true)} title={`${name} · ${fmtBytes(r.sizes?.[kind] ?? 0)}`}>
                  <Icon name="download" size={13} /> {FILE_LABELS[kind] ?? kind}
                </a>
              ))}
              <div className="grow" />
              <Button small variant="ghost" icon="trash" aria-label="Delete video" onClick={() => remove(r)} />
            </div>
          </div>
        ))
      )}
    </div>
  );
}

function eta(job: Job): string | null {
  if (!job.started || job.progress < 0.12) return null;
  const elapsed = Date.now() / 1000 - job.started;
  const left = (elapsed / job.progress) * (1 - job.progress);
  return left < 60 ? `${Math.max(1, Math.round(left))} s` : `${Math.round(left / 60)} min`;
}

// --- history -----------------------------------------------------------------------------------
export function HistoryPanel({ id, version, onRestore }: { id: string; version: number; onRestore: (vid: number) => void }) {
  const [h, setH] = useState<{ pos: number; entries: HistoryEntry[] } | null>(null);
  useEffect(() => { api.history(id).then(setH).catch(() => null); }, [id, version]);
  if (!h) return <p className="muted">Loading…</p>;
  return (
    <ol className="history">
      {[...h.entries].reverse().map((e) => {
        const idx = h.entries.indexOf(e);
        const current = idx === h.pos;
        return (
          <li key={e.id} className={`${current ? 'current' : ''}${idx > h.pos ? ' undone' : ''}`}>
            <span className={`hist-kind kind-${e.kind}`} />
            <div className="hist-text"><span>{e.label}</span><span className="muted">{timeAgo(e.time)}</span></div>
            {current ? <span className="tag">current</span> : (
              <Button small variant="ghost" onClick={() => onRestore(e.id)}>Restore</Button>
            )}
            <a className="btn btn-ghost btn-sm btn-icon" href={urls.historyVersion(id, e.id)} title="Download this version"><Icon name="download" size={15} /></a>
          </li>
        );
      })}
    </ol>
  );
}

// --- pronunciation -----------------------------------------------------------------------------
export function PronunciationDialog({ lessonId, word, voice, onClose }: {
  lessonId: string; word: string; voice: string; onClose: () => void;
}) {
  const clean = word.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '');
  const [value, setValue] = useState('');
  const [scope, setScope] = useState<'lesson' | 'all'>('lesson');
  const [existing, setExisting] = useState<{ lesson: Record<string, string>; all: Record<string, string> } | null>(null);
  useEffect(() => {
    Promise.all([api.lexicon(lessonId), api.lexicon()]).then(([l, a]) => {
      setExisting({ lesson: l.entries, all: a.entries });
      const hit = Object.entries(l.entries).find(([k]) => k.toLowerCase() === clean.toLowerCase())
        ?? Object.entries(a.entries).find(([k]) => k.toLowerCase() === clean.toLowerCase());
      if (hit) setValue(hit[1]);
      if (!Object.keys(l.entries).some((k) => k.toLowerCase() === clean.toLowerCase()) && Object.keys(a.entries).some((k) => k.toLowerCase() === clean.toLowerCase())) setScope('all');
    });
  }, [lessonId, clean]);
  const save = async (remove = false) => {
    if (!existing) return;
    const entries = { ...existing[scope] };
    for (const k of Object.keys(entries)) if (k.toLowerCase() === clean.toLowerCase()) delete entries[k];
    if (!remove) entries[clean] = value.trim();
    try {
      await api.saveLexicon(entries, scope === 'lesson' ? lessonId : undefined);
      toast(remove ? 'Pronunciation removed.' : `“${clean}” will be spoken as ${value.trim()}.`);
      onClose();
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };
  return (
    <Modal title={`Pronunciation of “${clean}”`} onClose={onClose}
      footer={<>
        <Button variant="ghost" onClick={() => save(true)}>Remove</Button>
        <div className="grow" />
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" disabled={!value.trim()} onClick={() => save()}>Save</Button>
      </>}>
      <label className="field">Say it as
        <input autoFocus value={value} onChange={(e) => setValue(e.target.value)} placeholder="sounds-like spelling, or /phonemes/"
          onKeyDown={(e) => { if (e.key === 'Enter' && value.trim()) save(); }} />
      </label>
      <div className="row gap">
        <Button icon="volume" onClick={() => playSample(clean, voice, undefined, lessonId)}>As it is now</Button>
        <Button icon="volume" disabled={!value.trim()} onClick={() => playSample(clean, voice, undefined, lessonId, { [clean]: value.trim() })}>With this pronunciation</Button>
      </div>
      <div className="radio-row">
        <label><input type="radio" checked={scope === 'lesson'} onChange={() => setScope('lesson')} /> This lesson</label>
        <label><input type="radio" checked={scope === 'all'} onChange={() => setScope('all')} /> All lessons</label>
      </div>
      <p className="hint">Examples: <code>sequel</code> for SQL, <code>gooey</code> for GUI, or Kokoro phonemes like <code>/kˈOkəɹO/</code>.</p>
    </Modal>
  );
}

// --- re-upload ---------------------------------------------------------------------------------
export function UploadDialog({ lessonId, upload, onClose, onApplied }: {
  lessonId: string; upload: UploadDiff; onClose: () => void; onApplied: (s: LessonState) => void;
}) {
  const [busy, setBusy] = useState(false);
  const d = upload.diff;
  const cancel = () => { api.discardUpload(lessonId, upload.token).catch(() => null); onClose(); };
  const apply = async () => {
    setBusy(true);
    try {
      onApplied(await api.applyUpload(lessonId, upload.token));
      toast('New version applied. Changed passages are being spoken again.');
      onClose();
    } catch (e) {
      toast((e as Error).message, 'error');
      setBusy(false);
    }
  };
  return (
    <Modal title="Upload new version" onClose={cancel} wide
      footer={<><div className="grow" /><Button onClick={cancel}>Cancel</Button><Button variant="primary" disabled={busy} onClick={apply}>Apply new version</Button></>}>
      <p>{d.before === d.after ? `${d.after} slides` : `${d.before} → ${d.after} slides`}{d.title ? ` · “${d.title}”` : ''}. Your current version stays in the history.</p>
      {d.slides.length === 0 && d.files.length === 0 && <p className="hint">Nothing changed.</p>}
      <div className="diff">
        {d.slides.map((s) => (
          <div key={s.number} className={`diff-slide diff-${s.change}`}>
            <div className="diff-head"><span className="tag">{s.change}</span> Slide {s.number}{s.title ? `: ${s.title}` : ''}
              {s.visual && <span className="muted"> · layout or content changed</span>}
              {s.cues && <span className="muted"> · cues {s.cues[0]} → {s.cues[1]}</span>}</div>
            {s.narration?.map((l, i) => <div key={i} className={`diff-line ${l[0] === '+' ? 'add' : 'del'}`}>{l}</div>)}
          </div>
        ))}
        {d.files.map((f) => <div key={f.path} className="diff-file"><span className="tag">{f.change}</span> {f.path}</div>)}
      </div>
    </Modal>
  );
}
