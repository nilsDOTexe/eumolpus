import type {
  DeckImportResult, DirectionPackInfo, EditCommand, HistoryEntry, Job, LessonState, LessonSummary, RenderInfo, Term, UploadDiff, Voice,
} from './types';

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)['Content-Type'] = 'application/json';
  }
  const r = await fetch(url, init);
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const d = await r.json();
      msg = typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail);
    } catch { /* not JSON */ }
    throw new ApiError(r.status, msg);
  }
  const type = r.headers.get('content-type') || '';
  return (type.includes('json') ? r.json() : r.text()) as Promise<T>;
}

const L = (id: string) => `/api/lessons/${encodeURIComponent(id)}`;

function upload(file: File): FormData {
  const f = new FormData();
  f.append('file', file);
  return f;
}

/** The command with the version it was made against. */
export const editBody = (cmd: EditCommand, base?: string) => (base ? { ...cmd, base } : cmd);

export const api = {
  status: () => call<{ version: string; tts: { ok: boolean; text: string; detail: string }; ffmpeg: boolean; home: string }>('GET', '/api/status'),
  voices: () => call<Voice[]>('GET', '/api/voices'),
  settings: () => call<{ voice: string; speed: number }>('GET', '/api/settings'),
  saveSettings: (s: { voice: string; speed: number }) => call<{ voice: string; speed: number }>('PUT', '/api/settings', s),
  lexicon: (lesson?: string) => call<{ entries: Record<string, string> }>('GET', '/api/lexicon' + (lesson ? `?lesson=${lesson}` : '')),
  saveLexicon: (entries: Record<string, string>, lesson?: string) =>
    call<{ entries: Record<string, string> }>('PUT', '/api/lexicon' + (lesson ? `?lesson=${lesson}` : ''), { entries }),
  listen: async (text: string, voice?: string, speed?: number, lesson?: string, lexicon?: Record<string, string>) => {
    const r = await fetch('/api/listen', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, voice, speed, lesson, lexicon }),
    });
    if (!r.ok) throw new ApiError(r.status, 'Could not synthesize speech.');
    return URL.createObjectURL(await r.blob());
  },
  lessons: () => call<LessonSummary[]>('GET', '/api/lessons'),
  create: (file: File) => call<{ id: string }>('POST', '/api/lessons', upload(file)),
  importDeck: (opts: { pptx?: File; pdf?: File; fonts?: File[]; mode?: 'hybrid' | 'exact-ooxml' | 'pdf-cinema' }) => {
    const f = new FormData();
    if (opts.pptx) f.append('pptx', opts.pptx);
    if (opts.pdf) f.append('pdf', opts.pdf);
    for (const font of opts.fonts ?? []) f.append('fonts', font);
    f.append('mode', opts.mode ?? (opts.pptx ? 'hybrid' : 'pdf-cinema'));
    return call<DeckImportResult>('POST', '/api/lessons/import-deck', f);
  },
  directionPack: (id: string) => call<DirectionPackInfo>('GET', `${L(id)}/direction-pack`),
  applyPlan: (id: string, plan: unknown, stage = true) =>
    call<UploadDiff>('POST', `${L(id)}/apply-plan`, { plan, stage }),
  lesson: (id: string) => call<LessonState>('GET', L(id)),
  remove: (id: string) => call('DELETE', L(id)),
  // `base` is the timeline's `inputs` hash the client is looking at; the server answers 409 if the lesson moved on.
  edit: (id: string, cmd: EditCommand, base?: string) => call<LessonState>('POST', `${L(id)}/edit`, editBody(cmd, base)),
  undo: (id: string, base?: string) => call<LessonState>('POST', `${L(id)}/undo`, { base }),
  redo: (id: string, base?: string) => call<LessonState>('POST', `${L(id)}/redo`, { base }),
  narrate: (id: string) => call<LessonState>('POST', `${L(id)}/narrate`),
  history: (id: string) => call<{ pos: number; entries: HistoryEntry[] }>('GET', `${L(id)}/history`),
  restore: (id: string, vid: number) => call<LessonState>('POST', `${L(id)}/history/${vid}/restore`),
  stageUpload: (id: string, file: File) => call<UploadDiff>('POST', `${L(id)}/upload`, upload(file)),
  applyUpload: (id: string, token: string) => call<LessonState>('POST', `${L(id)}/upload/${token}/apply`),
  discardUpload: (id: string, token: string) => call('DELETE', `${L(id)}/upload/${token}`),
  /** subtitles: 'written' shows "1/3" and "x²" as in the narration, 'spoken' shows "one third" and "x squared". */
  render: (id: string, height: number, subtitles: 'written' | 'spoken' = 'written', fps?: 30 | 60, quality: 'standard' | 'high' = 'standard') =>
    call<Job>('POST', `${L(id)}/render`, { height, subtitles, ...(fps ? { fps } : {}), quality }),
  renders: (id: string) => call<RenderInfo[]>('GET', `${L(id)}/renders`),
  deleteRender: (id: string, rid: string) => call('DELETE', `${L(id)}/renders/${rid}`),
  terms: (id: string) => call<{ terms: Term[] }>('GET', `${L(id)}/terms`),
  peaks: (id: string) => call<{ perSecond: number; peaks: number[] }>('GET', `${L(id)}/peaks`),
  jobs: (lesson?: string) => call<Job[]>('GET', '/api/jobs' + (lesson ? `?lesson=${lesson}` : '')),
  cancelJob: (jobId: string) => call('POST', `/api/jobs/${jobId}/cancel`),
  storage: () => call<Record<string, number>>('GET', '/api/storage'),
  clearStorage: (what: string[]) => call<Record<string, number>>('POST', '/api/storage/clear', { what }),
};

export const urls = {
  thumbnail: (id: string, v: number | string) => `${L(id)}/thumbnail.png?v=${v}`,
  slideThumb: (id: string, n: number, v: number) => `${L(id)}/slides/${n}.png?v=${v}`,
  narration: (id: string, v: string) => `${L(id)}/narration.wav?v=${v}`,
  preview: (id: string, v: string) => `/lessons/${encodeURIComponent(id)}/view/?v=${v}`,
  download: (id: string, zip = false) => `${L(id)}/download${zip ? '?zip=1' : ''}`,
  renderFile: (id: string, rid: string, name: string, download = false) =>
    `${L(id)}/renders/${rid}/${encodeURIComponent(name)}${download ? '?download=1' : ''}`,
  historyVersion: (id: string, vid: number) => `${L(id)}/history/${vid}`,
  directionPack: (id: string, file: 'zip' | 'brief' | 'map' | 'starter' | 'prompt' | 'skeleton', slide?: number) =>
    `${L(id)}/direction-pack/download?${slide != null ? `slide=${slide}` : `file=${file}`}`,
};
