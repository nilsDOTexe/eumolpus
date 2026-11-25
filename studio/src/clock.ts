import { useSyncExternalStore } from 'react';

type SeekTarget = (t: number) => void;

/**
 * The editor's single clock. While playing, the narration audio is the master: every animation
 * frame reads `audio.currentTime` and seeks the preview to it, so picture and voice never drift.
 */
export class Clock {
  t = 0;
  playing = false;
  duration = 0;
  private audio: HTMLAudioElement | null = null;
  private targets = new Set<SeekTarget>();
  private listeners = new Set<() => void>();
  private raf = 0;
  private loop: [number, number] | null = null;

  setAudio(a: HTMLAudioElement | null) {
    this.audio = a;
    if (a) a.onended = () => this.pause();
  }

  setDuration(d: number) {
    this.duration = d;
    if (this.t > d) this.seek(d);
  }

  /** Play a range again and again (null to stop looping). */
  setLoop(range: [number, number] | null) {
    this.loop = range;
  }

  addTarget(fn: SeekTarget) {
    this.targets.add(fn);
    fn(this.t);
    return () => { this.targets.delete(fn); };
  }

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => { this.listeners.delete(fn); };
  };

  private emit() {
    this.targets.forEach((f) => f(this.t));
    this.listeners.forEach((f) => f());
  }

  seek(t: number) {
    this.t = Math.max(0, Math.min(t, Math.max(0, this.duration - 0.001)));
    if (this.audio && Math.abs(this.audio.currentTime - this.t) > 0.01) this.audio.currentTime = this.t;
    this.emit();
  }

  async play() {
    if (this.playing) return;
    if (this.t >= this.duration - 0.05) this.seek(0);
    this.playing = true;
    if (this.audio) {
      this.audio.currentTime = this.t;
      try {
        await this.audio.play();
      } catch {
        this.playing = false;
        this.emit();
        return;
      }
    }
    const start = performance.now() - this.t * 1000;
    const tick = () => {
      if (!this.playing) return;
      this.t = this.audio && !this.audio.paused ? this.audio.currentTime : (performance.now() - start) / 1000;
      if (this.loop && this.t >= this.loop[1]) {
        this.seek(this.loop[0]);
      } else if (this.t >= this.duration) {
        this.t = this.duration;
        this.pause();
        return;
      }
      this.emit();
      this.raf = requestAnimationFrame(tick);
    };
    this.raf = requestAnimationFrame(tick);
    this.emit();
  }

  pause() {
    this.playing = false;
    cancelAnimationFrame(this.raf);
    this.audio?.pause();
    this.emit();
  }

  toggle() {
    if (this.playing) this.pause();
    else this.play();
  }
}

/** Re-render when the clock moves; `select` keeps re-renders to what the component needs. */
export function useClock<T>(clock: Clock, select: (c: Clock) => T): T {
  return useSyncExternalStore(clock.subscribe, () => select(clock));
}
