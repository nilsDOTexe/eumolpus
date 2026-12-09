import { useEffect, useRef } from 'react';
import type { Job } from './types';

/** Progress of the narration an edit, undo or restore waits for. */
export type Speaking = {
  type: 'speaking';
  id: string;
  message: string;
  progress: number;
  passages: number;
  spoken?: number;
  slides: number[];
  done: boolean;
  eta: number | null;
  remaining?: number | null;
  elapsed?: number | null;
};

export type ServerEvent = { type: 'job'; job: Job } | { type: 'lesson'; id: string } | Speaking;

type Listener = (e: ServerEvent) => void;
const listeners = new Set<Listener>();
let source: EventSource | null = null;

function connect() {
  if (source) return;
  source = new EventSource('/api/events');
  source.onmessage = (m) => {
    try {
      const e = JSON.parse(m.data) as ServerEvent;
      listeners.forEach((l) => l(e));
    } catch { /* keep-alive or malformed */ }
  };
}

/** Follow server events (jobs and lesson changes) while the component is mounted. */
export function useServerEvents(fn: Listener) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    connect();
    const l: Listener = (e) => ref.current(e);
    listeners.add(l);
    return () => { listeners.delete(l); };
  }, []);
}
