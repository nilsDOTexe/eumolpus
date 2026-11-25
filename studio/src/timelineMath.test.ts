import { describe, expect, it } from 'vitest';
import { clickOrderOk, dropCue, fmtTime, gapBefore, nearestWord, niceStep, packLanes, stickyOffset, wordAt } from './timelineMath';
import type { SlideTimeline } from './types';

const w = (text: string, start: number, end: number, p = false) => ({ text, start, end, src: 0, srcEnd: 0, p });

const slide: SlideTimeline = {
  index: 0, number: 1, title: 'T', start: 10, duration: 6, leadIn: 0.6, tail: 1, voice: 'af_heart', speed: 1,
  narration: '', hasNarration: true, error: null,
  words: [w('First', 10.6, 11), w(',', 11, 11.1, true), w('the', 11.1, 11.4), w('brakes', 11.4, 12), w('Second', 13, 13.5)],
  cues: [
    { kind: 'click', target: null, offset: 0, time: 10.4, word: 0, src: [0, 7] },
    { kind: 'click', target: null, offset: 0, time: 12.8, word: 4, src: [30, 37] },
  ],
  pauses: [], elements: [], focus: [], marks: [], passages: [], transition: null,
};

describe('timeline math', () => {
  it('finds the nearest spoken word, skipping punctuation', () => {
    expect(nearestWord(slide, 11.05)).toBe(2);
    expect(nearestWord(slide, 20)).toBe(4);
  });

  it('snaps a dropped cue to a word with no offset', () => {
    const d = dropCue(slide, 11.3, 0.2, false)!;
    expect(d.word).toBe(3);
    expect(d.offset).toBe(0);
    expect(d.time).toBeCloseTo(11.2);
  });

  it('keeps the exact time as an offset when dropped freely', () => {
    const d = dropCue(slide, 11.5, 0.2, true)!;
    expect(d.word).toBe(3);
    expect(d.offset).toBeCloseTo(0.3);
    expect(d.time).toBeCloseTo(11.5);
  });

  it('keeps click order', () => {
    expect(clickOrderOk(slide, 0, 12)).toBe(true);
    expect(clickOrderOk(slide, 0, 13)).toBe(false);
    expect(clickOrderOk(slide, 1, 10)).toBe(false);
  });

  it('finds the word playing at a time', () => {
    expect(wordAt(slide, 11.2)).toBe(2);
    expect(wordAt(slide, 10)).toBe(null);
  });

  it('measures the gap before a word', () => {
    expect(gapBefore(slide, 4)).toBeCloseTo(1);
    expect(gapBefore(slide, 0)).toBeCloseTo(0.6);
  });

  it('formats times and ruler steps', () => {
    expect(fmtTime(75.25)).toBe('1:15');
    expect(fmtTime(75.25, true)).toBe('1:15.2');
    expect(niceStep(100)).toBe(1);
    expect(niceStep(10)).toBe(10);
  });
});

import { dedentNarration } from './timelineMath';

describe('narration dedent', () => {
  const raw = '\n    Before you drive, check. [click] First,\n    the brakes.\n  ';
  it('shows narration without markup indentation and maps positions', () => {
    const d = dedentNarration(raw);
    expect(d.text).toBe('Before you drive, check. [click] First,\nthe brakes.');
    const pos = raw.indexOf('brakes');
    expect(d.text.slice(d.toText(pos), d.toText(pos) + 6)).toBe('brakes');
  });
  it('puts the indentation back on save', () => {
    const d = dedentNarration(raw);
    expect(d.toRaw(d.text)).toBe(raw);
    expect(d.toRaw('Hello.\nWorld.')).toBe('\n    Hello.\n    World.\n  ');
  });
  it('leaves unindented narration alone', () => {
    const d = dedentNarration('Hello [click] world.');
    expect(d.text).toBe('Hello [click] world.');
    expect(d.toRaw('Hi.')).toBe('Hi.');
  });
});

describe('packLanes', () => {
  it('puts items that do not overlap on the same lane', () => {
    expect(packLanes([[0, 1], [1, 2], [2, 3]])).toEqual({ lane: [0, 0, 0], lanes: 1 });
  });
  it('opens a new lane only for overlaps, and reuses freed lanes', () => {
    const r = packLanes([[0, 2], [1, 3], [2.5, 4], [3.5, 5]]);
    expect(r.lane).toEqual([0, 1, 0, 1]);
    expect(r.lanes).toBe(2);
  });
  it('respects the gap and the input order of the result', () => {
    expect(packLanes([[1.05, 2], [0, 1]], 0.1).lane).toEqual([1, 0]);
    expect(packLanes([], 0)).toEqual({ lane: [], lanes: 1 });
  });
});

describe('stickyOffset', () => {
  it('keeps the label at the clip start until the clip scrolls out of view', () => {
    expect(stickyOffset(100, 400, 0, 150)).toBe(0);
    expect(stickyOffset(100, 400, 180, 150)).toBe(80);
    expect(stickyOffset(100, 400, 600, 150)).toBe(250);
  });
});
