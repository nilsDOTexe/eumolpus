import { describe, expect, it } from 'vitest';
import { filterLessons, lessonStatus, sortLessons } from './Library';
import type { LessonSummary } from './types';

const lesson = (id: string, over: Partial<LessonSummary> = {}): LessonSummary => ({
  id, title: id.replace(/-/g, ' '), created: 0, updated: 100, filename: 'lesson.html',
  slides: 3, duration: 30, thumbnail: false, lastRender: null, busy: null, ...over,
});
const render = (created: number) => ({ id: 'r', height: 1080, created, duration: 30, seconds: 9, rendered: 3, cached: 0, files: {}, sizes: {} });
const job = { id: 'j', lesson: 'x', kind: 'render' as const, status: 'running' as const, progress: 0.5, message: '', error: null, result: null, created: 0, started: 1, finished: null, params: '{}' };

describe('lessonStatus', () => {
  it('tells working, unrendered, rendered and changed apart', () => {
    expect(lessonStatus(lesson('a', { busy: job }))).toBe('working');
    expect(lessonStatus(lesson('b'))).toBe('unrendered');
    expect(lessonStatus(lesson('c', { lastRender: render(100) }))).toBe('rendered');
    expect(lessonStatus(lesson('d', { lastRender: render(50) }))).toBe('changed');
  });
});

describe('filterLessons', () => {
  const all = [lesson('forklift-safety', { lastRender: render(100) }), lesson('ladder-safety'), lesson('fire-drill', { lastRender: render(10) }), lesson('lifting', { busy: job })];
  it('filters by status; changed lessons count as rendered and as not rendered', () => {
    expect(filterLessons(all, 'rendered', '').map((l) => l.id)).toEqual(['forklift-safety', 'fire-drill']);
    expect(filterLessons(all, 'unrendered', '').map((l) => l.id)).toEqual(['ladder-safety', 'fire-drill']);
    expect(filterLessons(all, 'working', '').map((l) => l.id)).toEqual(['lifting']);
    expect(filterLessons(all, 'all', '')).toHaveLength(4);
  });
  it('searches titles, case-insensitively, together with the filter', () => {
    expect(filterLessons(all, 'all', 'SAFETY').map((l) => l.id)).toEqual(['forklift-safety', 'ladder-safety']);
    expect(filterLessons(all, 'rendered', 'safety').map((l) => l.id)).toEqual(['forklift-safety']);
    expect(filterLessons(all, 'all', 'nothing')).toEqual([]);
  });
});

describe('sortLessons', () => {
  const list = [
    lesson('b-middle', { title: 'Bravo', updated: 200, duration: 15 }),
    lesson('a-first', { title: 'Alpha', updated: 100, duration: 90 }),
    lesson('c-last', { title: 'Charlie', updated: 300, duration: 45 }),
  ];
  it('sorts by recent, title, or duration without mutating input', () => {
    expect(sortLessons(list, 'recent').map((l) => l.id)).toEqual(['c-last', 'b-middle', 'a-first']);
    expect(sortLessons(list, 'title').map((l) => l.id)).toEqual(['a-first', 'b-middle', 'c-last']);
    expect(sortLessons(list, 'duration').map((l) => l.id)).toEqual(['a-first', 'c-last', 'b-middle']);
    expect(list[0].id).toBe('b-middle');
  });
});
