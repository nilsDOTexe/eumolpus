// Shapes of the SlideSync API (see slidesync/timeline.py and slidesync/server/app.py).

export interface Word {
  text: string;
  start: number;
  end: number;
  src: number;
  srcEnd: number;
  p: boolean; // punctuation
}

export type CueKind = 'click' | 'show' | 'hide' | 'focus' | 'unfocus' | 'mark' | 'unmark';

export interface Cue {
  kind: CueKind;
  target: string | null;
  offset: number;
  time: number;
  word: number | null;
  src: [number, number];
}

export interface PauseItem {
  start: number;
  end: number;
  seconds: number;
  src: [number, number];
  word: number;
}

export interface AnimEvent {
  type: 'enter' | 'exit';
  effect: string;
  start: number;
  duration: number;
  cue: number | null;
  delay: number;
}

export interface AnimElement {
  key: number;
  tag: string;
  id: string | null;
  label: string;
  step: number | null;
  enter: string;
  exit: string;
  events: AnimEvent[];
}

export interface Focus {
  key: number;
  target: string;
  start: number;
  end: number;
  cue: number;
  out: boolean;
  in: number;
  outDuration: number;
}

export interface Mark {
  key: number;
  target: string;
  style: 'underline' | 'box' | 'circle' | 'highlight';
  color: string | null;
  start: number;
  end: number;
  cue: number;
  out: boolean;
  in: number;
  outDuration: number;
}

/** A passage spoken by another voice: [voice x] … [/voice]. `words` is the first and last word (inclusive). */
export interface Passage {
  voice: string;
  start: number;
  end: number;
  src: [number, number];
  words: [number, number];
}

export interface Transition {
  effect: string;
  duration: number;
}

export interface SlideTimeline {
  index: number;
  number: number;
  title: string;
  start: number;
  duration: number;
  leadIn: number;
  tail: number;
  voice: string;
  speed: number;
  narration: string;
  hasNarration: boolean;
  error: string | null;
  words: Word[];
  cues: Cue[];
  pauses: PauseItem[];
  elements: AnimElement[];
  focus: Focus[];
  marks: Mark[];
  passages: Passage[];
  transition: Transition | null;
}

export interface Timeline {
  version: number;
  size: [number, number];
  fps: number;
  duration: number;
  clickLead: number;
  title: string;
  slides: SlideTimeline[];
  inputs: string;
  sampleRate: number;
}

export interface Issue {
  level: 'error' | 'warning';
  kind?: string; // 'terms': acronyms without a pronunciation decision
  message: string;
  slide: number | null;
  line: number | null;
  key: number | null;
}

export interface Job {
  id: string;
  lesson: string;
  kind: 'narrate' | 'render' | 'thumbs';
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
  progress: number;
  message: string;
  error: string | null;
  result: Record<string, unknown> | null;
  created: number;
  started: number | null;
  finished: number | null;
  /** When the job should be done (epoch seconds), if it can tell. */
  eta?: number | null;
  params: string;
}

export interface Meta {
  id: string;
  title: string;
  created: number;
  updated: number;
  filename: string;
}

export interface RenderInfo {
  id: string;
  height: number;
  created: number;
  duration: number;
  seconds: number;
  rendered: number;
  cached: number;
  files: Record<string, string>;
  sizes: Record<string, number>;
}

export interface LessonState {
  meta: Meta;
  issues: Issue[];
  timeline: Timeline | null;
  history: { undo: boolean; redo: boolean };
  narrating: Job | null;
  size: [number, number];
  voice: string | null;
  speed: string | null;
  transition: string | null;
  transitionDuration: string | null;
  hasFiles: boolean;
  /** Version of the slide pictures (null until they exist). */
  slideThumbs: number | null;
  label?: string;
  error?: string;
}

export interface LessonSummary extends Meta {
  slides: number | null;
  duration: number | null;
  thumbnail: boolean;
  lastRender: RenderInfo | null;
  busy: Job | null;
}

export interface HistoryEntry {
  id: number;
  label: string;
  kind: string;
  time: number;
}

export interface Voice {
  id: string;
  name: string;
}

export interface UploadDiff {
  token: string;
  diff: {
    title: string;
    before: number;
    after: number;
    slides: {
      number: number;
      change: 'added' | 'removed' | 'changed';
      title: string;
      narration?: string[];
      cues?: [number, number] | null;
      visual?: boolean;
    }[];
    files: { path: string; change: string }[];
  };
}

export interface CssAnimation {
  slide: number;
  key: number | null;
  label: string;
  name: string;
  start: number;
  duration: number | null;
}

export interface LayoutIssue {
  slide: number;
  key: number;
  label: string;
  kind: 'outside' | 'clipped';
}

export type EditCommand =
  | { op: 'setNarration'; slide: number; text: string }
  | { op: 'moveCue'; slide: number; cue: number; word: number | null; offset?: number | null }
  | { op: 'setCueOffset'; slide: number; cue: number; offset: number }
  | { op: 'removeCue'; slide: number; cue: number }
  | { op: 'addCue'; slide: number; kind: 'show' | 'hide' | 'focus' | 'unfocus' | 'mark' | 'unmark'; key?: number; word: number | null }
  | { op: 'insertPause'; slide: number; word: number | null; seconds: number }
  | { op: 'setPause'; slide: number; pause: number; seconds: number }
  | { op: 'removePause'; slide: number; pause: number }
  | { op: 'setSpeed'; slide: number; from: number; to: number; speed: number }
  | { op: 'setVoice'; slide: number; from: number; to: number; voice: string }
  | { op: 'setPassageVoice'; slide: number; passage: number; voice: string }
  | { op: 'removePassage'; slide: number; passage: number }
  | { op: 'setSlideAttr'; slide: number; name: 'lead-in' | 'tail' | 'voice' | 'speed' | 'transition' | 'transition-duration'; value: string | number | null }
  | { op: 'setLessonAttr'; name: 'voice' | 'speed' | 'transition' | 'transition-duration'; value: string | number | null }
  | { op: 'setElementAttr'; key: number; name: 'duration' | 'delay' | 'enter' | 'exit' | 'out' | 'step' | 'mark' | 'mark-color'; value: string | number | null }
  /** Several settings at once (one undo step, one narration). Only setSlideAttr and setLessonAttr. */
  | { op: 'batch'; commands: EditCommand[] };

export const TRANSITIONS: { id: string; label: string; duration: number }[] = [
  { id: 'none', label: 'Cut', duration: 0 },
  { id: 'fade', label: 'Fade', duration: 0.6 },
  { id: 'dip', label: 'Dip to black', duration: 1 },
  { id: 'push-left', label: 'Push left', duration: 0.8 },
  { id: 'push-right', label: 'Push right', duration: 0.8 },
  { id: 'push-up', label: 'Push up', duration: 0.8 },
  { id: 'push-down', label: 'Push down', duration: 0.8 },
  { id: 'zoom', label: 'Zoom', duration: 0.7 },
  { id: 'wipe', label: 'Soft wipe', duration: 0.8 },
];

export const MARK_STYLES = ['underline', 'box', 'circle', 'highlight'] as const;

export const EFFECTS = ['fade', 'appear', 'wipe', 'slide-left', 'slide-right', 'slide-up', 'slide-down', 'zoom', 'pop', 'draw', 'type'];

/** An acronym or name in the narration that Kokoro may say differently than intended (slidesync/terms.py). */
export interface Term {
  text: string;
  kind: 'acronym' | 'name';
  count: number;
  slides: number[];
  example: string;
  said: 'spelled' | 'word' | 'guess' | null;
  phonemes: string | null;
  spelled: string | null;
  asWord: string | null;
  entry: { scope: 'lesson' | 'all'; value: string } | null;
}
