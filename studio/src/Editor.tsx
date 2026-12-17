import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, api, urls } from './api';
import { Clock, PLAYBACK_RATES, useClock } from './clock';
import { useServerEvents, type Speaking } from './events';
import { navigate } from './nav';
import { CheckPanel, HistoryPanel, Inspector, NarrationPanel, PronunciationDialog, RendersPanel, UploadDialog } from './Panels';
import { DirectionPackDialog } from './DeckDialogs';
import { ExportDialog } from './ExportDialog';
import { Preview } from './Preview';
import { ReviewModal, loadReviewNotes, saveReviewNotes } from './ReviewModal';
import { SettingsDialog } from './Settings';
import { ShortcutsModal } from './ShortcutsModal';
import { SlideStrip, slideFlags } from './SlideStrip';
import { TermsPanel } from './Terms';
import { termsCache } from './termsCache';
import { Timeline, type Selection } from './Timeline';
import { fmtTime, slideAt } from './timelineMath';
import type { AnimElement, CssAnimation, EditCommand, Job, LayoutIssue, LessonState, ReviewNote, SlideTimeline, Term, UploadDiff } from './types';
import { EFFECTS, MARK_STYLES } from './types';
import { Button, ConfirmModal, Elapsed, Icon, Remaining, SmoothProgress, Spinner, ThemeButton, toast } from './ui';

type Tab = 'edit' | 'words' | 'check' | 'renders' | 'history';

/** What the server is doing after a change; shown in the title bar, the preview and the narration panel. */
export type Processing = { label: string; speaking: boolean; since: number; slide: number | null };

type AnchoredSpeaking = { data: Speaking; until: number | null; since: number | null };
type AnchoredJob = { job: Job; until: number | null; since: number | null };

/** Anchor server-reported relative remaining/elapsed seconds to this browser's clock (immune to clock skew). */
function anchorTimes(remaining?: number | null, eta?: number | null, elapsed?: number | null, started?: number | null) {
  const now = Date.now();
  const until = remaining != null ? now / 1000 + remaining : (eta ?? null);
  const since = elapsed != null ? now - elapsed * 1000 : (started ? started * 1000 : null);
  return { until, since };
}

function anchorJob(job: Job | null): AnchoredJob | null {
  if (!job) return null;
  return { job, ...anchorTimes(job.remaining, job.eta, job.elapsed, job.started) };
}

/** Edits that make Kokoro speak again (new text, voice or speed). The others only re-time. */
function speaks(cmd: EditCommand): boolean {
  if (cmd.op === 'batch') return cmd.commands.some(speaks);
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
  const [speak, setSpeak] = useState<AnchoredSpeaking | null>(null); // what Kokoro is speaking for that change
  const busy = processing !== null;
  const [saved, setSaved] = useState<string>('');
  const [renderJob, setRenderJob] = useState<Job | null>(null);
  const [narrateJob, setNarrateJob] = useState<AnchoredJob | null>(null);
  const [report, setReport] = useState<{ css: CssAnimation[]; layout: LayoutIssue[] }>({ css: [], layout: [] });
  const [upload, setUpload] = useState<UploadDiff | null>(null);
  const [say, setSay] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [packOpen, setPackOpen] = useState(() => new URLSearchParams(window.location.search).get('pack') === '1');
  const [reviewOpen, setReviewOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const [draggingFile, setDraggingFile] = useState(false);
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [layout, setLayout] = useState<{ sideW: number | null; tlH: number | null; stripCollapsed: boolean }>(() => {
    try {
      const raw = localStorage.getItem('eumolpus.layout');
      if (raw) {
        const p = JSON.parse(raw);
        return {
          sideW: typeof p.sideW === 'number' ? p.sideW : null,
          tlH: typeof p.tlH === 'number' ? p.tlH : null,
          stripCollapsed: !!p.stripCollapsed,
        };
      }
    } catch { /* ignore storage errors */ }
    return { sideW: null, tlH: null, stripCollapsed: false };
  });
  const saveLayout = useCallback((next: { sideW: number | null; tlH: number | null; stripCollapsed: boolean }) => {
    setLayout(next);
    try { localStorage.setItem('eumolpus.layout', JSON.stringify(next)); } catch { /* ignore */ }
  }, []);
  const [reviewNotes, setReviewNotesState] = useState<ReviewNote[]>(() => loadReviewNotes(id));
  const [inlineTerms, setInlineTerms] = useState<Term[]>(() => termsCache.get(id)?.terms ?? []);
  const [version, setVersion] = useState(0); // bumps when renders/history should reload
  const setReviewNotes = useCallback((next: ReviewNote[]) => {
    setReviewNotesState(next);
    saveReviewNotes(id, next);
  }, [id]);
  useEffect(() => { setReviewNotesState(loadReviewNotes(id)); setDrafts({}); }, [id]);

  const setSlideDraft = useCallback((slideIndex: number, text: string | null) => {
    setDrafts((prev) => {
      if (text === null) {
        if (!(slideIndex in prev)) return prev;
        const copy = { ...prev };
        delete copy[slideIndex];
        return copy;
      }
      return { ...prev, [slideIndex]: text };
    });
  }, []);
  const dirtySlideIndices = useMemo(() => Object.keys(drafts).map(Number).sort((a, b) => a - b), [drafts]);
  const dirtySet = useMemo(() => new Set(dirtySlideIndices), [dirtySlideIndices]);
  const hasUnsavedDrafts = dirtySlideIndices.length > 0;

  useEffect(() => {
    if (!hasUnsavedDrafts) return;
    const onUnload = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', onUnload);
    return () => window.removeEventListener('beforeunload', onUnload);
  }, [hasUnsavedDrafts]);

  const goLibrary = () => {
    if (hasUnsavedDrafts) setConfirmLeave(true);
    else navigate('/');
  };

  const startResizeSide = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const startX = e.clientX;
    const startW = layout.sideW ?? 384;
    const move = (ev: PointerEvent) => {
      const nextW = Math.round(Math.max(290, Math.min(580, startW + (startX - ev.clientX))));
      setLayout((l) => ({ ...l, sideW: nextW }));
    };
    const up = (ev: PointerEvent) => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      const nextW = Math.round(Math.max(290, Math.min(580, startW + (startX - ev.clientX))));
      saveLayout({ ...layout, sideW: nextW });
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  const startResizeTimeline = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const startY = e.clientY;
    const tlEl = (e.currentTarget as HTMLElement).parentElement;
    const startH = layout.tlH ?? tlEl?.getBoundingClientRect().height ?? 290;
    const move = (ev: PointerEvent) => {
      const nextH = Math.round(Math.max(180, Math.min(window.innerHeight * 0.62, startH + (startY - ev.clientY))));
      setLayout((l) => ({ ...l, tlH: nextH }));
    };
    const up = (ev: PointerEvent) => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      const nextH = Math.round(Math.max(180, Math.min(window.innerHeight * 0.62, startH + (startY - ev.clientY))));
      saveLayout({ ...layout, tlH: nextH });
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };
  const [loop, setLoopState] = useState<[number, number] | null>(null);
  const clock = useMemo(() => new Clock(), []);
  const audio = useRef<HTMLAudioElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const previewBox = useRef<HTMLDivElement>(null);
  const tl = state?.timeline ?? state?.staleTimeline ?? null;
  const baseRef = useRef<string | undefined>(undefined); // the timeline version the screen shows; sent with every edit
  baseRef.current = state?.timeline?.inputs ?? tl?.inputs;

  const setLoop = useCallback((r: [number, number] | null) => {
    setLoopState(r);
    clock.setLoop(r);
    if (r) { clock.seek(r[0]); clock.play(); }
  }, [clock]);
  useEffect(() => () => clock.setLoop(null), [clock]);

  const load = useCallback(async () => {
    try {
      const s = await api.lesson(id);
      setState((prev) => {
        // Never blank the editor while re-narrating: keep showing the previous timeline until the new one is ready.
        if (!s.timeline && !s.staleTimeline && s.narrating && (prev?.timeline || prev?.staleTimeline)) {
          return { ...s, staleTimeline: prev.timeline ?? prev.staleTimeline };
        }
        return s;
      });
      setNarrateJob((prev) => {
        if (!s.narrating) return null;
        const anchored = anchorJob(s.narrating);
        // Preserve the original client start time if it's the same job and the server didn't send elapsed.
        if (prev && prev.job.id === s.narrating.id && anchored && anchored.since === null) {
          anchored.since = prev.since;
        }
        return anchored;
      });
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) setNotFound(true);
      else toast((e as Error).message, 'error');
    }
  }, [id]);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get('pack') === '1') {
      window.history.replaceState(null, '', window.location.pathname);
    }
  }, [id]);

  useEffect(() => {
    load();
    api.jobs(id).then((jobs) => setRenderJob(jobs.find((j) => j.kind === 'render' && ['queued', 'running'].includes(j.status)) ?? null));
  }, [id, load]);

  const prevInputsRef = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!tl) return;
    // If the narration audio just updated while playing, pause cleanly instead of glitching mid-sentence.
    if (prevInputsRef.current && prevInputsRef.current !== tl.inputs && clock.playing) clock.pause();
    prevInputsRef.current = tl.inputs;
    clock.setDuration(tl.duration);
    api.peaks(id).then(setPeaks).catch(() => setPeaks(null));
    const cached = termsCache.get(id);
    if (cached && cached.version === tl.inputs) {
      setInlineTerms(cached.terms);
    } else {
      api.terms(id).then((r) => {
        termsCache.set(id, tl.inputs, r.terms);
        setInlineTerms(r.terms);
      }).catch(() => null);
    }
  }, [tl?.inputs, id, clock]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { clock.setAudio(audio.current); }, [clock, tl?.inputs]);

  useEffect(() => {
    if (state) document.title = `${state.meta.title} · Eumolpus Studio`;
    return () => { document.title = 'Eumolpus Studio'; };
  }, [state?.meta.title]); // eslint-disable-line react-hooks/exhaustive-deps

  useServerEvents((e) => {
    if (e.type === 'job' && e.job.lesson === id) {
      const live = ['queued', 'running'].includes(e.job.status);
      if (e.job.kind === 'render') {
        setRenderJob(live ? e.job : null);
        if (e.job.status === 'done') { toast('Video ready.'); setVersion((v) => v + 1); setTab('renders'); }
        if (e.job.status === 'failed') toast(`Render failed: ${e.job.error}`, 'error');
      } else if (e.job.kind === 'narrate') {
        setNarrateJob(live ? anchorJob(e.job) : null);
        if (!live) load();
      } else if (!live) load(); // new slide pictures
    }
    if (e.type === 'speaking' && e.id === id) {
      if (e.done) {
        setSpeak(null);
        setNarrateJob((prev) => (prev?.job.id.startsWith('speaking-') ? null : prev));
        if (!processingRef.current) load();
      } else {
        setSpeak({ data: e, ...anchorTimes(e.remaining, e.eta, e.elapsed, null) });
      }
    }
    if (e.type === 'lesson' && e.id === id && !processingRef.current) load();
  });

  /** Run one server change that may make Kokoro speak again, with visible progress. */
  const processingRef = useRef(false);
  const process = useCallback(async (p: Omit<Processing, 'since'>, call: () => Promise<LessonState>, done: (s: LessonState, secs: number) => string) => {
    // One change at a time: a second one while Kokoro is still speaking the first would overlap with it.
    if (processingRef.current) { toast('Wait until the current change is done.'); return false; }
    processingRef.current = true;
    const since = Date.now();
    setProcessing({ ...p, since });
    try {
      const s = await call();
      setState(s);
      setNarrateJob(anchorJob(s.narrating));
      setSaved(done(s, (Date.now() - since) / 1000));
      setVersion((v) => v + 1);
      return true;
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      // 409: another window changed the lesson (we showed stale data); 422: Kokoro could not speak it.
      // Either way the server state differs from what is on screen, so reload it.
      if (status === 409) toast((e as Error).message, 'info');
      else toast(status === 422 ? `Not applied. ${(e as Error).message}` : (e as Error).message, 'error');
      if (status === 409 || status === 422) { load(); setVersion((v) => v + 1); }
      setSaved('');
      return false;
    } finally {
      processingRef.current = false;
      setProcessing(null);
      setSpeak(null);
    }
  }, [load]);

  const edit = useCallback((cmd: EditCommand): Promise<boolean> => {
    const speaking = speaks(cmd);
    const slide = 'slide' in cmd ? cmd.slide : null;
    return process(
      { label: speaking ? 'Checking what changed…' : 'Saving…', speaking, slide },
      () => api.edit(id, cmd, baseRef.current),
      (s, secs) => (speaking ? `Narration updated in ${secs.toFixed(1)} s` : `Saved · ${s.label ?? ''}`),
    );
  }, [id, process]);

  const step = useCallback(async (dir: -1 | 1) => {
    await process(
      { label: dir < 0 ? 'Undoing…' : 'Redoing…', speaking: true, slide: null },
      () => (dir < 0 ? api.undo(id, baseRef.current) : api.redo(id, baseRef.current)),
      (s) => `${dir < 0 ? 'Undid' : 'Redid'} · ${s.label}`,
    );
  }, [id, process]);

  // keyboard shortcuts
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (e.key === 'Escape' && el.tagName === 'SELECT' && !document.querySelector('.modal')) {
        el.blur(); // after choosing in a dropdown, Escape still clears the selection
        setSelection(null); setSelectedKey(null);
        return;
      }
      if (el.closest('input, textarea, select, [contenteditable]') || document.querySelector('.modal, .review-overlay')) return;
      const mod = e.ctrlKey || e.metaKey;
      if (e.key === ' ') { e.preventDefault(); clock.toggle(); }
      else if (e.key === '?') { e.preventDefault(); setShortcutsOpen(true); }
      else if (e.key === '[') { e.preventDefault(); saveLayout({ ...layout, stripCollapsed: !layout.stripCollapsed }); }
      else if ((e.key === 'm' || e.key === 'M') && !mod) { e.preventDefault(); clock.toggleMute(); }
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
  }, [clock, step, edit, selection, tl, layout, saveLayout]);

  const current = useClock(clock, (c) => (tl ? slideAt(tl, c.t) : 0));
  // Unified live narration status: identical whether triggered in this tab, in another tab, via Words, or after a page reload.
  type Activity = { label: string; since: number | null; progress: number; until: number | null; remaining: number | null };
  const activity: Activity | null = processing
    ? {
        label: (processing.speaking && speak?.data.message) || processing.label,
        since: speak?.since ?? processing.since,
        progress: speak?.data.progress ?? 0,
        until: speak?.until ?? null,
        remaining: speak?.data.remaining ?? null,
      }
    : (speak || (narrateJob && tl))
      ? {
          label: speak?.data.message
            || (narrateJob?.job.status === 'queued' ? 'Waiting to update the narration…' : narrateJob?.job.message || 'Updating the narration…'),
          since: speak?.since ?? narrateJob?.since ?? null,
          progress: speak?.data.progress ?? narrateJob?.job.progress ?? 0,
          until: speak?.until ?? narrateJob?.until ?? null,
          remaining: speak?.data.remaining ?? narrateJob?.job.remaining ?? null,
        }
      : null;
  const speaking = (processing?.speaking ?? false) || !!speak || (!!narrateJob && !!tl);
  const narrateError = !processing && !narrateJob && !speak ? state?.narrateError ?? null : null;
  const retryNarrate = async () => {
    try { const s = await api.narrate(id); setState(s); setNarrateJob(anchorJob(s.narrating)); } catch (err) { toast((err as Error).message, 'error'); load(); }
  };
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

  const goToSlide = (i: number) => {
    if (!tl?.slides[i]) return;
    clock.seek(tl.slides[i].start + Math.min(0.05, tl.slides[i].duration / 2));
    select({ kind: 'slide', slide: i });
  };

  const editorGridStyle = useMemo((): React.CSSProperties | undefined => {
    if (!layout.stripCollapsed && layout.sideW === null && layout.tlH === null) return undefined;
    const style: React.CSSProperties = {};
    if (layout.stripCollapsed || layout.sideW !== null) {
      const left = layout.stripCollapsed ? '48px' : '216px';
      const right = layout.sideW !== null ? `${layout.sideW}px` : '384px';
      style.gridTemplateColumns = `${left} minmax(0, 1fr) ${right}`;
    }
    if (layout.tlH !== null) {
      style.gridTemplateRows = `minmax(0, 1fr) ${layout.tlH}px`;
    }
    return style;
  }, [layout]);

  if (notFound) {
    return <div className="center-page"><h2>Lesson not found</h2><Button onClick={() => navigate('/')}>Back to the lessons</Button></div>;
  }
  if (!state) return <div className="center-page muted"><Spinner size={22} /></div>;
  if (state.error) {
    return <div className="center-page"><h2>This lesson can't be read</h2><p className="note note-error">{state.error}</p><Button onClick={() => navigate('/')}>Back</Button></div>;
  }

  const errors = state.issues.filter((i) => i.level === 'error').length;
  const openTerms = Number(state.issues.find((i) => i.kind === 'terms')?.message.match(/^\d+/)?.[0] ?? 0);
  const warnings = state.issues.filter((i) => i.level === 'warning' && i.kind !== 'terms').length + report.layout.length;
  const slide = tl?.slides[Math.min(focusSlide, (tl?.slides.length ?? 1) - 1)];
  const flags = tl ? slideFlags(tl, state.issues, report.layout) : {};
  const selEl = selection?.kind === 'element' && tl ? tl.slides[selection.slide]?.elements.find((e) => e.key === selection.key) ?? null : null;
  const selSlide = selection?.kind === 'element' && tl ? tl.slides[selection.slide] : null;

  return (
    <div className="editor"
      onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setDraggingFile(true); } }}
      onDragLeave={(e) => { if (!e.relatedTarget || !(e.currentTarget as Node).contains(e.relatedTarget as Node)) setDraggingFile(false); }}
      onDrop={(e) => {
        if (!e.dataTransfer.files.length) return;
        e.preventDefault();
        setDraggingFile(false);
        const f = e.dataTransfer.files[0];
        if (f && /\.(html?|zip|json)$/i.test(f.name)) chooseUpload(f);
        else if (f) toast('Drop an .html lesson, a .zip package, or a Copilot plan.json.', 'error');
      }}>
      <header className="topbar">
        <div className="tb-left">
          <Button icon="back" variant="ghost" tip="All lessons" onClick={goLibrary} />
          <div className="title-block">
            <h1 title={state.meta.title}>{state.meta.title}</h1>
            {activity ? (
              <span className="activity" role="status" title={activity.label}><Spinner size={12} /><span className="clip">{activity.label}</span>
                {activity.until != null ? <Remaining until={activity.until} /> : activity.since != null ? <Elapsed since={activity.since} /> : null}</span>
            ) : narrateError ? (
              <span className="activity failed" role="alert" title={`Narration failed: ${narrateError}`}>
                <Icon name="error" size={14} /><span className="clip">Narration failed: {narrateError}</span>
                <Button small onClick={retryNarrate}>Retry</Button>
              </span>
            ) : <span className="saved" title={saved || 'Saved'}><Icon name="checkCircle" size={14} /><span className="clip">{saved || 'Saved'}</span></span>}
          </div>
        </div>
        <nav className="modes" aria-label="Panels">
          <ModeButton tab="edit" current={tab} set={setTab} icon="pen">Edit</ModeButton>
          <ModeButton tab="words" current={tab} set={setTab} icon="book" title="Acronyms and names: how Kokoro says them">
            Words {openTerms > 0 && <span className="badge warn">{openTerms}</span>}
          </ModeButton>
          <ModeButton tab="check" current={tab} set={setTab} icon="checkCircle">
            Check {errors > 0 ? <span className="badge bad">{errors}</span> : warnings > 0 ? <span className="badge warn">{warnings}</span> : null}
          </ModeButton>
          <ModeButton tab="renders" current={tab} set={setTab} icon="film">Videos</ModeButton>
          <ModeButton tab="history" current={tab} set={setTab} icon="clock">History</ModeButton>
        </nav>
        <div className="tb-right">
          <Button icon="undo" variant="ghost" tip="Undo · Ctrl Z" disabled={!state.history.undo || busy} onClick={() => step(-1)} />
          <Button icon="redo" variant="ghost" tip="Redo · Ctrl Shift Z" disabled={!state.history.redo || busy} onClick={() => step(1)} />
          <ThemeButton />
          <span className="vsep" />
          {state.hasDirectionPack && (
            <Button icon="layers" tip="Download Direction Pack for Copilot or apply plan.json" onClick={() => setPackOpen(true)}>
              Copilot Pack
            </Button>
          )}
          <Button icon="play" tip="Full-screen review with timestamped notes for Copilot" disabled={!tl} onClick={() => setReviewOpen(true)}>
            Review{reviewNotes.filter((n) => !n.done).length > 0 && <span className="badge warn">{reviewNotes.filter((n) => !n.done).length}</span>}
          </Button>
          <Button icon="download" tip="The lesson with your edits, and a message for Copilot" onClick={() => setExporting(true)}>Export</Button>
          <Button icon="upload" tip="Upload a new HTML, zip, or Copilot plan.json" onClick={() => fileInput.current?.click()}>Upload</Button>
          <input ref={fileInput} type="file" accept=".html,.htm,.zip,.json" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) chooseUpload(f); e.target.value = ''; }} />
          <Button icon="film" variant="primary" className="tip-left" tip={errors ? 'Fix the errors in Check first' : 'Make the video'} onClick={() => setTab('renders')} disabled={!tl}>
            {renderJob ? (renderJob.message === 'Cancelling…' ? 'Cancelling…' : `Rendering ${Math.round(renderJob.progress * 100)}%`) : 'Render'}
          </Button>
        </div>
      </header>

      {tl ? (
        <div className="editor-body" style={editorGridStyle}>
          <SlideStrip lessonId={id} tl={tl} state={state} flags={flags} clock={clock} current={current} thumbs={state.slideThumbs}
            busy={busy} onPick={goToSlide} onTransition={(i) => { select({ kind: 'slide', slide: i }); }} onEdit={edit}
            dirtySlides={dirtySet} collapsed={layout.stripCollapsed}
            onToggleCollapse={() => saveLayout({ ...layout, stripCollapsed: !layout.stripCollapsed })} />

          <section className="panel stage" aria-label="Preview">
            <div className="stage-canvas" ref={previewBox}>
              <Preview lessonId={id} version={tl.inputs} size={tl.size} clock={clock} selectedKey={selectedKey}
                onSelect={pickInPreview} onReport={setReport}
                onSaveText={(key, text) => { void edit({ op: 'setElementText', key, text }); }}
                toolbar={!playing && selectedKey !== null && selSlide
                  ? <ElementTools el={selEl} slide={selSlide} clock={clock} onEdit={edit} onClose={() => select(null)} /> : null} />
            </div>
            <div className="stage-bar">
              <StageCrumb clock={clock} slide={tl.slides[current]} />
              <Player clock={clock} tl={tl} current={current} playing={playing} loop={loop} setLoop={setLoop} />
              <Button icon="expand" variant="ghost" small tip="Full screen" className="tip-up tip-left fs"
                onClick={() => previewBox.current?.requestFullscreen?.().catch(() => null)} />
            </div>
            {speaking && activity && (
              <div className="speaking-banner" role="status" aria-live="polite">
                <div className="speaking-banner-row">
                  <Spinner size={14} />
                  <b className="clip">{activity.label}</b>
                  <span className="speaking-meta">
                    {activity.until != null ? <Remaining until={activity.until} /> : null}
                    {activity.since != null ? <Elapsed since={activity.since} /> : null}
                  </span>
                </div>
                <SmoothProgress value={activity.progress} remaining={activity.remaining} indeterminate />
              </div>
            )}
            <audio ref={audio} src={urls.narration(id, tl.inputs)} preload="auto" />
          </section>

          <aside className="panel side" aria-label={tab}>
            <div className="splitter-v" role="separator" aria-orientation="vertical" aria-label="Resize panel"
              title="Drag to resize · Double-click to reset"
              onPointerDown={startResizeSide}
              onDoubleClick={() => saveLayout({ ...layout, sideW: null })} />
            <div className="side-body">
              {tab === 'edit' && slide && (
                <>
                  {selection && selection.kind !== 'slide' && selection.kind !== 'words' && (
                    <Inspector tl={tl} state={state} selection={selection} onEdit={edit} onSelect={select} busy={speaking} clock={clock} />
                  )}
                  <NarrationPanel slide={slide} clock={clock} onEdit={edit} processing={processing} speaking={speaking} element={selEl}
                    terms={inlineTerms} onPronounce={(w) => setSay(w)}
                    draftValue={drafts[slide.index]} onDraftChange={setSlideDraft}
                    otherDirtySlides={dirtySlideIndices.filter((i) => i !== slide.index)}
                    onJumpSlide={goToSlide} />
                  <Inspector tl={tl} state={state} selection={{ kind: 'slide', slide: slide.index }} onEdit={edit} onSelect={select} lessonDefaults busy={speaking} clock={clock} />
                </>
              )}
              {tab === 'words' && <TermsPanel lessonId={id} voice={tl.slides[0]?.voice ?? 'af_heart'} version={tl.inputs}
                onOpenSettings={() => setSettingsOpen(true)}
                onGo={(n) => { if (tl.slides[n - 1]) clock.seek(tl.slides[n - 1].start + Math.min(1, tl.slides[n - 1].duration / 2)); }} />}
              {tab === 'check' && <CheckPanel issues={state.issues} layout={report.layout} tl={tl} onTerms={() => setTab('words')}
                onFix={(slideIndex, text) => { void edit({ op: 'setNarration', slide: slideIndex, text }); }}
                onFixAll={async (rewrites) => {
                  for (const rw of rewrites) {
                    const ok = await edit({ op: 'setNarration', slide: rw.slide, text: rw.text });
                    if (!ok) break;
                  }
                }}
                onGo={(s, key) => {
                if (s && tl.slides[s - 1]) clock.seek(tl.slides[s - 1].start + Math.min(1, tl.slides[s - 1].duration / 2));
                if (key !== null) pickInPreview(key);
              }} />}
              {tab === 'renders' && <RendersPanel id={id} job={renderJob} canRender={errors === 0} version={version} updated={state.meta.updated} defaultFps={state.fps ?? 30} onGoCheck={() => setTab('check')} />}
              {tab === 'history' && <HistoryPanel id={id} version={version} onRestore={(vid) => {
                setDrafts({});
                process({ label: `Restoring version ${vid}…`, speaking: true, slide: null }, () => api.restore(id, vid),
                  () => `Restored version ${vid}`);
              }} />}
            </div>
          </aside>

          <div className="panel timeline-row">
            <div className="splitter-h" role="separator" aria-orientation="horizontal" aria-label="Resize timeline"
              title="Drag to resize timeline · Double-click to reset"
              onPointerDown={startResizeTimeline}
              onDoubleClick={() => saveLayout({ ...layout, tlH: null })} />
            <Timeline tl={tl} peaks={peaks} clock={clock} selection={selection} onSelect={select} onEdit={edit}
              css={report.css} selectedKey={selectedKey} loop={loop} setLoop={setLoop} thumbs={state.slideThumbs} lessonId={id} flags={flags}
              wordToSay={(s, w) => setSay(tl.slides[s].words[w].text)} onHelp={() => setShortcutsOpen(true)} />
          </div>
        </div>
      ) : (
        <div className="center-page">
          <span className="brand-mark" style={{ width: 48, height: 48, borderRadius: 14 }}><Icon name="mic" size={24} /></span>
          {narrateError ? (
            <>
              <h2>Narration failed</h2>
              <p className="note note-error" role="alert">{narrateError}</p>
              <Button variant="primary" onClick={retryNarrate}>Retry</Button>
            </>
          ) : (
            <>
              <h2>Kokoro is speaking the lesson…</h2>
              <p className="muted">
                {narrateJob?.job.message || 'Starting'}
                {narrateJob?.until != null ? <> · <Remaining until={narrateJob.until} /></> : narrateJob?.since != null ? <> · <Elapsed since={narrateJob.since} /></> : null}
              </p>
              <div style={{ width: 320 }}><SmoothProgress value={narrateJob?.job.progress ?? 0} remaining={narrateJob?.job.remaining} indeterminate /></div>
            </>
          )}
          {!narrateError && <p className="hint">This takes a while the first time. Later, only passages whose text changed are spoken again.</p>}
          {state.issues.filter((i) => i.level === 'error').length > 0 && <div style={{ width: 'min(520px, 100%)' }}><CheckPanel issues={state.issues} layout={[]} tl={null} onGo={() => null} /></div>}
        </div>
      )}
      {draggingFile && <div className="drop-overlay"><Icon name="upload" size={40} /><span>Drop .html, .zip, or plan.json to upload a new version</span></div>}
      {upload && <UploadDialog lessonId={id} upload={upload} onClose={() => setUpload(null)} onApplied={(s) => { setDrafts({}); setState(s); setNarrateJob(anchorJob(s.narrating)); setVersion((v) => v + 1); }} />}
      {packOpen && <DirectionPackDialog id={id} onClose={() => setPackOpen(false)} onStaged={(diff) => setUpload(diff)} />}
      {exporting && <ExportDialog id={id} state={state} layout={report.layout} notes={reviewNotes} onClose={() => setExporting(false)} />}
      {reviewOpen && tl && (
        <ReviewModal lessonId={id} version={tl.inputs} tl={tl} clock={clock}
          notes={reviewNotes} onChangeNotes={setReviewNotes}
          onExport={() => setExporting(true)} onClose={() => setReviewOpen(false)} />
      )}
      {settingsOpen && <SettingsDialog onClose={() => setSettingsOpen(false)} />}
      {shortcutsOpen && <ShortcutsModal onClose={() => setShortcutsOpen(false)} />}
      {confirmLeave && (
        <ConfirmModal title="Unsaved narration edits" danger confirmLabel="Discard & leave" cancelLabel="Stay"
          message={<>You have unapplied narration edits on {dirtySlideIndices.map((i) => `Slide ${i + 1}`).join(', ')}. Leave without applying them?</>}
          onConfirm={() => { setConfirmLeave(false); setDrafts({}); navigate('/'); }}
          onCancel={() => setConfirmLeave(false)} />
      )}
      {say && slide && <PronunciationDialog lessonId={id} word={say} voice={slide.voice} onClose={() => setSay(null)} />}
    </div>
  );
}

function ModeButton({ tab, current, set, icon, title, children }: {
  tab: Tab; current: Tab; set: (t: Tab) => void; icon: string; title?: string; children: React.ReactNode;
}) {
  return (
    <button type="button" className={current === tab ? 'active' : ''} aria-pressed={current === tab} title={title} onClick={() => set(tab)}>
      <Icon name={icon} size={15} />{children}
    </button>
  );
}

/** "3 · Four rules on the floor · click 2 of 4" */
function StageCrumb({ clock, slide }: { clock: Clock; slide: SlideTimeline | undefined }) {
  const clicks = slide ? slide.cues.filter((c) => c.kind === 'click') : [];
  const done = useClock(clock, (c) => clicks.filter((x) => x.time <= c.t).length);
  if (!slide) return null;
  return (
    <span className="crumb">
      <b>{slide.number}</b><span>{slide.title || `Slide ${slide.number}`}</span>
      {clicks.length > 0 && <span className="muted">· click {done} of {clicks.length}</span>}
    </span>
  );
}

function Player({ clock, tl, current, playing, loop, setLoop }: {
  clock: Clock; tl: NonNullable<LessonState['timeline']>; current: number; playing: boolean;
  loop: [number, number] | null; setLoop: (r: [number, number] | null) => void;
}) {
  const t = useClock(clock, (c) => Math.floor(c.t * 10) / 10);
  const rate = useClock(clock, (c) => c.playbackRate);
  const muted = useClock(clock, (c) => c.muted);
  const s = tl.slides[current];
  const looping = !!loop && !!s && Math.abs(loop[0] - s.start) < 0.01 && Math.abs(loop[1] - (s.start + s.duration)) < 0.01;
  const cycleRate = () => {
    const idx = PLAYBACK_RATES.indexOf(rate as (typeof PLAYBACK_RATES)[number]);
    clock.setPlaybackRate(PLAYBACK_RATES[(idx + 1) % PLAYBACK_RATES.length]);
  };
  return (
    <div className="player">
      <Button icon={playing ? 'pause' : 'play'} variant="primary" className="play tip-up" tip={playing ? 'Pause · Space' : 'Play · Space'}
        onClick={() => clock.toggle()} />
      <span className="clock">{fmtTime(t, true)} <span className="muted">/ {fmtTime(tl.duration)}</span></span>
      <span className="vs" />
      <Button icon="prev" variant="ghost" small className="tip-up" tip="Previous slide · Page Up"
        onClick={() => clock.seek(tl.slides[Math.max(0, (clock.t - tl.slides[current].start > 0.5 ? current : current - 1))].start)} />
      <Button icon="next" variant="ghost" small className="tip-up" tip="Next slide · Page Down" disabled={!tl.slides[current + 1]}
        onClick={() => tl.slides[current + 1] && clock.seek(tl.slides[current + 1].start)} />
      <Button icon="repeat" variant="ghost" small className={`tip-up${looping ? ' on' : ''}`} tip={looping ? 'Stop looping' : 'Loop this slide'}
        aria-pressed={looping} onClick={() => setLoop(looping || !s ? null : [s.start, s.start + s.duration])} />
      <span className="vs" />
      <Button variant="ghost" small className={`tip-up rate-btn${rate !== 1 ? ' on' : ''}`} tip="Preview playback speed" onClick={cycleRate}>{rate}×</Button>
      <Button icon={muted ? 'mute' : 'volume'} variant="ghost" small className={`tip-up${muted ? ' on' : ''}`} tip={muted ? 'Unmute · M' : 'Mute · M'}
        aria-pressed={muted} onClick={() => clock.toggleMute()} />
    </div>
  );
}

/** Quick settings for the element selected in the preview. */
function ElementTools({ el, slide, clock, onEdit, onClose }: {
  el: AnimElement | null; slide: SlideTimeline; clock: Clock; onEdit: (cmd: EditCommand) => Promise<boolean>; onClose: () => void;
}) {
  if (!el) {
    return (
      <>
        <span className="el-name">Selected</span>
        <span className="el-at"><small>Not animated.</small>Double-click text to edit, or click a word below to show it there.</span>
        <span className="vsep" />
        <Button icon="close" variant="ghost" small tip="Deselect · Esc" onClick={onClose} />
      </>
    );
  }
  const enter = el.events.find((e) => e.type === 'enter');
  const mark = (slide.marks ?? []).find((m) => m.key === el.key);
  const at = el.step ? `step ${el.step}` : enter?.cue != null ? `[show]` : enter ? 'slide start' : null;
  return (
    <>
      <span className={`el-name${el.id ? ' id' : ''}`} title={`<${el.tag}${el.id ? ` id="${el.id}"` : ''}> ${el.label}`}>{el.id ? `#${el.id}` : el.label}</span>
      <label className="el-field">Enters
        <select value={el.enter} onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'enter', value: e.target.value })}>
          {EFFECTS.map((f) => <option key={f}>{f}</option>)}
        </select>
      </label>
      {at && <span className="el-at"><small>at</small>{at}</span>}
      {mark && (
        <label className="el-field">Mark
          <select value={mark.style} onChange={(e) => onEdit({ op: 'setElementAttr', key: el.key, name: 'mark', value: e.target.value })}>
            {MARK_STYLES.map((m) => <option key={m}>{m}</option>)}
          </select>
        </label>
      )}
      {enter && (
        <Button icon="play" variant="ghost" small tip="Preview entrance"
          onClick={() => clock.playSegment(Math.max(slide.start, enter.start - 0.35), Math.min(slide.start + slide.duration, enter.start + (enter.span ?? enter.duration) + 0.7))} />
      )}
      <span className="vsep" />
      <Button icon="close" variant="ghost" small tip="Deselect · Esc" onClick={onClose} />
    </>
  );
}
