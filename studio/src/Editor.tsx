import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, api, urls } from './api';
import { Clock, useClock } from './clock';
import { useServerEvents } from './events';
import { navigate } from './nav';
import { CheckPanel, HistoryPanel, Inspector, NarrationPanel, PronunciationDialog, RendersPanel, UploadDialog } from './Panels';
import { ExportDialog } from './ExportDialog';
import { Preview } from './Preview';
import { TermsPanel } from './Terms';
import { Timeline, type Selection } from './Timeline';
import { fmtTime, slideAt } from './timelineMath';
import type { CssAnimation, EditCommand, Job, LayoutIssue, LessonState, UploadDiff } from './types';
import { Button, Elapsed, Icon, Progress, Spinner, toast } from './ui';

type Tab = 'edit' | 'words' | 'check' | 'renders' | 'history';

/** What the server is doing after a change; shown in the title bar, the preview and the narration panel. */
export type Processing = { label: string; speaking: boolean; since: number; slide: number | null };

/** Edits that make Kokoro speak again (new text, voice or speed). The others only re-time. */
function speaks(cmd: EditCommand): boolean {
  if (['setNarration', 'setSpeed', 'setVoice', 'setPassageVoice', 'removePassage'].includes(cmd.op)) return true;
  if (cmd.op === 'setSlideAttr' || cmd.op === 'setLessonAttr') return cmd.name === 'voice' || cmd.name === 'speed';
  return false;
}

export function Editor({ id }: { id: string }) {
  const [state, setState] = useState<LessonState | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [peaks, setPeaks] = useState<{ perSecond: number; peaks: number[] } | null>(null);
  const [selection, setSelection] = useState<Selection>(null);
  const [selectedKey, setSelectedKey] = useState<number | null>(null);
  const [tab, setTab] = useState<Tab>('edit');
  const [processing, setProcessing] = useState<Processing | null>(null);
  const busy = processing !== null;
  const speakingRef = useRef(false); // for the keyboard handler
  const [saved, setSaved] = useState<string>('');
  const [renderJob, setRenderJob] = useState<Job | null>(null);
  const [narrateJob, setNarrateJob] = useState<Job | null>(null);
  const [report, setReport] = useState<{ css: CssAnimation[]; layout: LayoutIssue[] }>({ css: [], layout: [] });
  const [upload, setUpload] = useState<UploadDiff | null>(null);
  const [say, setSay] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [version, setVersion] = useState(0); // bumps when renders/history should reload
  const clock = useMemo(() => new Clock(), []);
  const audio = useRef<HTMLAudioElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const tl = state?.timeline ?? null;

  const load = useCallback(async () => {
    try {
      const s = await api.lesson(id);
      setState(s);
      setNarrateJob(s.narrating);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) setNotFound(true);
      else toast((e as Error).message, 'error');
    }
  }, [id]);

  useEffect(() => {
    load();
    api.jobs(id).then((jobs) => setRenderJob(jobs.find((j) => j.kind === 'render' && ['queued', 'running'].includes(j.status)) ?? null));
  }, [id, load]);

  useEffect(() => {
    if (!tl) return;
    clock.setDuration(tl.duration);
    api.peaks(id).then(setPeaks).catch(() => setPeaks(null));
  }, [tl?.inputs, id, clock]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { clock.setAudio(audio.current); }, [clock, tl?.inputs]);

  useServerEvents((e) => {
    if (e.type === 'job' && e.job.lesson === id) {
      const live = ['queued', 'running'].includes(e.job.status);
      if (e.job.kind === 'render') {
        setRenderJob(live ? e.job : null);
        if (e.job.status === 'done') { toast('Video ready.'); setVersion((v) => v + 1); setTab('renders'); }
        if (e.job.status === 'failed') toast(`Render failed: ${e.job.error}`, 'error');
      } else {
        setNarrateJob(live ? e.job : null);
        if (!live) load();
      }
    }
    if (e.type === 'lesson' && e.id === id && !busy) load();
  });

  /** Run one server change that may make Kokoro speak again, with visible progress. */
  const process = useCallback(async (p: Omit<Processing, 'since'>, call: () => Promise<LessonState>, done: (s: LessonState, secs: number) => string) => {
    const since = Date.now();
    if (p.speaking) clock.pause(); // the audio that is loaded is about to be replaced
    setProcessing({ ...p, since });
    try {
      const s = await call();
      setState(s);
      setSaved(done(s, (Date.now() - since) / 1000));
      setVersion((v) => v + 1);
      return true;
    } catch (e) {
      toast((e as Error).message, 'error');
      setSaved('');
      return false;
    } finally {
      setProcessing(null);
    }
  }, [clock]);

  const edit = useCallback((cmd: EditCommand): Promise<boolean> => {
    const speaking = speaks(cmd);
    const slide = 'slide' in cmd ? cmd.slide : null;
    return process(
      { label: speaking ? 'Speaking the new narration…' : 'Saving…', speaking, slide },
      () => api.edit(id, cmd),
      (s, secs) => (speaking ? `Narration updated in ${secs.toFixed(1)} s` : `Saved · ${s.label ?? ''}`),
    );
  }, [id, process]);

  const step = useCallback(async (dir: -1 | 1) => {
    await process(
      { label: dir < 0 ? 'Undoing…' : 'Redoing…', speaking: true, slide: null },
      () => (dir < 0 ? api.undo(id) : api.redo(id)),
      (s) => `${dir < 0 ? 'Undid' : 'Redid'} · ${s.label}`,
    );
  }, [id, process]);

  // keyboard shortcuts
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.closest('input, textarea, select, [contenteditable]') || document.querySelector('.modal')) return;
      const mod = e.ctrlKey || e.metaKey;
      if (e.key === ' ') { e.preventDefault(); if (!speakingRef.current) clock.toggle(); }
      else if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); step(e.shiftKey ? 1 : -1); }
      else if (mod && e.key.toLowerCase() === 'y') { e.preventDefault(); step(1); }
      else if ((e.key === 'Delete' || e.key === 'Backspace') && selection?.kind === 'pause') {
        edit({ op: 'removePause', slide: selection.slide, pause: selection.pause });
        setSelection(null);
      } else if ((e.key === 'Delete' || e.key === 'Backspace') && selection?.kind === 'cue' && tl?.slides[selection.slide].cues[selection.cue].kind !== 'click') {
        edit({ op: 'removeCue', slide: selection.slide, cue: selection.cue });
        setSelection(null);
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault();
        const d = (e.shiftKey ? 1 : 1 / (tl?.fps ?? 30)) * (e.key === 'ArrowLeft' ? -1 : 1);
        clock.seek(clock.t + d);
      } else if (e.key === 'Home') clock.seek(0);
      else if (e.key === 'End') clock.seek(clock.duration);
      else if ((e.key === 'PageDown' || e.key === 'PageUp') && tl) {
        const i = slideAt(tl, clock.t) + (e.key === 'PageDown' ? 1 : -1);
        if (tl.slides[i]) clock.seek(tl.slides[i].start);
      } else if (e.key === 'Escape') { setSelection(null); setSelectedKey(null); }
    };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [clock, step, edit, selection, tl]);

  const current = useClock(clock, (c) => (tl ? slideAt(tl, c.t) : 0));
  // Something is being processed: an edit in this window, or a narration job (pronunciation
  // change, new upload, new default voice) running on the server.
  const activity: { label: string; since: number | null; progress?: number } | null = processing
    ? { label: processing.label, since: processing.since }
    : narrateJob && tl
      ? { label: `Updating the narration… ${Math.round(narrateJob.progress * 100)}%`, since: narrateJob.started ? narrateJob.started * 1000 : null, progress: narrateJob.progress }
      : null;
  const speaking = (processing?.speaking ?? false) || (!!narrateJob && !!tl);
  speakingRef.current = speaking;
  const playing = useClock(clock, (c) => c.playing);
  const focusSlide = selection && 'slide' in selection ? selection.slide : current;

  const select = (s: Selection) => {
    setSelection(s);
    if (s?.kind === 'element') setSelectedKey(s.key);
    else if (s === null || s.kind === 'slide') setSelectedKey(null);
    if (s && s.kind !== 'words') setTab('edit');
  };

  const pickInPreview = (key: number | null) => {
    setSelectedKey(key);
    if (key === null || !tl) { setSelection(null); return; }
    const slide = tl.slides.findIndex((s) => s.elements.some((e) => e.key === key));
    setSelection({ kind: 'element', slide: slide >= 0 ? slide : current, key });
    setTab('edit');
  };

  const chooseUpload = async (file: File) => {
    try {
      setUpload(await api.stageUpload(id, file));
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };

  if (notFound) {
    return <div className="center-page"><h2>Lesson not found</h2><Button onClick={() => navigate('/')}>Back to the library</Button></div>;
  }
  if (!state) return <div className="center-page muted">Loading…</div>;
  if (state.error) {
    return <div className="center-page"><h2>This lesson can't be read</h2><p className="note note-error">{state.error}</p><Button onClick={() => navigate('/')}>Back</Button></div>;
  }

  const errors = state.issues.filter((i) => i.level === 'error').length;
  const openTerms = Number(state.issues.find((i) => i.kind === 'terms')?.message.match(/^\d+/)?.[0] ?? 0);
  const warnings = state.issues.length - errors + report.layout.length;
  const slide = tl?.slides[Math.min(focusSlide, (tl?.slides.length ?? 1) - 1)];

  return (
    <div className="editor">
      <header className="topbar">
        <Button icon="back" variant="ghost" onClick={() => navigate('/')} aria-label="Library" />
        <div className="title-block">
          <h1>{state.meta.title}</h1>
          {activity ? (
            <span className="activity"><Spinner size={12} /> {activity.label} {activity.since ? <Elapsed since={activity.since} /> : null}</span>
          ) : <span className="muted saved">{saved}</span>}
        </div>
        <div className="topbar-spacer" />
        <div className="transport">
          <Button icon="prev" variant="ghost" aria-label="Previous slide" disabled={!tl}
            onClick={() => tl && clock.seek(tl.slides[Math.max(0, (clock.t - tl.slides[current].start > 0.5 ? current : current - 1))].start)} />
          <Button icon={playing ? 'pause' : 'play'} variant="primary" className="play" aria-label={playing ? 'Pause' : 'Play'}
            title={speaking ? 'Wait until the new narration is ready' : undefined} disabled={!tl || speaking} onClick={() => clock.toggle()} />
          <Button icon="next" variant="ghost" aria-label="Next slide" disabled={!tl} onClick={() => tl && tl.slides[current + 1] && clock.seek(tl.slides[current + 1].start)} />
          <Clocktext clock={clock} total={tl?.duration ?? 0} />
        </div>
        <div className="topbar-spacer" />
        <Button icon="undo" variant="ghost" aria-label="Undo (Ctrl+Z)" title="Undo (Ctrl+Z)" disabled={!state.history.undo || busy} onClick={() => step(-1)} />
        <Button icon="redo" variant="ghost" aria-label="Redo (Ctrl+Shift+Z)" title="Redo (Ctrl+Shift+Z)" disabled={!state.history.redo || busy} onClick={() => step(1)} />
        <Button icon="export" variant="ghost" onClick={() => setExporting(true)} title="Download the current version with all your edits, and a message for Copilot">Export</Button>
        <Button icon="upload" variant="ghost" onClick={() => fileInput.current?.click()} title="Upload a new version of this lesson">Upload</Button>
        <input ref={fileInput} type="file" accept=".html,.htm,.zip" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) chooseUpload(f); e.target.value = ''; }} />
        <Button icon="film" variant="primary" onClick={() => setTab('renders')} disabled={!tl}>{renderJob ? `Rendering ${Math.round(renderJob.progress * 100)}%` : 'Render'}</Button>
      </header>

      {tl ? (
        <div className="editor-body">
          <div className="stage-col">
            <Preview lessonId={id} version={tl.inputs} size={tl.size} clock={clock} selectedKey={selectedKey}
              onSelect={pickInPreview} onReport={setReport} />
            {speaking && activity && (
              <div className="processing-overlay" role="status">
                <div className="processing-card">
                  <Spinner size={22} />
                  <div>
                    <strong>{activity.label}</strong>
                    <span>Kokoro is speaking the changed text. Preview, audio and timeline update when it's done.</span>
                  </div>
                  {activity.since ? <Elapsed since={activity.since} /> : null}
                </div>
              </div>
            )}
            <audio ref={audio} src={urls.narration(id, tl.inputs)} preload="auto" />
          </div>
          <aside className="side">
            <nav className="tabs">
              <button type="button" className={tab === 'edit' ? 'active' : ''} onClick={() => setTab('edit')}>Edit</button>
              <button type="button" className={tab === 'words' ? 'active' : ''} onClick={() => setTab('words')} title="Acronyms and names: how Kokoro says them">
                Words {openTerms > 0 && <span className="badge warn">{openTerms}</span>}
              </button>
              <button type="button" className={tab === 'check' ? 'active' : ''} onClick={() => setTab('check')}>
                Check {errors > 0 ? <span className="badge bad">{errors}</span> : warnings > 0 ? <span className="badge warn">{warnings}</span> : <Icon name="check" size={14} />}
              </button>
              <button type="button" className={tab === 'renders' ? 'active' : ''} onClick={() => setTab('renders')}>Videos</button>
              <button type="button" className={tab === 'history' ? 'active' : ''} onClick={() => setTab('history')}>History</button>
            </nav>
            <div className="side-body">
              {tab === 'edit' && slide && (
                <>
                  <Inspector tl={tl} state={state} selection={selection} onEdit={edit} onSelect={select} />
                  <NarrationPanel slide={slide} clock={clock} onEdit={edit} processing={processing} lastResult={saved} />
                </>
              )}
              {tab === 'words' && <TermsPanel lessonId={id} voice={tl.slides[0]?.voice ?? 'af_heart'} version={tl.inputs}
                onGo={(n) => { if (tl.slides[n - 1]) clock.seek(tl.slides[n - 1].start + Math.min(1, tl.slides[n - 1].duration / 2)); }} />}
              {tab === 'check' && <CheckPanel issues={state.issues} layout={report.layout} tl={tl} onTerms={() => setTab('words')} onGo={(s, key) => {
                if (s && tl.slides[s - 1]) clock.seek(tl.slides[s - 1].start + Math.min(1, tl.slides[s - 1].duration / 2));
                if (key !== null) pickInPreview(key);
              }} />}
              {tab === 'renders' && <RendersPanel id={id} job={renderJob} canRender={errors === 0} version={version} />}
              {tab === 'history' && <HistoryPanel id={id} version={version} onRestore={(vid) => {
                process({ label: `Restoring version ${vid}…`, speaking: true, slide: null }, () => api.restore(id, vid),
                  () => `Restored version ${vid}`);
              }} />}
            </div>
          </aside>
          <div className="timeline-row">
            <Timeline tl={tl} peaks={peaks} clock={clock} selection={selection} onSelect={select} onEdit={edit}
              css={report.css} selectedKey={selectedKey}
              wordToSay={(s, w) => setSay(tl.slides[s].words[w].text)} />
          </div>
        </div>
      ) : (
        <div className="center-page">
          <Icon name="mic" size={36} />
          <h2>Kokoro is speaking the lesson…</h2>
          <p className="muted">{narrateJob?.message || 'Starting'}</p>
          <div style={{ width: 320 }}><Progress value={narrateJob?.progress ?? 0} /></div>
          <p className="hint">This takes a while the first time. Later, only passages whose text changed are spoken again.</p>
          {state.issues.filter((i) => i.level === 'error').length > 0 && <CheckPanel issues={state.issues} layout={[]} tl={null} onGo={() => null} />}
        </div>
      )}
      {upload && <UploadDialog lessonId={id} upload={upload} onClose={() => setUpload(null)} onApplied={(s) => { setState(s); setNarrateJob(s.narrating); setVersion((v) => v + 1); }} />}
      {exporting && <ExportDialog id={id} state={state} layout={report.layout} onClose={() => setExporting(false)} />}
      {say && slide && <PronunciationDialog lessonId={id} word={say} voice={slide.voice} onClose={() => setSay(null)} />}
    </div>
  );
}

function Clocktext({ clock, total }: { clock: Clock; total: number }) {
  const t = useClock(clock, (c) => Math.floor(c.t * 10) / 10);
  return <span className="clock">{fmtTime(t, true)} <span className="muted">/ {fmtTime(total)}</span></span>;
}
