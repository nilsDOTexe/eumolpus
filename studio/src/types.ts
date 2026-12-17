// Shapes of the Eumolpus API (see eumolpus/timeline.py and eumolpus/server/app.py).

export interface Word {
  text: string;
  start: number;
  end: number;
  src: number;
  srcEnd: number;
  p: boolean; // punctuation
}

export type CueKind = 'click' | 'show' | 'hide' | 'focus' | 'pan' | 'unfocus' | 'mark' | 'unmark' | 'pulse' | 'shake' | 'flash'
  | 'move' | 'morph' | 'travel' | 'turn' | 'scale' | 'read';

export interface Cue {
  kind: CueKind;
  target: string | null;
  offset: number;
  time: number;
  word: number | null;
  src: [number, number];
  to?: string; // second element: [move a to b], [morph a to b], [travel a along b]
  opts?: Record<string, number | string | boolean>; // cue options: [focus id 1.6 dim=0], [flash id #ffd23f], …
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
  span?: number; // data-stagger: the whole group, from the first child's start to the last child's end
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
  dim?: number | boolean; // 0 for [pan]: the camera moves without dimming; [focus id dim=0.5] dims half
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
  skipped?: boolean;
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
  ambient?: { key: number; kind: string }[];
  transition: Transition | null;
  /** Unknown effect/mark names on this slide and what plays instead (the Check panel lists them as errors). */
  fallbacks?: { key: number; attr: string; value: string; used: string }[];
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
  /** A safe rewrite of the slide's narration: replace raw[start:end] with text ("Fix" button). */
  fix?: { start: number; end: number; text: string } | null;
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
  /** Seconds remaining (relative, immune to server/client clock skew). */
  remaining?: number | null;
  /** Seconds elapsed since the job started (relative). */
  elapsed?: number | null;
  params: string;
}

export interface Meta {
  id: string;
  title: string;
  created: number;
  updated: number;
  filename: string;
  sourceKind?: string;
  pdfAttached?: boolean;
  fallbackSlides?: number[];
}

export interface RenderInfo {
  id: string;
  height: number;
  fps?: number;
  quality?: 'standard' | 'high';
  subtitles?: 'written' | 'spoken'; // missing in videos rendered before the option existed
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
  /** Previous timeline kept visible while a re-narration is running (so reloads don't blank the editor). */
  staleTimeline?: Timeline | null;
  history: { undo: boolean; redo: boolean };
  narrating: Job | null;
  /** Why the last narration failed (Kokoro could not speak the text), or null. */
  narrateError?: string | null;
  size: [number, number];
  fps?: number;
  voice: string | null;
  speed: string | null;
  transition: string | null;
  transitionDuration: string | null;
  hasFiles: boolean;
  hasDirectionPack?: boolean;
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
  summary?: string[];
  designKept?: boolean;
  orderIssues?: string[];
  checkIssues?: Issue[];
}

export interface DeckImportResult {
  id: string;
  title: string;
  slides: number;
  sourceKind: string;
  pdfAttached: boolean;
  fallbackSlides: number[];
  warnings: string[];
  fonts: string[];
  hasOverview: boolean;
}

export interface DirectionPackSlide {
  number: number;
  title: string;
  source: string;
  clusters: number;
  connections: number;
  hasAnimations: boolean;
  comments: number;
}

export interface DirectionPackInfo {
  available: boolean;
  sourceKind?: string;
  pdfAttached?: boolean;
  fallbackSlides?: number[];
  fonts?: string[];
  warnings?: string[];
  themeColors?: Record<string, string>;
  slides?: DirectionPackSlide[];
  hasOverview?: boolean;
  prompt?: string;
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
  kind: 'outside' | 'clipped' | 'small' | 'edge';
  /** For 'small': the text size in px on a 1080-high stage. */
  size?: number;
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
  | { op: 'setSlideAttr'; slide: number; name: 'lead-in' | 'tail' | 'voice' | 'speed' | 'transition' | 'transition-duration' | 'skip'; value: string | number | null }
  | { op: 'setLessonAttr'; name: 'voice' | 'speed' | 'transition' | 'transition-duration' | 'fps'; value: string | number | null }
  | { op: 'setElementAttr'; key: number; name: 'duration' | 'delay' | 'enter' | 'exit' | 'out' | 'step' | 'after' | 'mark' | 'mark-color' | 'ambient' | 'morph-id'; value: string | number | null }
  | { op: 'setElementText'; key: number; text: string }
  | { op: 'moveSlide'; from: number; to: number }
  | { op: 'duplicateSlide'; slide: number }
  | { op: 'deleteSlide'; slide: number }
  /** Several settings at once (one undo step, one narration). Only setSlideAttr and setLessonAttr. */
  | { op: 'batch'; commands: EditCommand[] };

export interface ReviewNote {
  id: string;
  slide: number;
  time: number;
  text: string;
  quote?: string;
  done?: boolean;
}

export const TRANSITIONS: { id: string; label: string; duration: number }[] = [
  { id: 'none', label: 'Cut', duration: 0 },
  { id: 'fade', label: 'Fade', duration: 0.6 },
  { id: 'morph', label: 'Magic Move', duration: 0.8 },
  { id: 'dip', label: 'Dip to black', duration: 1 },
  { id: 'push-left', label: 'Push left', duration: 0.8 },
  { id: 'push-right', label: 'Push right', duration: 0.8 },
  { id: 'push-up', label: 'Push up', duration: 0.8 },
  { id: 'push-down', label: 'Push down', duration: 0.8 },
  { id: 'zoom', label: 'Zoom', duration: 0.7 },
  { id: 'wipe', label: 'Soft wipe', duration: 0.8 },
];

export const AMBIENT_MOTIONS: { id: string; label: string }[] = [
  { id: '', label: 'None' },
  { id: 'ken-burns', label: 'Ken Burns (slow zoom)' },
  { id: 'zoom-in', label: 'Zoom in' },
  { id: 'zoom-out', label: 'Zoom out' },
  { id: 'pan-left', label: 'Pan left' },
  { id: 'pan-right', label: 'Pan right' },
  { id: 'float', label: 'Gentle float' },
];

export const MARK_STYLES = ['underline', 'box', 'circle', 'highlight'] as const;

export const EFFECTS = ['fade', 'appear', 'wipe', 'wipe-left', 'wipe-right', 'wipe-up', 'wipe-down', 'slide-left', 'slide-right',
  'slide-up', 'slide-down', 'zoom', 'pop', 'iris', 'blur', 'grow', 'grow-up', 'grow-down', 'grow-left', 'grow-right', 'draw', 'type',
  'words', 'words-highlight', 'blur-up', 'count', 'move', 'morph', 'follow'];

/** An acronym, name, unknown word, or math/symbol in the narration that Kokoro may say differently than intended (eumolpus/terms.py). */
export interface Term {
  text: string;
  kind: 'acronym' | 'name' | 'word' | 'symbol';
  count: number;
  slides: number[];
  example: string;
  said: 'spelled' | 'word' | 'guess' | null;
  phonemes: string | null;
  spelled: string | null;
  asWord: string | null;
  entry: { scope: 'lesson' | 'all'; value: string } | null;
  spoken?: string | null; // symbol: what the math rules say instead ("1/3" -> "one third")
  issue?: string | null; // symbol: why Kokoro can't say it well, with a suggestion
  suggested?: string | null; // one-click suggested pronunciation ("two", "1.5", "dot net", ...)
}
