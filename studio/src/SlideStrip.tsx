import { useEffect, useRef } from 'react';
import { urls } from './api';
import type { Clock } from './clock';
import { useClock } from './clock';
import { fmtTime } from './timelineMath';
import type { Issue, LayoutIssue, LessonState, SlideTimeline, Timeline } from './types';
import { TRANSITIONS } from './types';
import { Icon } from './ui';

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

/** The slides as pictures, with the transition between each pair. Click to go there. */
export function SlideStrip({ lessonId, tl, state, flags, clock, current, thumbs, onPick, onTransition }: {
  lessonId: string; tl: Timeline; state: LessonState; flags: Record<number, 'bad' | 'warn'>; clock: Clock; current: number;
  thumbs: number | null; onPick: (i: number) => void; onTransition: (i: number) => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    list.current?.querySelector('.sl.current')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [current]);
  const lessonEffect = state.transition ?? 'none';
  return (
    <aside className="panel strip" aria-label="Slides">
      <div className="strip-head"><h3>Slides</h3><span className="muted">{tl.slides.length}</span><div className="grow" /><span className="mono muted">{fmtTime(tl.duration)}</span></div>
      <div className="strip-list" ref={list}>
        {tl.slides.map((s, i) => (
          <div key={i}>
            {i > 0 && (
              <div className={`sl-link${(s.transition?.effect ?? 'none') !== lessonEffect ? ' custom' : ''}`}>
                <button type="button" title={`Transition into slide ${s.number}. Click to change.`} onClick={() => onTransition(i)}>
                  <Icon name="transition" size={11} /><span>{transitionText(s)}</span>
                </button>
              </div>
            )}
            <button type="button" className={`sl${i === current ? ' current' : ''}`} onClick={() => onPick(i)} aria-current={i === current ? 'step' : undefined}
              title={`Slide ${s.number}: ${s.title}`}>
              <span className="sl-n">{s.number}</span>
              <span style={{ minWidth: 0 }}>
                <span className="thumb" style={{ display: 'block' }}>
                  {thumbs ? <img src={urls.slideThumb(lessonId, s.number, thumbs)} alt="" loading="lazy" />
                    : <span className="thumb-text"><span>{s.title || `Slide ${s.number}`}</span></span>}
                  {flags[s.number] && <span className={`sl-flag ${flags[s.number]}`}><Icon name={flags[s.number] === 'bad' ? 'error' : 'warn'} size={11} /></span>}
                  {i === current && <Played clock={clock} s={s} />}
                </span>
                <span className="sl-cap"><span>{s.title || `Slide ${s.number}`}</span><span className="mono">{fmtTime(s.duration)}</span></span>
              </span>
            </button>
          </div>
        ))}
      </div>
    </aside>
  );
}

function Played({ clock, s }: { clock: Clock; s: SlideTimeline }) {
  const p = useClock(clock, (c) => Math.round(Math.max(0, Math.min(1, (c.t - s.start) / Math.max(s.duration, 0.01))) * 200) / 200);
  return <span className="sl-played"><i style={{ width: `${p * 100}%` }} /></span>;
}
