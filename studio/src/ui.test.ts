import { describe, expect, it } from 'vitest';
import { editBody } from './api';
import { fixedNarration, layoutMessage } from './Panels';
import { termsCache } from './termsCache';
import { labelRoom, selectionStart } from './Timeline';
import type { Timeline } from './types';

describe('edit base version (S2)', () => {
  it('adds the timeline version to the command', () => {
    expect(editBody({ op: 'removeCue', slide: 1, cue: 0 }, 'abc')).toEqual({ op: 'removeCue', slide: 1, cue: 0, base: 'abc' });
    expect(editBody({ op: 'removeCue', slide: 1, cue: 0 })).toEqual({ op: 'removeCue', slide: 1, cue: 0 });
  });
});

describe('words cache (S16)', () => {
  it('returns the last result per lesson', () => {
    termsCache.clear();
    expect(termsCache.get('a')).toBeNull();
    termsCache.set('a', 'v1', []);
    expect(termsCache.get('a')?.version).toBe('v1');
    expect(termsCache.get('b')).toBeNull();
  });
});

describe('timeline labels and zoom anchor (S14, S15)', () => {
  it('clips a label at the slide end but never below its bar', () => {
    expect(labelRoom(500, 20)).toBe(260);
    expect(labelRoom(90, 20)).toBe(90);
    expect(labelRoom(5, 20)).toBe(20);
    expect(labelRoom(-3, 2)).toBe(8);
  });
  it('finds the start of the selection', () => {
    const tl = { slides: [{ start: 0, cues: [], words: [] }, { start: 4, cues: [{ time: 5 }], words: [{ start: 6 }] }] } as unknown as Timeline;
    expect(selectionStart(tl, null)).toBeNull();
    expect(selectionStart(tl, { kind: 'slide', slide: 1 })).toBe(4);
    expect(selectionStart(tl, { kind: 'cue', slide: 1, cue: 0 })).toBe(5);
    expect(selectionStart(tl, { kind: 'words', slide: 1, from: 0, to: 0 })).toBe(6);
  });
});

describe('check panel (voice C1, layout F7)', () => {
  const tl = { size: [1920, 1080], slides: [{ index: 0, narration: 'It weighs 1,5 kg.' }] } as unknown as Timeline;
  it('applies a fix to the slide narration', () => {
    const issue = { level: 'warning' as const, message: 'm', slide: 1, line: 1, key: null, fix: { start: 10, end: 13, text: '1.5' } };
    expect(fixedNarration(tl, issue)).toEqual({ slide: 0, text: 'It weighs 1.5 kg.' });
  });
  it('offers no fix once the narration is shorter than the fix', () => {
    const issue = { level: 'warning' as const, message: 'm', slide: 1, line: 1, key: null, fix: { start: 10, end: 99, text: 'x' } };
    expect(fixedNarration(tl, issue)).toBeNull();
    expect(fixedNarration(tl, { ...issue, fix: null })).toBeNull();
  });
  it('words the new layout kinds', () => {
    expect(layoutMessage({ slide: 0, key: 1, label: 'fine print', kind: 'small', size: 14 }, tl)).toContain('14 px');
    expect(layoutMessage({ slide: 0, key: 1, label: 'x', kind: 'edge' }, tl)).toContain('edge');
    expect(layoutMessage({ slide: 0, key: 1, label: 'x', kind: 'outside' }, tl)).toContain('1920×1080');
  });
});
