import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, urls } from './api';
import { ImportDeckDialog } from './DeckDialogs';
import { useServerEvents } from './events';
import { navigate } from './nav';
import { SettingsDialog } from './Settings';
import { fmtTime } from './timelineMath';
import type { LessonSummary } from './types';
import { Button, ConfirmModal, Icon, MenuItem, Popover, Progress, Seg, Spinner, ThemeButton, timeAgo, toast } from './ui';

type Filter = 'all' | 'rendered' | 'unrendered' | 'working';
export type SortKey = 'recent' | 'title' | 'duration';

/** Where a lesson stands: being worked on, rendered (and whether it changed since), or not rendered yet. */
export function lessonStatus(l: LessonSummary): 'working' | 'rendered' | 'changed' | 'unrendered' {
  if (l.busy) return 'working';
  if (!l.lastRender) return 'unrendered';
  return l.updated > l.lastRender.created + 1 ? 'changed' : 'rendered';
}

export function filterLessons(lessons: LessonSummary[], filter: Filter, query: string): LessonSummary[] {
  const q = query.trim().toLowerCase();
  return lessons.filter((l) => {
    if (q && !l.title.toLowerCase().includes(q) && !l.id.includes(q)) return false;
    const s = lessonStatus(l);
    if (filter === 'rendered') return s === 'rendered' || s === 'changed';
    if (filter === 'unrendered') return s === 'unrendered' || s === 'changed';
    if (filter === 'working') return s === 'working';
    return true;
  });
}

export function sortLessons(lessons: LessonSummary[], sort: SortKey): LessonSummary[] {
  const list = [...lessons];
  if (sort === 'title') return list.sort((a, b) => a.title.localeCompare(b.title, undefined, { sensitivity: 'base' }));
  if (sort === 'duration') return list.sort((a, b) => (b.duration ?? -1) - (a.duration ?? -1) || b.updated - a.updated);
  return list.sort((a, b) => b.updated - a.updated);
}

const open = (l: LessonSummary) => navigate(`/lesson/${encodeURIComponent(l.id)}`);

export function Library() {
  const [lessons, setLessons] = useState<LessonSummary[] | null>(null);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [deckImport, setDeckImport] = useState<{ pptx?: File | null; pdf?: File | null; fonts?: File[] } | null>(null);
  const [settings, setSettings] = useState(false);
  const [menu, setMenu] = useState<{ x: number; y: number; lesson: LessonSummary } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<LessonSummary | null>(null);
  const [filter, setFilter] = useState<Filter>('all');
  const [sort, setSort] = useState<SortKey>('recent');
  const [query, setQuery] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const search = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    api.lessons().then(setLessons).catch((e) => toast(e.message, 'error'));
  }, []);
  useEffect(() => {
    load();
    api.status().then((s) => setStatus(s.tts)).catch(() => setStatus({ ok: false, text: 'Server not reachable' }));
  }, [load]);
  useServerEvents((e) => {
    if (e.type === 'lesson' || (e.type === 'job' && ['done', 'failed', 'cancelled', 'running'].includes(e.job.status))) load();
  });
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key === '/' && !(e.target as HTMLElement).closest('input, textarea, select')) { e.preventDefault(); search.current?.focus(); }
    };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, []);

  const importFile = async (file: File) => {
    setBusy(true);
    try {
      const { id } = await api.create(file);
      navigate(`/lesson/${encodeURIComponent(id)}`);
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const remove = async (l: LessonSummary) => {
    setConfirmDelete(null);
    try {
      await api.remove(l.id);
      toast(`Deleted “${l.title}”.`);
      load();
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };

  const counts = useMemo(() => {
    const all = lessons ?? [];
    return {
      all: all.length,
      rendered: filterLessons(all, 'rendered', '').length,
      unrendered: filterLessons(all, 'unrendered', '').length,
      working: filterLessons(all, 'working', '').length,
    };
  }, [lessons]);
  const shown = useMemo(() => (lessons ? sortLessons(filterLessons(lessons, filter, query), sort) : []), [lessons, filter, query, sort]);
  const total = (lessons ?? []).reduce((t, l) => t + (l.duration ?? 0), 0);
  const recent = useMemo(() => (lessons?.length ? sortLessons(lessons, 'recent')[0] : undefined), [lessons]);
  const pick = () => input.current?.click();

  return (
    <div className="library"
      onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setDragging(true); } }}
      onDragLeave={(e) => { if (!e.relatedTarget || !(e.currentTarget as Node).contains(e.relatedTarget as Node)) setDragging(false); }}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const files = Array.from(e.dataTransfer.files);
        if (!files.length) return;
        const pptx = files.find((f) => /\.pptx$/i.test(f.name)) ?? null;
        const pdf = files.find((f) => /\.pdf$/i.test(f.name)) ?? null;
        const fonts = files.filter((f) => /\.(ttf|otf|woff2?)$/i.test(f.name));
        if (pptx || pdf) {
          setDeckImport({ pptx, pdf, fonts });
          return;
        }
        importFile(files[0]);
      }}>
      <header className="topbar">
        <div className="brand"><img src="/favicon.svg" className="brand-logo" width={30} height={30} alt="" />Eumolpus <span className="muted" style={{ fontWeight: 400 }}>Studio</span></div>
        <div className="tb-right">
          {status && (
            <span className={`status-pill ${status.ok ? 'ok' : 'bad'}`} title={status.text}>
              <span className="dot" />{status.ok ? 'Kokoro ready' : status.text}
            </span>
          )}
          <ThemeButton />
          <Button icon="settings" variant="ghost" tip="Settings: voice, pronunciations, storage" className="tip-left" onClick={() => setSettings(true)} />
        </div>
      </header>

      <main className="library-main">
        <div className="lib-head">
          <div>
            <h1>Lessons</h1>
            <p>{lessons === null ? 'Loading…' : `${lessons.length} lesson${lessons.length === 1 ? '' : 's'}${total ? ` · ${fmtTime(total)} of narrated video` : ''}`}</p>
          </div>
          <div className="grow" />
          {!!lessons?.length && (
            <label className="search">
              <Icon name="search" size={15} />
              <input ref={search} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search" aria-label="Search lessons"
                onKeyDown={(e) => { if (e.key === 'Escape') { setQuery(''); e.currentTarget.blur(); } }} />
              {query ? (
                <button type="button" className="search-clear" aria-label="Clear search" onClick={() => { setQuery(''); search.current?.focus(); }}>
                  <Icon name="close" size={13} />
                </button>
              ) : <span className="kbd">/</span>}
            </label>
          )}
          <Button icon="layers" disabled={busy} onClick={() => setDeckImport({})}>Import PPTX / PDF</Button>
          <Button variant="primary" icon="plus" disabled={busy} onClick={pick}>{busy ? 'Importing…' : 'Import lesson'}</Button>
          <input ref={input} type="file" accept=".html,.htm,.zip" hidden
            onChange={(e) => { const f = e.target.files?.[0]; if (f) importFile(f); e.target.value = ''; }} />
        </div>

        {recent && !query && filter === 'all' && (
          <section className="resume" onClick={() => open(recent)} role="link" tabIndex={0}
            onKeyDown={(e) => { if (e.key === 'Enter') open(recent); }} aria-label={`Continue with ${recent.title}`}>
            <Thumb lesson={recent} />
            <div style={{ minWidth: 0 }}>
              <span className="eyebrow">Continue where you left off</span>
              <h2>{recent.title}</h2>
              <p>{describe(recent)}</p>
            </div>
            <Button variant="primary" onClick={(e) => { e.stopPropagation(); open(recent); }}>Open editor <Icon name="arrow" size={15} /></Button>
          </section>
        )}

        {lessons === null ? null : (
          <>
            {lessons.length > 0 && (
              <div className="lib-bar">
                <h2>All lessons</h2>
                <div className="grow" />
                {lessons.length > 1 && (
                  <label className="lib-sort" title="Sort lessons">
                    <Icon name="sort" size={14} />
                    <select value={sort} aria-label="Sort lessons" onChange={(e) => setSort(e.target.value as SortKey)}>
                      <option value="recent">Recently edited</option>
                      <option value="title">Title A–Z</option>
                      <option value="duration">Longest first</option>
                    </select>
                  </label>
                )}
                <Seg value={filter} onChange={setFilter} label="Show" options={[
                  { value: 'all', label: `All · ${counts.all}` },
                  { value: 'rendered', label: `Rendered · ${counts.rendered}` },
                  { value: 'unrendered', label: `Not rendered · ${counts.unrendered}`, title: 'No video yet, or changed since the last one' },
                  { value: 'working', label: `Working · ${counts.working}` },
                ]} />
              </div>
            )}
            <div className="cards">
              {!query && filter === 'all' && (
                <button type="button" className="import-tile" onClick={pick}>
                  <span className="ico"><Icon name="upload" size={20} /></span>
                  <b>{busy ? 'Importing…' : 'Drop a lesson or deck here'}</b>
                  <small>Drop <code>.html</code> / <code>.zip</code>, or drop PowerPoint <code>.pptx</code> + <code>.pdf</code> to build a Copilot Direction Pack.</small>
                </button>
              )}
              {shown.map((l) => (
                <article key={l.id} className="card" onClick={() => open(l)}>
                  <Thumb lesson={l} hover />
                  <div className="card-body">
                    <div className="card-title">
                      <h3 title={l.title}>{l.title}</h3>
                      <Button icon="more" variant="ghost" small tip="More" className="tip-left"
                        onClick={(e) => { e.stopPropagation(); setMenu({ x: e.clientX, y: e.clientY, lesson: l }); }} />
                    </div>
                    <div className="card-meta">{l.slides ?? '?'} slide{l.slides === 1 ? '' : 's'} · edited {timeAgo(l.updated)}</div>
                    <StatusLine lesson={l} />
                  </div>
                </article>
              ))}
            </div>
            {lessons.length === 0 && (
              <div className="empty">
                <h2>No lessons yet</h2>
                <p className="muted">Create one with the Copilot agent, or try the example in <code>examples/forklift-safety</code>.</p>
              </div>
            )}
            {lessons.length > 0 && shown.length === 0 && (query || filter !== 'all') && (
              <div className="empty">
                <h2>Nothing found</h2>
                <p className="muted">No lesson matches{query ? ` “${query}”` : ''}{filter !== 'all' ? ' in this filter' : ''}.</p>
                <Button small onClick={() => { setQuery(''); setFilter('all'); }}>Show all lessons</Button>
              </div>
            )}
          </>
        )}
      </main>
      {dragging && <div className="drop-overlay"><Icon name="upload" size={40} /><span>Drop .html, .zip, .pptx, or .pdf to import</span></div>}
      {menu && (
        <Popover x={menu.x} y={menu.y} onClose={() => setMenu(null)}>
          <MenuItem onClick={() => { open(menu.lesson); setMenu(null); }}>Open editor</MenuItem>
          <div className="menu-sep" />
          <MenuItem onClick={() => { window.location.href = urls.download(menu.lesson.id); setMenu(null); }}>Download HTML</MenuItem>
          <MenuItem onClick={() => { window.location.href = urls.download(menu.lesson.id, true); setMenu(null); }}>Download as zip</MenuItem>
          <div className="menu-sep" />
          <MenuItem danger onClick={() => { setConfirmDelete(menu.lesson); setMenu(null); }}>Delete…</MenuItem>
        </Popover>
      )}
      {confirmDelete && (
        <ConfirmModal title="Delete lesson" danger confirmLabel="Delete lesson"
          message={<>Delete <strong>{confirmDelete.title}</strong> and all of its rendered videos? This cannot be undone.</>}
          onConfirm={() => remove(confirmDelete)} onCancel={() => setConfirmDelete(null)} />
      )}
      {deckImport && (
        <ImportDeckDialog
          initialPptx={deckImport.pptx ?? null}
          initialPdf={deckImport.pdf ?? null}
          initialFonts={deckImport.fonts ?? []}
          onClose={() => setDeckImport(null)}
        />
      )}
      {settings && <SettingsDialog onClose={() => setSettings(false)} />}
    </div>
  );
}

function describe(l: LessonSummary): string {
  const parts = [`${l.slides ?? '?'} slides`];
  if (l.duration != null) parts.push(fmtTime(l.duration));
  parts.push(`edited ${timeAgo(l.updated)}`);
  const s = lessonStatus(l);
  if (s === 'changed') parts.push('changed since the last video');
  if (s === 'unrendered') parts.push('no video yet');
  return parts.join(' · ');
}

function Thumb({ lesson: l, hover }: { lesson: LessonSummary; hover?: boolean }) {
  return (
    <div className="thumb">
      {l.thumbnail ? <img src={urls.thumbnail(l.id, l.updated)} alt="" loading="lazy" /> : <div className="thumb-empty"><Icon name="film" size={28} /></div>}
      {l.duration != null && <span className="dur">{fmtTime(l.duration)}</span>}
      {hover && <span className="hover"><span><Icon name="pen" size={14} /> Open</span></span>}
    </div>
  );
}

function StatusLine({ lesson: l }: { lesson: LessonSummary }) {
  const s = lessonStatus(l);
  if (s === 'working' && l.busy) {
    return (
      <div className="card-foot">
        <span className="pill busy"><Spinner size={10} />{l.busy.kind === 'render' ? 'Rendering' : 'Narrating'}</span>
        <div className="grow"><Progress value={l.busy.progress} /></div>
        <span className="mono muted" style={{ fontSize: 11 }}>{Math.round(l.busy.progress * 100)}%</span>
      </div>
    );
  }
  return (
    <div className="card-foot">
      {s === 'unrendered' ? <span className="pill">No video yet</span> : <span className="pill ok" title={`Last video: ${timeAgo(l.lastRender!.created)}`}><Icon name="check" size={12} />Rendered</span>}
      {s === 'changed' && <span className="pill warn" title="Edited after the last video was rendered">Changed since</span>}
    </div>
  );
}
