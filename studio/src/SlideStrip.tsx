import { useEffect, useRef, useState } from 'react';
import { urls } from './api';
import type { Clock } from './clock';
import { useClock } from './clock';
import { fmtTime } from './timelineMath';
import type { EditCommand, Issue, LayoutIssue, LessonState, SlideTimeline, Timeline } from './types';
import { TRANSITIONS } from './types';
import { Icon, MenuItem, Popover } from './ui';

/** Problems per slide number: 'bad' (an error, the video can't be rendered) or 'warn'. */
export function slideFlags(tl: Timeline, issues: Issue[], layout: LayoutIssue[]): Record<number, 'bad' | 'warn'> {
  const out: Record<number, 'bad' | 'warn'> = {};
  const add = (n: number, level: 'bad' | 'warn') => { if (out[n] !== 'bad') out[n] = level; };
  for (const s of tl.slides) if (s.error) add(s.number, 'bad');
  for (const i of issues) if (i.slide && i.kind !== 'terms') add(i.slide, i.level === 'error' ? 'bad' : 'warn');
  for (const l of layout) add(l.slide + 1, 'warn');
  return out;
}

export function transitionText(s: SlideTimeline): string {
  if (!s.transition || s.transition.effect === 'none') return 'Cut';
  const label = TRANSITIONS.find((t) => t.id === s.transition!.effect)?.label ?? s.transition.effect;
  return `${label} · ${s.transition.duration.toFixed(1)} s`;
}

/** The slides as pictures, with transitions, drag-to-reorder, duplicate, skip and delete. */
export function SlideStrip({ lessonId, tl, state, flags, clock, current, thumbs, busy, onPick, onTransition, onEdit }: {
  lessonId: string; tl: Timeline; state: LessonState; flags: Record<number, 'bad' | 'warn'>; clock: Clock; current: number;
  thumbs: number | null; busy?: boolean; onPick: (i: number) => void; onTransition: (i: number) => void;
  onEdit: (cmd: EditCommand) => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  const [dragFrom, setDragFrom] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState<number | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; index: number } | null>(null);
  useEffect(() => {
    list.current?.querySelector('.sl.current')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [current]);
  const lessonEffect = state.transition ?? 'none';
  const activeCount = tl.slides.filter((s) => !s.skipped).length;

  const openMenu = (e: React.MouseEvent, index: number) => {
    e.preventDefault();
    e.stopPropagation();
    setMenu({ x: e.clientX, y: e.clientY, index });
  };

  const menuSlide = menu ? tl.slides[menu.index] : null;

  return (
    <aside className="panel strip" aria-label="Slides">
      <div className="strip-head">
        <h3>Slides</h3>
        <span className="muted" title={activeCount < tl.slides.length ? `${activeCount} active, ${tl.slides.length - activeCount} skipped` : undefined}>
          {activeCount < tl.slides.length ? `${activeCount}/${tl.slides.length}` : tl.slides.length}
        </span>
        <div className="grow" />
        <span className="mono muted">{fmtTime(tl.duration)}</span>
      </div>
      <div className="strip-list" ref={list}>
        {tl.slides.map((s, i) => (
          <div key={i}
            className={`sl-wrap${dragOver === i && dragFrom !== null && dragFrom !== i ? ' drop-target' : ''}`}
            draggable={!busy}
            onDragStart={(e) => { setDragFrom(i); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(i)); }}
            onDragOver={(e) => { if (dragFrom !== null) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; setDragOver(i); } }}
            onDragLeave={() => { if (dragOver === i) setDragOver(null); }}
            onDrop={(e) => {
              e.preventDefault();
              if (dragFrom !== null && dragFrom !== i && !busy) onEdit({ op: 'moveSlide', from: dragFrom, to: i });
              setDragFrom(null); setDragOver(null);
            }}
            onDragEnd={() => { setDragFrom(null); setDragOver(null); }}>
            {i > 0 && !s.skipped && (
              <div className={`sl-link${(s.transition?.effect ?? 'none') !== lessonEffect ? ' custom' : ''}`}>
                <button type="button" title={`Transition into slide ${s.number}. Click to change.`} onClick={() => onTransition(i)}>
                  <Icon name="transition" size={11} /><span>{transitionText(s)}</span>
                </button>
              </div>
            )}
            <div className={`sl-row${s.skipped ? ' skipped' : ''}`} onContextMenu={(e) => openMenu(e, i)}>
              <button type="button" className={`sl${i === current ? ' current' : ''}${s.skipped ? ' skipped' : ''}`}
                onClick={() => onPick(i)} aria-current={i === current ? 'step' : undefined}
                title={`Slide ${s.number}: ${s.title}${s.skipped ? ' (skipped in video)' : ''} · Drag to reorder, right-click for options`}>
                <span className="sl-n">{s.number}</span>
                <span style={{ minWidth: 0 }}>
                  <span className="thumb" style={{ display: 'block' }}>
                    {thumbs ? <img src={urls.slideThumb(lessonId, s.number, thumbs)} alt="" loading="lazy" />
                      : <span className="thumb-text"><span>{s.title || `Slide ${s.number}`}</span></span>}
                    {s.skipped && <span className="sl-skip-badge">Skipped</span>}
                    {!s.skipped && flags[s.number] && <span className={`sl-flag ${flags[s.number]}`}><Icon name={flags[s.number] === 'bad' ? 'error' : 'warn'} size={11} /></span>}
                    {i === current && !s.skipped && <Played clock={clock} s={s} />}
                  </span>
                  <span className="sl-cap"><span>{s.title || `Slide ${s.number}`}</span><span className="mono">{s.skipped ? 'skip' : fmtTime(s.duration)}</span></span>
                </span>
              </button>
              <button type="button" className="sl-more" aria-label={`Slide ${s.number} actions`} title="Slide actions"
                onClick={(e) => openMenu(e, i)}>⋯</button>
            </div>
          </div>
        ))}
      </div>
      {menu && menuSlide && (
        <Popover x={menu.x} y={menu.y} onClose={() => setMenu(null)}>
          <MenuItem disabled={busy} onClick={() => { setMenu(null); onEdit({ op: 'setSlideAttr', slide: menu.index, name: 'skip', value: menuSlide.skipped ? null : 'true' }); }}>
            {menuSlide.skipped ? 'Include in video' : 'Skip in video'}
          </MenuItem>
          <MenuItem disabled={busy} onClick={() => { setMenu(null); onEdit({ op: 'duplicateSlide', slide: menu.index }); }}>
            Duplicate slide
          </MenuItem>
          {menu.index > 0 && (
            <MenuItem disabled={busy} onClick={() => { setMenu(null); onEdit({ op: 'moveSlide', from: menu.index, to: menu.index - 1 }); }}>
              Move up
            </MenuItem>
          )}
          {menu.index < tl.slides.length - 1 && (
            <MenuItem disabled={busy} onClick={() => { setMenu(null); onEdit({ op: 'moveSlide', from: menu.index, to: menu.index + 1 }); }}>
              Move down
            </MenuItem>
          )}
          <MenuItem danger disabled={busy || tl.slides.length <= 1} onClick={() => {
            setMenu(null);
            if (window.confirm(`Delete slide ${menuSlide.number} (“${menuSlide.title}”)? You can undo this.`)) {
              onEdit({ op: 'deleteSlide', slide: menu.index });
            }
          }}>
            Delete slide
          </MenuItem>
        </Popover>
      )}
    </aside>
  );
}

function Played({ clock, s }: { clock: Clock; s: SlideTimeline }) {
  const p = useClock(clock, (c) => Math.round(Math.max(0, Math.min(1, (c.t - s.start) / Math.max(s.duration, 0.01))) * 200) / 200);
  return <span className="sl-played"><i style={{ width: `${p * 100}%` }} /></span>;
}
