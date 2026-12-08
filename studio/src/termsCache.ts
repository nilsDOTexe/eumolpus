import type { Term } from './types';

/**
 * Last "Words" result per lesson, kept for the session. The server needs about two seconds to look the words up,
 * so the tab shows the cached list at once (stale-while-revalidate) and replaces it when the fresh one arrives.
 * `version` is the timeline's `inputs` hash the result belongs to; a different one means "refresh".
 */
const cache = new Map<string, { version: string; terms: Term[] }>();

export const termsCache = {
  get: (lesson: string) => cache.get(lesson) ?? null,
  set: (lesson: string, version: string, terms: Term[]) => { cache.set(lesson, { version, terms }); },
  clear: () => cache.clear(),
};
