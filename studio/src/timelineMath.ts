// Pure helpers for the timeline: positions, snapping and drag results. Unit-tested.
import type { Cue, SlideTimeline, Timeline, Word } from './types';

export function slideAt(tl: Timeline, t: number): number {
  for (let i = tl.slides.length - 1; i >= 0; i--) if (t >= tl.slides[i].start - 1e-6) return i;
  return 0;
}

export function spokenWords(s: SlideTimeline): { word: Word; index: number }[] {
  return s.words.map((word, index) => ({ word, index })).filter((w) => !w.word.p);
}

/** The spoken word whose start is closest to `t` (within the slide). */
export function nearestWord(s: SlideTimeline, t: number): number | null {
  let best: number | null = null;
  let dist = Infinity;
  for (const { word, index } of spokenWords(s)) {
    const d = Math.abs(word.start - t);
    if (d < dist) { dist = d; best = index; }
  }
  return best;
}

/** Index of the word playing at time t (or the last one before it). */
export function wordAt(s: SlideTimeline, t: number): number | null {
  let found: number | null = null;
  for (const { word, index } of spokenWords(s)) {
    if (word.start <= t) found = index;
    else break;
  }
  return found;
}

export interface CueDrop {
  word: number | null;
  offset: number;
  time: number;
}

/**
 * Where a dragged cue lands. Snapping: on the nearest word, offset 0 (the cue then fires
 * `clickLead` before the word, as every cue does). Free (Alt): on the nearest word, with the
 * offset that puts it exactly at `t`.
 */
export function dropCue(s: SlideTimeline, t: number, clickLead: number, free: boolean): CueDrop | null {
  const words = spokenWords(s);
  if (!words.length) return null;
  const w = nearestWord(s, t + clickLead);
  if (w === null) return null;
  const anchor = s.words[w].start - clickLead;
  if (!free) return { word: w, offset: 0, time: anchor };
  const offset = Math.max(-10, Math.min(10, Math.round((t - anchor) * 100) / 100));
  return { word: w, offset, time: anchor + offset };
}

/** The cue time a cue would have on its own word with no offset (where its diamond snaps). */
export function cueAnchor(s: SlideTimeline, cue: Cue, clickLead: number): number {
  return cue.word !== null ? s.words[cue.word].start - clickLead : cue.time - cue.offset;
}

/** Can click cue `i` move to time t without passing its neighbours? */
export function clickOrderOk(s: SlideTimeline, i: number, t: number): boolean {
  const clicks = s.cues.map((c, k) => ({ c, k })).filter((x) => x.c.kind === 'click');
  const pos = clicks.findIndex((x) => x.k === i);
  if (pos < 0) return true;
  const prev = clicks[pos - 1];
  const next = clicks[pos + 1];
  return (!prev || t >= prev.c.time - 1e-6) && (!next || t <= next.c.time + 1e-6);
}

/** Gap between word `w` and the one before it, where a pause can be inserted. */
export function gapBefore(s: SlideTimeline, w: number): number {
  const prev = spokenWords(s).filter((x) => x.index < w).pop();
  return prev ? s.words[w].start - prev.word.end : s.words[w].start - s.start;
}

export function niceStep(pxPerSecond: number): number {
  const steps = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300];
  return steps.find((s) => s * pxPerSecond >= 70) ?? 600;
}

export function fmtTime(t: number, frames = false): string {
  const neg = t < 0;
  t = Math.abs(t);
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  const base = `${neg ? '-' : ''}${m}:${String(Math.floor(s)).padStart(2, '0')}`;
  return frames ? `${base}.${String(Math.floor((s % 1) * 10))}` : base;
}

export function round2(x: number): number {
  return Math.round(x * 100) / 100;
}

/**
 * Narration as written in the HTML is usually indented with the markup. The editor shows it
 * without the shared indentation and the surrounding blank lines, and puts both back on save.
 */
export function dedentNarration(raw: string) {
  const lead = raw.match(/^\s*\n/)?.[0] ?? '';
  const trail = raw.match(/\n[ \t]*$/)?.[0] ?? '';
  const core = raw.slice(lead.length, raw.length - trail.length);
  const lines = core.split('\n');
  const indents = lines.filter((l) => l.trim()).map((l) => l.match(/^[ \t]*/)![0]);
  let indent = indents[0] ?? '';
  for (const i of indents) while (!i.startsWith(indent)) indent = indent.slice(0, -1);
  const text = lines.map((l) => (l.startsWith(indent) ? l.slice(indent.length) : l.trimStart())).join('\n');
  /** Position in `text` of position `pos` in `raw`. */
  const toText = (pos: number) => {
    let p = pos - lead.length;
    if (p < 0) return 0;
    let out = 0;
    for (const l of lines) {
      const cut = l.startsWith(indent) ? indent.length : l.length - l.trimStart().length;
      if (p <= l.length) return out + Math.max(0, p - cut);
      p -= l.length + 1;
      out += l.length - cut + 1;
    }
    return text.length;
  };
  const toRaw = (edited: string) => {
    if (!indent && !lead && !trail) return edited;
    const body = edited.replace(/\s+$/, '').split('\n').map((l) => (l.trim() ? indent + l : l)).join('\n');
    return (lead || (indent ? '\n' : '')) + body + (trail || (indent ? '\n' + indent.slice(0, Math.max(0, indent.length - 2)) : ''));
  };
  return { text, toText, toRaw };
}

/**
 * Greedy lane packing: the lowest lane whose last item ended before this one starts (with `gap`).
 * Items are [start, end] in any order; returns each item's lane and the number of lanes.
 */
export function packLanes(items: [number, number][], gap = 0): { lane: number[]; lanes: number } {
  const order = items.map((_, i) => i).sort((a, b) => items[a][0] - items[b][0] || items[a][1] - items[b][1]);
  const ends: number[] = [];
  const lane = new Array<number>(items.length).fill(0);
  for (const i of order) {
    const [s, e] = items[i];
    let l = ends.findIndex((end) => end + gap <= s);
    if (l < 0) { l = ends.length; ends.push(e); } else ends[l] = e;
    lane[i] = l;
  }
  return { lane, lanes: Math.max(1, ends.length) };
}

/** Left offset that keeps a label (labelW px) inside a clip [x, x + w] while the view starts at viewLeft. */
export function stickyOffset(x: number, w: number, viewLeft: number, labelW: number): number {
  return Math.max(0, Math.min(viewLeft - x, w - labelW));
}
