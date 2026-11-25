import { useCallback, useEffect, useRef, useState } from 'react';
import { api, urls } from './api';
import { useServerEvents } from './events';
import { navigate } from './nav';
import { SettingsDialog } from './Settings';
import { fmtTime } from './timelineMath';
import type { LessonSummary } from './types';
import { Button, Icon, Popover, MenuItem, Progress, timeAgo, toast } from './ui';

export function Library() {
  const [lessons, setLessons] = useState<LessonSummary[] | null>(null);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [settings, setSettings] = useState(false);
  const [menu, setMenu] = useState<{ x: number; y: number; lesson: LessonSummary } | null>(null);
  const input = useRef<HTMLInputElement>(null);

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
    setMenu(null);
    if (!window.confirm(`Delete "${l.title}" with all its renders? This cannot be undone.`)) return;
    try {
      await api.remove(l.id);
      load();
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };

  return (
    <div className={`library${dragging ? ' dragging' : ''}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={(e) => { if (e.currentTarget === e.target) setDragging(false); }}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const f = e.dataTransfer.files[0];
        if (f) importFile(f);
      }}>
      <header className="topbar">
        <div className="brand"><img src="/favicon.svg" alt="" width={26} height={26} /> SlideSync <span>Studio</span></div>
        <div className="topbar-spacer" />
        {status && (
          <span className={`status-pill ${status.ok ? 'ok' : 'bad'}`} title={status.text}>
            <span className="dot" />{status.ok ? 'Voice ready' : status.text}
          </span>
        )}
        <Button icon="settings" variant="ghost" onClick={() => setSettings(true)} aria-label="Settings" />
      </header>

      <main className="library-main">
        <section className="dropzone" onClick={() => input.current?.click()} role="button" tabIndex={0}
          onKeyDown={(e) => { if (e.key === 'Enter') input.current?.click(); }}>
          <Icon name="upload" size={28} />
          <div>
            <strong>{busy ? 'Importing…' : 'Drop a lesson here'}</strong>
            <p>An <code>.html</code> file, or a <code>.zip</code> with the HTML and its images. SlideSync voices it right away.</p>
          </div>
          <input ref={input} type="file" accept=".html,.htm,.zip" hidden
            onChange={(e) => { const f = e.target.files?.[0]; if (f) importFile(f); e.target.value = ''; }} />
        </section>

        {lessons === null ? <p className="muted">Loading…</p> : lessons.length === 0 ? (
          <div className="empty">
            <h2>No lessons yet</h2>
            <p>Create one with the Copilot agent, or try the example in <code>examples/forklift-safety</code>.</p>
          </div>
        ) : (
          <div className="cards">
            {lessons.map((l) => (
              <article key={l.id} className="card" onClick={() => navigate(`/lesson/${encodeURIComponent(l.id)}`)}>
                <div className="card-thumb">
                  {l.thumbnail ? <img src={urls.thumbnail(l.id, l.updated)} alt="" /> : <div className="thumb-empty"><Icon name="film" size={32} /></div>}
                  {l.duration != null && <span className="card-duration">{fmtTime(l.duration)}</span>}
                </div>
                <div className="card-body">
                  <div className="card-title">
                    <h3>{l.title}</h3>
                    <Button icon="more" variant="ghost" small aria-label="More"
                      onClick={(e) => { e.stopPropagation(); setMenu({ x: e.clientX, y: e.clientY, lesson: l }); }} />
                  </div>
                  <p className="muted">
                    {l.slides ?? '?'} slides · edited {timeAgo(l.updated)}
                    {l.lastRender ? ` · rendered ${timeAgo(l.lastRender.created)}` : ''}
                  </p>
                  {l.busy && (
                    <div className="card-busy">
                      <span>{l.busy.kind === 'render' ? 'Rendering' : 'Narrating'}… {Math.round(l.busy.progress * 100)}%</span>
                      <Progress value={l.busy.progress} />
                    </div>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </main>
      {dragging && <div className="drop-overlay"><Icon name="upload" size={40} /><span>Drop to import</span></div>}
      {menu && (
        <Popover x={menu.x} y={menu.y} onClose={() => setMenu(null)}>
          <MenuItem onClick={() => { window.location.href = urls.download(menu.lesson.id); setMenu(null); }}>Download HTML</MenuItem>
          <MenuItem onClick={() => { window.location.href = urls.download(menu.lesson.id, true); setMenu(null); }}>Download as zip</MenuItem>
          <MenuItem danger onClick={() => remove(menu.lesson)}>Delete…</MenuItem>
        </Popover>
      )}
      {settings && <SettingsDialog onClose={() => setSettings(false)} />}
    </div>
  );
}
