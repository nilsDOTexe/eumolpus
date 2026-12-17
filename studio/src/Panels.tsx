import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { api, urls } from './api';
import type { Clock } from './clock';
import { useClock } from './clock';
import { playSample, useVoices } from './Settings';
import type { Selection } from './Timeline';
import { dedentNarration, fmtTime, wordAt } from './timelineMath';
import type { AnimElement, EditCommand, HistoryEntry, Issue, Job, LayoutIssue, LessonState, RenderInfo, SlideTimeline, Term, Timeline, UploadDiff } from './types';
import { AMBIENT_MOTIONS, EFFECTS, MARK_STYLES, TRANSITIONS } from './types';
import { Button, ConfirmModal, Icon, Modal, NumberField, Progress, Seg, Spinner, fmtBytes, timeAgo, toast } from './ui';
import type { Processing } from './Editor';

// --- narration editor -------------------------------------------------------------------------
const TOKEN_RE = /<!--[\s\S]*?-->|\[[^\[\]]*\](?!\()/g;

function highlight(raw: string, now: [number, number] | null, termRe: RegExp | null = null): ReactNode[] {
  const out: ReactNode[] = [];
  let pos = 0;
  const pushPlain = (text: string, start: number) => {
    if (!text) return;
    if (!termRe) { out.push(text); return; }
    let p = 0;
    for (const m of text.matchAll(termRe)) {
      if (m.index! > p) out.push(text.slice(p, m.index));
      out.push(<span key={`t${start + m.index!}`} className="tok-term">{m[0]}</span>);
      p = m.index! + m[0].length;
    }
    if (p < text.length) out.push(text.slice(p));
  };
  const push = (text: string, start: number) => {
    if (!text) return;
    if (now && now[0] < start + text.length && now[1] > start) {
      const a = Math.max(0, now[0] - start);
      const b = Math.min(text.length, now[1] - start);
      pushPlain(text.slice(0, a), start);
      out.push(<mark key={`n${start}`} className="tok-now">{text.slice(a, b)}</mark>);
      pushPlain(text.slice(b), start + b);
    } else pushPlain(text, start);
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

export function NarrationPanel({ slide, clock, onEdit, processing, speaking = false, element, terms = [], onPronounce, draftValue, onDraftChange, otherDirtySlides = [], onJumpSlide }: {
  slide: SlideTimeline; clock: Clock; onEdit: (cmd: EditCommand) => Promise<boolean>;
  processing: Processing | null;
  speaking?: boolean;
  /** The element selected in the preview: offers [show], [mark] and [focus] for it. */
  element?: AnimElement | null;
  /** Flagged terms for this lesson, so unreviewed pronunciations on this slide show inline. */
  terms?: Term[];
  onPronounce?: (word: string) => void;
  /** Preserved unsaved draft for this slide (if the user navigated away and came back). */
  draftValue?: string;
  onDraftChange?: (slideIndex: number, text: string | null) => void;
  /** Indices of other slides that currently have unapplied narration edits. */
  otherDirtySlides?: number[];
  onJumpSlide?: (slideIndex: number) => void;
}) {
  const busy = processing !== null || speaking;
  const speakingHere = (!!processing?.speaking && (processing.slide === null || processing.slide === slide.index)) || (speaking && !processing);
  const shown = useMemo(() => dedentNarration(slide.narration), [slide.narration]);
  const [localDraft, setLocalDraft] = useState(draftValue ?? shown.text);
  const [error, setError] = useState<string | null>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const mirror = useRef<HTMLDivElement>(null);
  const draft = draftValue ?? localDraft;
  const dirty = draft !== shown.text;
  const nowWord = useClock(clock, (c) => (c.t >= slide.start && c.t < slide.start + slide.duration ? wordAt(slide, c.t) : null));

  useEffect(() => { setLocalDraft(draftValue ?? shown.text); setError(null); }, [slide.index, shown, draftValue]);

  const updateDraft = (next: string) => {
    setLocalDraft(next);
    onDraftChange?.(slide.index, next === shown.text ? null : next);
  };

  const slideTerms = useMemo(
    () => terms.filter((t) => !t.entry && t.slides.includes(slide.number)),
    [terms, slide.number],
  );
  const termRe = useMemo(() => {
    if (!slideTerms.length) return null;
    const alt = slideTerms.map((t) => t.text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).sort((a, b) => b.length - a.length).join('|');
    return new RegExp(`(?<![\\w])(${alt})(?![\\w])`, 'g');
  }, [slideTerms]);

  const now: [number, number] | null = !dirty && nowWord !== null
    ? [shown.toText(slide.words[nowWord].src), shown.toText(slide.words[nowWord].srcEnd)] : null;
  const nodes = useMemo(() => highlight(draft, now, termRe), [draft, now?.[0], now?.[1], termRe]); // eslint-disable-line react-hooks/exhaustive-deps
  const { words, wpm } = useMemo(() => {
    const said = slide.words.filter((w) => !w.p);
    if (said.length < 3) return { words: said.length, wpm: null as number | null };
    const span = said[said.length - 1].end - said[0].start;
    return { words: said.length, wpm: span > 0.5 ? Math.round((said.length / span) * 60) : null };
  }, [slide.words]);
  // Grow with the text (up to a limit, then scroll), so short narrations don't leave an empty box.
  useLayoutEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = '0px';
    el.style.height = `${el.scrollHeight + 2}px`;
  }, [draft]);

  const apply = async () => {
    setError(null);
    const ok = await onEdit({ op: 'setNarration', slide: slide.index, text: shown.toRaw(draft) });
    if (ok) onDraftChange?.(slide.index, null);
    else setError('Not applied: see the message above.');
  };
  const revert = () => {
    setLocalDraft(shown.text);
    onDraftChange?.(slide.index, null);
  };
  const insert = (token: string) => {
    const el = area.current;
    if (!el) return;
    const a = el.selectionStart, b = el.selectionEnd;
    const before = draft.slice(0, a);
    const sep = before && !/\s$/.test(before) ? ' ' : '';
    const next = before + sep + token + ' ' + draft.slice(b);
    updateDraft(next);
    requestAnimationFrame(() => { el.focus(); el.selectionStart = el.selectionEnd = a + sep.length + token.length + 1; });
  };
  const target = element?.id ?? null;

  return (
    <div className="group narration">
      <div className="group-head">
        <h3>Narration</h3><span className="slide-tag">Slide {slide.number}</span>
        <span className="muted">{words} words · {slide.duration.toFixed(1)} s</span>
        {wpm !== null && (
          <span className={`pace-pill${wpm > 185 ? ' fast' : wpm < 110 ? ' slow' : ''}`}
            title={wpm > 185 ? 'Speaking pace is fast (>185 wpm); consider adding pauses or lowering speed.' : wpm < 110 ? 'Speaking pace is slow (<110 wpm).' : 'Comfortable training video pace (130–170 wpm).'}>
            {wpm} wpm
          </span>
        )}
      </div>
      {otherDirtySlides.length > 0 && onJumpSlide && (
        <div className="draft-notice">
          <span>Unsaved edits on:</span>
          {otherDirtySlides.map((idx) => (
            <button key={idx} type="button" className="draft-jump" onClick={() => onJumpSlide(idx)}>Slide {idx + 1}</button>
          ))}
        </div>
      )}
      {slide.error && <div className="note note-error"><Icon name="error" size={15} /> {slide.error}</div>}
      {!slide.hasNarration && !dirty && <p className="hint">This slide has no narration yet. Type it here; it is added to the HTML as <code>&lt;aside data-narration&gt;</code>.</p>}
      <div className={`code-edit${speakingHere ? ' is-processing' : ''}`}>
        <div className="code-mirror" ref={mirror} aria-hidden="true">{nodes}</div>
        <textarea ref={area} value={draft} spellCheck aria-busy={busy} aria-label={`Narration of slide ${slide.number}`}
          onChange={(e) => updateDraft(e.target.value)}
          onScroll={(e) => { if (mirror.current) mirror.current.scrollTop = e.currentTarget.scrollTop; }}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); if (dirty && !busy) apply(); }
            if (e.key === 'Escape') revert();
          }} />
      </div>
      <div className="inserts" aria-label="Insert at the cursor">
        <button type="button" className="ins" title="Next step of the slide: [click]" onClick={() => insert('[click]')}><span className="sw" style={{ background: 'var(--sky)' }} />Click</button>
        <button type="button" className="ins" title="Half a second of silence: [pause 0.5]" onClick={() => insert('[pause 0.5]')}><span className="sw" style={{ background: 'var(--amber)' }} />0.5s</button>
        <button type="button" className="ins" title="One second of silence: [pause 1]" onClick={() => insert('[pause 1]')}><span className="sw" style={{ background: 'var(--amber)' }} />Pause 1s</button>
        {element && (target ? (
          <>
            <span className="lab">#{target}</span>
            <button type="button" className="ins" title={`Show it here: [show ${target}]`} onClick={() => insert(`[show ${target}]`)}><span className="sw" style={{ background: 'var(--teal)' }} />Show</button>
            <button type="button" className="ins" title={`Hide it here: [hide ${target}]`} onClick={() => insert(`[hide ${target}]`)}><span className="sw" style={{ background: 'var(--teal)' }} />Hide</button>
            <button type="button" className="ins" title={`Mark it here: [mark ${target}]`} onClick={() => insert(`[mark ${target}]`)}><span className="sw" style={{ background: 'var(--red)' }} />Mark</button>
            <button type="button" className="ins" title={`Zoom to it here: [focus ${target}]`} onClick={() => insert(`[focus ${target}]`)}><span className="sw" style={{ background: 'var(--violet)' }} />Focus</button>
          </>
        ) : <span className="lab" title="Give the element an id in the HTML to show, mark or zoom to it from the narration">no id</span>)}
        {slide.focus.length > 0 && <button type="button" className="ins" title="Zoom camera back out: [unfocus]" onClick={() => insert('[unfocus]')}><span className="sw" style={{ background: 'var(--violet)' }} />Unfocus</button>}
        {(slide.marks ?? []).length > 0 && <button type="button" className="ins" title="Clear marks: [unmark]" onClick={() => insert('[unmark]')}><span className="sw" style={{ background: 'var(--red)' }} />Unmark</button>}
      </div>
      {slideTerms.length > 0 && onPronounce && (
        <div className="inline-terms" aria-label="Pronunciation hints on this slide">
          <span className="muted">Check pronunciation:</span>
          {slideTerms.slice(0, 8).map((t) => (
            <button key={t.text} type="button" className="term-chip" title={`Kokoro currently says “${t.text}” as ${t.said ?? 'default'}. Click to set pronunciation.`}
              onClick={() => onPronounce(t.text)}>
              {t.text}
            </button>
          ))}
        </div>
      )}
      {error && <p className="note note-error">{error}</p>}
      <div className={`apply-row${dirty ? ' dirty' : ''}`}>
        <Icon name={dirty ? 'pen' : 'checkCircle'} size={14} />
        <span>{busy ? 'Updating narration in the background…' : dirty
          ? 'Changed · applying speaks the changed passages again' : 'In sync with the timeline'}</span>
        {dirty && <Button small variant="ghost" disabled={busy} onClick={revert}>Revert</Button>}
        <Button small variant="primary" disabled={!dirty || busy} onClick={apply}>{speakingHere ? 'Speaking…' : <>Apply <span className="kbd">Ctrl ↵</span></>}</Button>
      </div>
    </div>
  );
}

// --- inspector ---------------------------------------------------------------------------------
/** Settings of the selection. With `lessonDefaults`, a slide's settings plus the lesson-wide ones (folded). */
type SettingCmd = Extract<EditCommand, { op: 'setSlideAttr' | 'setLessonAttr' }>;

/** Voice and speed. Changes wait for Apply: trying a voice and a speed costs one narration, not one each.
 *  Listen plays the choice that is not applied yet. */
function SpeechFields({ kind, voice, speed, voices, busy, listenText, lessonVoice, onApply }: {
  kind: 'slide' | 'lesson'; voice: string; speed: number | null; voices: { id: string; name: string }[]; busy: boolean;
  listenText: string; lessonVoice?: string | null;
  /** The changed settings, as edit commands; resolves true once applied. */
  onApply: (changes: { voice?: string; speed?: number | null }) => Promise<boolean>;
}) {
  const [dv, setDv] = useState<string | null>(null); // null: voice unchanged
  const [ds, setDs] = useState<number | null | undefined>(undefined); // undefined: speed unchanged
  const shownVoice = dv ?? voice;
  const shownSpeed = ds !== undefined ? ds : speed;
  const voiceChanged = dv !== null && dv !== voice;
  const speedChanged = ds !== undefined && ds !== speed;
  const dirty = voiceChanged || speedChanged;
  const revert = () => { setDv(null); setDs(undefined); };
  const apply = async () => {
    if (await onApply({ ...(voiceChanged ? { voice: dv! } : {}), ...(speedChanged ? { speed: ds } : {}) })) revert();
  };
  const listen = () => playSample(listenText, shownVoice || undefined, shownSpeed ?? undefined);
  const what = voiceChanged && speedChanged ? 'Voice and speed' : voiceChanged ? 'Voice' : 'Speed';
  return (
    <>
      <label className="field wide"><span className="field-label">Voice {kind === 'slide' && (shownVoice === lessonVoice || !lessonVoice) ? <span>lesson voice</span> : null}</span>
        <div className="voice-row">
          <select value={shownVoice} disabled={busy} onChange={(e) => setDv(e.target.value)}>
            {kind === 'lesson' && <option value="">Default (Settings)</option>}
            {voices.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select>
          <Button icon="volume" tip={dirty ? 'Listen to the new choice' : 'Listen'} className="tip-left" onClick={listen} />
        </div>
      </label>
      <div className="field wide">Speed
        <div className="speed-row">
          {kind === 'slide' && <Seg value={shownSpeed !== null && [0.9, 1, 1.1, 1.2].includes(shownSpeed) ? shownSpeed : null} label="Speed"
            options={[0.9, 1, 1.1, 1.2].map((v) => ({ value: v, label: `${v.toFixed(1)}×`, disabled: busy }))}
            onChange={(v) => setDs(v)} />}
          <NumberField value={shownSpeed} placeholder={kind === 'lesson' ? 'default' : undefined} min={0.5} max={2} step={0.05} suffix="×"
            disabled={busy} onCommit={(v) => setDs(kind === 'slide' && v === null ? speed : v)} />
        </div>
      </div>
      {dirty && (
        <div className="apply-row dirty">
          <Icon name="pen" size={14} />
          <span>{busy ? 'Waiting for the narration to update…' : `${what} not applied yet. Listen first, then apply: Kokoro speaks the ${kind === 'slide' ? 'slide' : 'lesson'} once.`}</span>
          <Button small variant="ghost" disabled={busy} onClick={revert}>Revert</Button>
          <Button small variant="primary" disabled={busy} onClick={apply}>Apply</Button>
        </div>
      )}
    </>
  );
}

function batch(cmds: SettingCmd[]): EditCommand {
  return cmds.length === 1 ? cmds[0] : { op: 'batch', commands: cmds };
}

export function Inspector({ tl, state, selection, onEdit, onSelect, lessonDefaults, busy = false, clock }: {
  tl: Timeline; state: LessonState; selection: Selection; onEdit: (cmd: EditCommand) => Promise<boolean>; onSelect: (s: Selection) => void;
  lessonDefaults?: boolean;
  /** A change is being processed: voice and speed wait, so two changes never run at once. */
  busy?: boolean;
  clock?: Clock;
}) {
  const voices = useVoices();
  const [defaultsOpen, setDefaultsOpen] = useState(false);
  const voiceName = (id: string | null) => voices.find((v) => v.id === id)?.name ?? id ?? 'Default';
  if (selection?.kind === 'element') {
    const s = tl.slides[selection.slide];
    const el = s?.elements.find((e) => e.key === selection.key);
    if (!s) return null;
    if (!el) {
      const amb = (s.ambient ?? []).find((a) => a.key === selection.key)?.kind ?? '';
      return (
        <div className="group group-selection">
          <div className="group-head"><h3>Element</h3><span className="muted">not animated</span><div className="grow" />
            <Button small variant="ghost" icon="close" tip="Deselect" className="tip-left" onClick={() => onSelect(null)} /></div>
          <p className="hint" style={{ margin: '0 0 10px' }}>Double-click text in the preview to edit it inline, or click a word in the timeline and choose <b>Show it here</b> / <b>Zoom to it here</b>.</p>
          <div className="fields">
            <label className="field wide">Ambient motion
              <select value={amb} onChange={(e) => onEdit({ op: 'setElementAttr', key: selection.key, name: 'ambient', value: e.target.value || null })}>
                {AMBIENT_MOTIONS.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
              </select>
            </label>
          </div>
        </div>
      );
    }
    const enter = el.events.find((e) => e.type === 'enter');
    const exit = el.events.find((e) => e.type === 'exit');
    const steps = s.cues.filter((c) => c.kind === 'click').length;
    const mark = (s.marks ?? []).find((m) => m.key === el.key);
    const amb = (s.ambient ?? []).find((a) => a.key === el.key)?.kind ?? '';
    return (
      <div className="group group-selection">
        <div className="group-head"><h3>{el.label}</h3><span className="muted">&lt;{el.tag}{el.id ? ` #${el.id}` : ''}&gt;</span><div className="grow" />
          {clock && enter && (
            <Button small variant="ghost" icon="play" tip="Preview entrance" className="tip-left"
              onClick={() => clock.playSegment(Math.max(s.start, enter.start - 0.35), Math.min(s.start + s.duration, enter.start + (enter.span ?? enter.duration) + 0.7))} />
          )}
          <Button small variant="ghost" icon="close" tip="Deselect · Esc" className="tip-left" onClick={() => onSelect(null)} /></div>
        <div className="fields">
          <label className="field">Enters<select value={el.enter} onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'enter', value: e.target.value })}>
            {EFFECTS.map((f) => <option key={f}>{f}</option>)}</select></label>
          <div className="field">at<span className="value">{el.step ? `step ${el.step}` : enter?.cue != null ? '[show] cue' : enter ? 'slide start' : '—'}</span></div>
          <label className="field">Duration<NumberField value={enter?.duration ?? null} min={0} max={60} step={0.05} suffix="s"
            onCommit={(v) => onEdit({ op: 'setElementAttr', key: el.key, name: 'duration', value: v })} /></label>
          <label className="field">Delay<NumberField value={enter?.delay ?? 0} min={0} max={60} step={0.05} suffix="s"
            onCommit={(v) => onEdit({ op: 'setElementAttr', key: el.key, name: 'delay', value: v || null })} /></label>
          <label className="field">Leaves<select value={el.exit} onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'exit', value: e.target.value })}>
            {EFFECTS.map((f) => <option key={f}>{f}</option>)}</select></label>
          <label className="field">at<select value={exit && exit.cue != null && s.cues[exit.cue].kind === 'click' ? String(s.cues.slice(0, exit.cue + 1).filter((c) => c.kind === 'click').length) : ''}
            onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'out', value: e.target.value || null })}>
            <option value="">{exit ? '[hide] cue' : 'never'}</option>
            {Array.from({ length: steps }, (_, i) => i + 1).filter((n) => !el.step || n > el.step).map((n) => <option key={n} value={n}>step {n}</option>)}
          </select></label>
          {mark && (
            <label className="field">Mark<select value={mark.style}
              onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'mark', value: e.target.value })}>
              {MARK_STYLES.map((m) => <option key={m}>{m}</option>)}</select></label>
          )}
          <label className="field wide">Ambient motion
            <select value={amb} onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'ambient', value: e.target.value || null })}>
              {AMBIENT_MOTIONS.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
            </select>
          </label>
        </div>
      </div>
    );
  }
  if (selection?.kind === 'slide') {
    const s = tl.slides[selection.slide];
    if (!s) return null;
    const voiceOverride = !!(state.voice && s.voice !== state.voice);
    const speedOverride = state.speed ? Math.abs(s.speed - Number(state.speed)) > 0.001 : Math.abs(s.speed - 1) > 0.001;
    const transOverride = s.index > 0 && s.transition?.effect !== undefined && s.transition.effect !== (state.transition ?? 'none');
    const overrides = [voiceOverride, transOverride].filter(Boolean).length;
    const resetOverrides = () => {
      const cmds: SettingCmd[] = [];
      if (voiceOverride) cmds.push({ op: 'setSlideAttr', slide: s.index, name: 'voice', value: null });
      if (speedOverride) cmds.push({ op: 'setSlideAttr', slide: s.index, name: 'speed', value: null });
      if (transOverride) cmds.push({ op: 'setSlideAttr', slide: s.index, name: 'transition', value: null });
      if (cmds.length) void onEdit(batch(cmds));
    };
    return (
      <>
        <div className="group">
          <div className="group-head"><h3>Slide {s.number}</h3><span className="muted">{fmtTime(s.start, true)} – {fmtTime(s.start + s.duration, true)}</span>
            {!lessonDefaults && <><div className="grow" /><Button small variant="ghost" icon="close" tip="Deselect" className="tip-left" onClick={() => onSelect(null)} /></>}
            {lessonDefaults && overrides > 0 && (
              <>
                <div className="grow" />
                <span className="pill">{overrides} own setting{overrides > 1 ? 's' : ''}</span>
                <Button small variant="ghost" icon="rotateCcw" tip="Reset slide overrides to lesson defaults" className="tip-left" disabled={busy} onClick={resetOverrides} />
              </>
            )}
          </div>
          <div className="fields">
            <SpeechFields key={`slide-${s.index}`} kind="slide" voice={s.voice} speed={s.speed} voices={voices} busy={busy}
              lessonVoice={state.voice} listenText={s.title || 'This is how this slide sounds.'}
              onApply={(c) => onEdit(batch([
                ...(c.voice !== undefined ? [{ op: 'setSlideAttr', slide: s.index, name: 'voice', value: c.voice === state.voice ? null : c.voice } as SettingCmd] : []),
                ...(c.speed !== undefined ? [{ op: 'setSlideAttr', slide: s.index, name: 'speed', value: c.speed } as SettingCmd] : []),
              ]))} />
            {s.index > 0 && <>
              <label className="field">Transition in<select value={s.transition?.effect ?? 'none'}
                onChange={(e) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'transition', value: e.target.value === (state.transition ?? 'none') ? null : e.target.value })}>
                {TRANSITIONS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</select></label>
              <label className="field">Length<NumberField value={s.transition?.duration ?? null} placeholder="—" min={0.1} max={3} step={0.1} suffix="s"
                onCommit={(v) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'transition-duration', value: v })} /></label>
            </>}
            <label className="field">Silence before<NumberField value={s.leadIn} min={0} max={30} step={0.1} suffix="s"
              onCommit={(v) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'lead-in', value: v })} /></label>
            <label className="field">Silence after<NumberField value={s.tail} min={0} max={30} step={0.1} suffix="s"
              onCommit={(v) => onEdit({ op: 'setSlideAttr', slide: s.index, name: 'tail', value: v })} /></label>
          </div>
        </div>
        {lessonDefaults && (
          <div className="group">
            <button type="button" className={`group-head fold${defaultsOpen ? ' open' : ''}`} aria-expanded={defaultsOpen} onClick={() => setDefaultsOpen(!defaultsOpen)}>
              <h3>Lesson defaults</h3><div className="grow" /><Icon name="down" size={15} />
            </button>
            {!defaultsOpen ? (
              <div className="defaults" style={{ marginTop: 10 }}>
                <span>{state.voice ? voiceName(state.voice) : 'Default voice'}</span>
                <span>{state.speed ? `${Number(state.speed)}×` : '1.0×'}</span>
                <span>{TRANSITIONS.find((t) => t.id === (state.transition ?? 'none'))?.label ?? state.transition}{state.transitionDuration ? ` ${Number(state.transitionDuration)} s` : ''}</span>
              </div>
            ) : (
              <>
                <div className="fields">
                  <SpeechFields key="lesson" kind="lesson" voice={state.voice ?? ''} speed={state.speed ? Number(state.speed) : null} voices={voices}
                    busy={busy} listenText={tl.slides[0]?.title || 'This is how the lesson sounds.'}
                    onApply={(c) => onEdit(batch([
                      ...(c.voice !== undefined ? [{ op: 'setLessonAttr', name: 'voice', value: c.voice || null } as SettingCmd] : []),
                      ...(c.speed !== undefined ? [{ op: 'setLessonAttr', name: 'speed', value: c.speed } as SettingCmd] : []),
                    ]))} />
                  <label className="field">Transitions<select value={state.transition ?? 'none'} onChange={(e) => onEdit({ op: 'setLessonAttr', name: 'transition', value: e.target.value === 'none' ? null : e.target.value })}>
                    {TRANSITIONS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</select></label>
                  <label className="field">Length<NumberField value={state.transitionDuration ? Number(state.transitionDuration) : null}
                    placeholder={String(TRANSITIONS.find((t) => t.id === (state.transition ?? 'none'))?.duration || '—')} min={0.1} max={3} step={0.1} suffix="s"
                    onCommit={(v) => onEdit({ op: 'setLessonAttr', name: 'transition-duration', value: v })} /></label>
                </div>
                <p className="hint">Used by every slide that doesn't set its own.</p>
              </>
            )}
          </div>
        )}
      </>
    );
  }
  if (selection?.kind === 'cue') {
    const s = tl.slides[selection.slide];
    const c = s?.cues[selection.cue];
    if (!c) return null;
    return (
      <div className="group group-selection">
        <div className="group-head"><h3>Cue</h3><span className="muted">[{c.kind}{c.target ? ` ${c.target}` : ''}]</span><div className="grow" />
          {clock && (
            <Button small variant="ghost" icon="play" tip="Preview around cue" className="tip-left"
              onClick={() => clock.playSegment(Math.max(s.start, c.time - 0.5), Math.min(s.start + s.duration, c.time + 1.5))} />
          )}
          <Button small variant="ghost" icon="close" tip="Deselect · Esc" className="tip-left" onClick={() => onSelect(null)} /></div>
        <p className="hint" style={{ marginTop: 0 }}>Fires {c.word !== null ? <>before “{s.words[c.word].text}”</> : 'at the end of the narration'} at {fmtTime(c.time, true)}.
          Drag it in the timeline onto another word, or shift it in seconds.</p>
        <div className="fields">
          <label className="field">Shift<NumberField value={c.offset} min={-10} max={10} step={0.05} suffix="s"
            onCommit={(v) => onEdit({ op: 'setCueOffset', slide: s.index, cue: selection.cue, offset: v ?? 0 })} /></label>
          {c.target && <div className="field">Element<Button small onClick={() => {
            const el = s.elements.find((e) => e.id === c.target) ?? s.focus.find((f) => f.target === c.target);
            if (el) onSelect({ kind: 'element', slide: s.index, key: el.key });
          }}>#{c.target}</Button></div>}
        </div>
        {c.kind !== 'click' && <div style={{ marginTop: 12 }}><Button small variant="danger" icon="trash" onClick={() => onEdit({ op: 'removeCue', slide: s.index, cue: selection.cue })}>Remove cue</Button></div>}
      </div>
    );
  }
  if (selection?.kind === 'pause') {
    const s = tl.slides[selection.slide];
    const p = s?.pauses[selection.pause];
    if (!p) return null;
    return (
      <div className="group group-selection">
        <div className="group-head"><h3>Pause</h3><span className="muted">slide {s.number}</span><div className="grow" />
          {clock && (
            <Button small variant="ghost" icon="play" tip="Listen across pause" className="tip-left"
              onClick={() => clock.playSegment(Math.max(s.start, p.start - 0.6), Math.min(s.start + s.duration, p.end + 0.8))} />
          )}
          <Button small variant="ghost" icon="close" tip="Deselect · Esc" className="tip-left" onClick={() => onSelect(null)} /></div>
        <div className="row gap">
          <NumberField value={p.seconds} min={0.05} max={30} step={0.1} suffix="s"
            onCommit={(v) => v !== null && onEdit({ op: 'setPause', slide: s.index, pause: selection.pause, seconds: v })} />
          <Button small variant="danger" icon="trash" onClick={() => onEdit({ op: 'removePause', slide: s.index, pause: selection.pause })}>Remove</Button>
        </div>
      </div>
    );
  }
  return null;
}

// --- check report ------------------------------------------------------------------------------
export function layoutMessage(l: LayoutIssue, tl: Timeline | null): string {
  switch (l.kind) {
    case 'outside': return `“${l.label}” reaches outside the ${tl ? `${tl.size[0]}×${tl.size[1]}` : ''} slide.`;
    case 'clipped': return `“${l.label}” is cut off (its content doesn't fit).`;
    case 'small': return `“${l.label}” is small text (${l.size} px): hard to read in a video. Use at least 24 px, body text 30.`;
    default: return `“${l.label}” is very close to the slide edge: leave at least 40 px, better 100.`;
  }
}

/** The slide's narration with an issue's fix applied, or null if the narration changed since the check. */
export function fixedNarration(tl: Timeline | null, i: Issue): { slide: number; text: string } | null {
  const s = i.fix && i.slide ? tl?.slides[i.slide - 1] : undefined;
  if (!s || !i.fix || i.fix.end > s.narration.length) return null;
  return { slide: s.index, text: s.narration.slice(0, i.fix.start) + i.fix.text + s.narration.slice(i.fix.end) };
}

/** Apply all non-overlapping safe fixes per slide, returning the rewritten narration per slide index. */
export function applyAllFixes(tl: Timeline | null, issues: Issue[]): { slide: number; text: string }[] {
  if (!tl) return [];
  const bySlide = new Map<number, { start: number; end: number; text: string }[]>();
  for (const i of issues) {
    if (!i.fix || !i.slide) continue;
    const s = tl.slides[i.slide - 1];
    if (!s || i.fix.end > s.narration.length) continue;
    const list = bySlide.get(s.index) ?? [];
    list.push(i.fix);
    bySlide.set(s.index, list);
  }
  const out: { slide: number; text: string }[] = [];
  for (const [slideIdx, fixes] of bySlide) {
    const s = tl.slides[slideIdx];
    const accepted: { start: number; end: number; text: string }[] = [];
    let lastEnd = -1;
    for (const f of [...fixes].sort((a, b) => a.start - b.start)) {
      if (f.start < lastEnd) continue; // skip overlapping fixes safely
      accepted.push(f);
      lastEnd = f.end;
    }
    let text = s.narration;
    for (const f of accepted.reverse()) {
      text = text.slice(0, f.start) + f.text + text.slice(f.end);
    }
    if (text !== s.narration) out.push({ slide: slideIdx, text });
  }
  return out;
}

export function CheckPanel({ issues, layout, tl, onGo, onTerms, onFix, onFixAll }: {
  issues: Issue[]; layout: LayoutIssue[]; tl: Timeline | null; onGo: (slide: number | null, key: number | null) => void; onTerms?: () => void;
  onFix?: (slide: number, text: string) => void;
  onFixAll?: (rewrites: { slide: number; text: string }[]) => void;
}) {
  const all: (Issue & { layout?: boolean })[] = [
    ...issues,
    ...layout.map((l) => ({
      level: 'warning' as const, slide: l.slide + 1, line: null, key: l.key, layout: true,
      message: layoutMessage(l, tl),
    })),
  ];
  const errors = all.filter((i) => i.level === 'error').length;
  const warnings = all.length - errors;
  const fixableCount = onFix ? all.filter((i) => fixedNarration(tl, i) !== null).length : 0;
  const sorted = all.sort((a, b) => (a.level === b.level ? (a.slide ?? 0) - (b.slide ?? 0) : a.level === 'error' ? -1 : 1));
  return (
    <>
      {tl && <div className="pane-head"><h2>Check</h2></div>}
      {tl && <p className="pane-sub">Runs on every change. Warnings don't block the video; errors do.</p>}
      {all.length === 0 ? (
        <div className="check-ok"><Icon name="checkCircle" size={20} /> No problems found. Ready to render.</div>
      ) : (
        <>
          <div className={`summary ${errors ? 'bad' : 'warn'}`}>
            <span className="ring">{errors || warnings}</span>
            <div className="grow">
              <b>{errors ? `${errors} error${errors > 1 ? 's' : ''} to fix` : `${warnings} warning${warnings > 1 ? 's' : ''} · ready to render`}</b>
              <span>{errors ? 'Fix them in the HTML and upload it again, or edit the narration here.' : 'Worth a look; the video can be made anyway.'}</span>
            </div>
            {fixableCount > 1 && onFixAll && (
              <Button small variant="primary" onClick={() => onFixAll(applyAllFixes(tl, issues))}>Fix all ({fixableCount})</Button>
            )}
          </div>
          <div className="issues">
            {sorted.map((i, k) => {
              const fixed = onFix ? fixedNarration(tl, i) : null;
              return (
                <div key={k} className="issue-row">
                  <button type="button" className={`issue issue-${i.level}`} onClick={() => (i.kind === 'terms' && onTerms ? onTerms() : onGo(i.slide, i.key))}>
                    <Icon name={i.level === 'error' ? 'error' : 'warn'} size={16} />
                    <span className="issue-where">{i.slide ? `Slide ${i.slide}` : 'Lesson'}{i.line ? ` · line ${i.line}` : ''}</span>
                    <span className="issue-go">{i.kind === 'terms' ? 'Words' : 'Show'} <Icon name="arrow" size={12} /></span>
                    <span className="issue-msg">{i.message}</span>
                  </button>
                  {fixed && i.fix && onFix && (
                    <button type="button" className="btn issue-fix" title={`Write “${i.fix.text}” in the narration`}
                      onClick={() => onFix(fixed.slide, fixed.text)}>Fix: “{i.fix.text}”</button>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}
    </>
  );
}

// --- renders -----------------------------------------------------------------------------------
const FILE_LABELS: Record<string, string> = { video: 'MP4', srt: 'SRT', vtt: 'VTT', mp3: 'MP3', wav: 'WAV', thumbnail: 'PNG' };

export function RendersPanel({ id, job, canRender, version, updated, defaultFps = 30, onGoCheck }: {
  id: string; job: Job | null; canRender: boolean; version: number; updated: number; defaultFps?: number; onGoCheck?: () => void;
}) {
  const [renders, setRenders] = useState<RenderInfo[] | null>(null);
  const [height, setHeight] = useState(1080);
  const [fps, setFps] = useState<30 | 60>(defaultFps === 60 ? 60 : 30);
  const [quality, setQuality] = useState<'standard' | 'high'>('standard');
  const [subtitles, setSubtitles] = useState<'written' | 'spoken'>('written');
  const [playing, setPlaying] = useState<string | null>(null);
  const [confirmRemove, setConfirmRemove] = useState<RenderInfo | null>(null);
  useEffect(() => { api.renders(id).then(setRenders).catch(() => setRenders([])); }, [id, version]);
  const stopping = job?.message === 'Cancelling…';
  const start = async () => {
    try {
      await api.render(id, height, subtitles, fps, quality);
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };
  const remove = async (r: RenderInfo) => {
    setConfirmRemove(null);
    await api.deleteRender(id, r.id);
    setRenders((x) => x?.filter((y) => y.id !== r.id) ?? null);
    toast('Video deleted.');
  };
  return (
    <>
      <div className="pane-head"><h2>Videos</h2></div>
      <p className="pane-sub">Rendered on this computer with lossless PNG frames. You can keep editing meanwhile.</p>
      {!canRender && (
        <div className="note note-error" style={{ marginBottom: 12, alignItems: 'center' }}>
          <Icon name="error" size={16} />
          <span className="grow">Fix blocking errors before rendering.</span>
          {onGoCheck && <Button small onClick={onGoCheck}>Open Check</Button>}
        </div>
      )}
      <div className="render-box">
        <div className="field">Resolution
          <Seg value={height} onChange={setHeight} label="Resolution" options={[{ value: 720, label: '720p' }, { value: 1080, label: '1080p' }, { value: 2160, label: '4K' }]} />
        </div>
        <div className="field">Frame rate
          <Seg value={fps} onChange={setFps} label="Frame rate" options={[{ value: 30 as const, label: '30 fps' }, { value: 60 as const, label: '60 fps' }]} />
        </div>
        <div className="field">Quality
          <Seg value={quality} onChange={setQuality} label="Quality" options={[{ value: 'standard' as const, label: 'Standard' }, { value: 'high' as const, label: 'High' }]} />
        </div>
        <div className="field">Subtitles
          <Seg value={subtitles} onChange={setSubtitles} label="Subtitles" options={[{ value: 'written', label: 'As written' }, { value: 'spoken', label: 'As spoken' }]} />
        </div>
        <Button variant="primary" icon="film" disabled={!!job || !canRender} onClick={start} style={{ height: 36 }}>Render video</Button>
        <p className="hint" style={{ margin: 0 }}>{canRender ? `MP4 (${fps} fps, ${quality}) with .srt and .vtt subtitles ${subtitles === 'spoken' ? '("one third", "x squared")' : '("1/3", "x²")'}. Only slides that changed since the last video are rendered again.` : 'Fix the errors in Check first.'}</p>
      </div>
      {job && (
        <div className={`render-job${stopping ? ' stopping' : ''}`} role="status">
          <div className="row gap-s"><Spinner size={14} /><strong>{job.status === 'queued' ? 'Waiting…' : job.message}</strong><div className="grow" />
            {!stopping && <span className="mono">{Math.round(job.progress * 100)}%{eta(job) ? ` · ${eta(job)} left` : ''}</span>}
            <Button small variant="ghost" icon="close" tip={stopping ? 'Cancelling…' : 'Cancel'} className="tip-left" disabled={stopping}
              onClick={() => api.cancelJob(job.id).catch((e) => toast((e as Error).message, 'error'))} /></div>
          <Progress value={job.progress} />
        </div>
      )}
      {renders === null ? <p className="muted">Loading…</p> : renders.length === 0 && !job ? <p className="hint">No videos yet.</p> : (
        <div className="renders-list">
          {renders.map((r, k) => (
            <div key={r.id} className="render-item">
              {playing === r.id ? (
                <video src={urls.renderFile(id, r.id, r.files.video)} controls autoPlay>
                  {r.files.vtt && <track kind="subtitles" src={urls.renderFile(id, r.id, r.files.vtt)} srcLang="en" label="English" default />}
                </video>
              ) : (
                <div className="thumb" role="button" tabIndex={0} aria-label="Play" onClick={() => setPlaying(r.id)} onKeyDown={(e) => { if (e.key === 'Enter') setPlaying(r.id); }}>
                  {r.files.thumbnail && <img src={urls.renderFile(id, r.id, r.files.thumbnail)} alt="" loading="lazy" />}
                  <span className="play-badge"><span><Icon name="play" size={13} /></span></span>
                </div>
              )}
              <div className="render-meta" style={playing === r.id ? { gridColumn: '1 / -1' } : undefined}>
                <b>{new Date(r.created * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}</b>
                <span>{r.height === 2160 ? '4K' : `${r.height}p`}{r.fps === 60 ? ' · 60 fps' : ''}{r.quality === 'high' ? ' · High' : ''}{r.subtitles === 'spoken' ? ' · spoken subtitles' : ''} · {fmtTime(r.duration)} · {fmtBytes(r.sizes?.video ?? 0)}</span>
                <span>Rendered in {r.seconds.toFixed(0)} s{r.cached ? ` · ${r.cached} slide${r.cached > 1 ? 's' : ''} reused` : ''}</span>
                {k === 0 && updated > r.created + 1 && <span className="render-stale"><Icon name="warn" size={12} /> The lesson changed since this video</span>}
                <div className="render-files">
                  {Object.entries(r.files).filter(([kind]) => kind !== 'thumbnail').map(([kind, name]) => (
                    <a key={kind} className="file" href={urls.renderFile(id, r.id, name, true)} title={`${name} · ${fmtBytes(r.sizes?.[kind] ?? 0)}`}>
                      <Icon name="download" size={11} /> {FILE_LABELS[kind] ?? kind}
                    </a>
                  ))}
                  <div className="grow" />
                  <Button small variant="ghost" icon="trash" tip="Delete video" className="tip-left" onClick={() => setConfirmRemove(r)} />
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
      {confirmRemove && (
        <ConfirmModal title="Delete video" danger confirmLabel="Delete video"
          message="Delete this rendered video along with its subtitles and audio files? This cannot be undone."
          onConfirm={() => remove(confirmRemove)} onCancel={() => setConfirmRemove(null)} />
      )}
    </>
  );
}

function eta(job: Job): string | null {
  if (job.remaining != null) {
    const left = job.remaining;
    return left < 60 ? `${Math.max(1, Math.round(left))} s` : `${Math.round(left / 60)} min`;
  }
  if (!job.started || job.progress < 0.12) return null;
  const elapsed = job.elapsed ?? (Date.now() / 1000 - job.started);
  const left = (elapsed / job.progress) * (1 - job.progress);
  return left < 60 ? `${Math.max(1, Math.round(left))} s` : `${Math.round(left / 60)} min`;
}

// --- history -----------------------------------------------------------------------------------
export function HistoryPanel({ id, version, onRestore }: { id: string; version: number; onRestore: (vid: number) => void }) {
  const [h, setH] = useState<{ pos: number; entries: HistoryEntry[] } | null>(null);
  useEffect(() => { api.history(id).then(setH).catch(() => null); }, [id, version]);
  return (
    <>
      <div className="pane-head"><h2>History</h2></div>
      <p className="pane-sub">Every change is a version. Restoring one is a change too, so it can be undone.</p>
      {!h ? <p className="muted">Loading…</p> : (
        <ol className="history">
          {[...h.entries].reverse().map((e) => {
            const idx = h.entries.indexOf(e);
            const current = idx === h.pos;
            return (
              <li key={e.id} className={`kind-${e.kind}${current ? ' current' : ''}${idx > h.pos ? ' undone' : ''}`}>
                <span className="hist-dot" />
                <div className="hist-text"><b title={e.label}>{e.label}</b>
                  <small>{timeAgo(e.time)}{current ? ' · current' : idx > h.pos ? ' · undone' : ''}
                    {e.kind === 'upload' && <span className="hist-kind"><Icon name="upload" size={10} />{idx === 0 ? 'imported' : 'new version'}</span>}
                    {e.kind === 'restore' && <span className="hist-kind"><Icon name="history" size={10} />restored</span>}</small></div>
                <div className="hist-actions">
                  {!current && <Button small onClick={() => onRestore(e.id)}>Restore</Button>}
                  <a className="btn btn-ghost btn-sm btn-icon tip-left" href={urls.historyVersion(id, e.id)} data-tip="Download this version" aria-label="Download this version"><Icon name="download" size={15} /></a>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </>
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
  const orderIssues = upload.orderIssues ?? [];
  const checkErrors = (upload.checkIssues ?? []).filter((i) => i.level === 'error');
  return (
    <Modal title={upload.designKept !== undefined ? 'Apply Copilot direction plan' : 'Upload new version'} onClose={cancel} wide
      footer={<><div className="grow" /><Button onClick={cancel}>Cancel</Button><Button variant="primary" disabled={busy} onClick={apply}>{upload.designKept !== undefined ? 'Apply plan' : 'Apply new version'}</Button></>}>
      <p>{d.before === d.after ? `${d.after} slides` : `${d.before} → ${d.after} slides`}{d.title ? ` · “${d.title}”` : ''}. Your current version stays in the history.</p>
      {upload.designKept !== undefined && (
        <div className="row gap-s" style={{ flexWrap: 'wrap', marginBottom: 8 }}>
          <span className={`pill ${upload.designKept ? 'ok' : 'warn'}`}>
            <Icon name={upload.designKept ? 'check' : 'warn'} size={12} /> {upload.designKept ? 'Design kept' : 'Design changed'}
          </span>
          <span className={`pill ${orderIssues.length === 0 ? 'ok' : 'warn'}`}>
            <Icon name={orderIssues.length === 0 ? 'check' : 'warn'} size={12} /> {orderIssues.length === 0 ? 'Order OK' : `${orderIssues.length} order warning${orderIssues.length === 1 ? '' : 's'}`}
          </span>
          {checkErrors.length > 0 && (
            <span className="pill bad"><Icon name="error" size={12} /> {checkErrors.length} check error{checkErrors.length === 1 ? '' : 's'}</span>
          )}
        </div>
      )}
      {orderIssues.length > 0 && (
        <div className="note note-warn" style={{ marginBottom: 10 }}>
          <Icon name="warn" size={15} />
          <div>
            <b>Element order notice:</b>
            <ul style={{ margin: '4px 0 0 16px', padding: 0 }}>{orderIssues.map((msg, i) => <li key={i}>{msg}</li>)}</ul>
          </div>
        </div>
      )}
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
