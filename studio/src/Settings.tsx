import { useEffect, useState } from 'react';
import { api } from './api';
import type { Voice } from './types';
import { Button, Modal, NumberField, fmtBytes, toast } from './ui';

export function useVoices() {
  const [voices, setVoices] = useState<Voice[]>([]);
  useEffect(() => { api.voices().then(setVoices).catch(() => setVoices([])); }, []);
  return voices;
}

let audio: HTMLAudioElement | null = null;
export async function playSample(text: string, voice?: string, speed?: number, lesson?: string, lexicon?: Record<string, string>) {
  try {
    const url = await api.listen(text, voice, speed, lesson, lexicon);
    audio?.pause();
    audio = new Audio(url);
    await audio.play();
  } catch (e) {
    toast((e as Error).message, 'error');
  }
}

/** `word = pronunciation` lines (the lexicon.txt format); also accepts tabs or semicolons from a spreadsheet. */
export function parseLexiconText(text: string): [string, string][] {
  const out: [string, string][] = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const m = line.match(/^(.+?)\s*(?:=|\t|;)\s*(.+)$/);
    if (m && m[1].trim() && m[2].trim()) out.push([m[1].trim(), m[2].trim()]);
  }
  return out;
}

export function LexiconEditor({ lesson }: { lesson?: string }) {
  const [rows, setRows] = useState<[string, string][] | null>(null);
  const [dirty, setDirty] = useState(false);
  const [paste, setPaste] = useState<string | null>(null);
  useEffect(() => {
    api.lexicon(lesson).then((d) => setRows(Object.entries(d.entries))).catch((e) => toast(e.message, 'error'));
  }, [lesson]);
  if (!rows) return <p className="muted">Loading…</p>;
  const set = (i: number, k: 0 | 1, v: string) => {
    const r = rows.map((x) => [...x] as [string, string]);
    r[i][k] = v;
    setRows(r);
    setDirty(true);
  };
  const save = async () => {
    try {
      const d = await api.saveLexicon(Object.fromEntries(rows.filter(([k, v]) => k.trim() && v.trim())), lesson);
      setRows(Object.entries(d.entries));
      setDirty(false);
      toast('Pronunciations saved. Lessons that use these words are spoken again; open lessons show the progress.');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };
  return (
    <div className="lexicon">
      {rows.length === 0 && paste === null && <p className="hint">No pronunciations yet. Add words one by one, or paste a list.</p>}
      {rows.length > 0 && <table>
        <thead><tr><th>Word</th><th>Say it as</th><th /></tr></thead>
        <tbody>
          {rows.map(([k, v], i) => (
            <tr key={i}>
              <td><input value={k} onChange={(e) => set(i, 0, e.target.value)} placeholder="SQL" /></td>
              <td><input value={v} onChange={(e) => set(i, 1, e.target.value)} placeholder="sequel   or   /sˈikwəl/" /></td>
              <td className="row-actions">
                <Button icon="volume" variant="ghost" small aria-label="Listen" disabled={!k || !v}
                  onClick={() => playSample(k, undefined, undefined, lesson, { [k]: v })} />
                <Button icon="trash" variant="ghost" small aria-label="Remove"
                  onClick={() => { setRows(rows.filter((_, j) => j !== i)); setDirty(true); }} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>}
      {paste !== null && (
        <div className="lexicon-paste">
          <textarea autoFocus rows={6} value={paste} onChange={(e) => setPaste(e.target.value)}
            placeholder={'One word per line, e.g.\nSQL = sequel\nSAP = /ˌɛsˌApˈi/\nLOTO = low toe\n(Columns copied from a spreadsheet work too.)'} />
          <div className="row gap-s">
            <span className="hint">{parseLexiconText(paste).length} entries found. Existing words are replaced.</span>
            <div className="grow" />
            <Button small onClick={() => setPaste(null)}>Cancel</Button>
            <Button small variant="primary" disabled={!parseLexiconText(paste).length} onClick={() => {
              const add = parseLexiconText(paste);
              const keep = rows.filter(([k]) => !add.some(([a]) => a.toLowerCase() === k.toLowerCase()));
              setRows([...keep, ...add]);
              setDirty(true);
              setPaste(null);
            }}>Add these</Button>
          </div>
        </div>
      )}
      <div className="row gap">
        <Button icon="plus" small onClick={() => setRows([...rows, ['', '']])}>Add word</Button>
        <Button small onClick={() => setPaste('')}>Paste a list…</Button>
        <Button icon="download" small disabled={!rows.length} title="Download as lexicon.txt, e.g. to share with colleagues" onClick={() => {
          const text = '# SlideSync pronunciations: word = /phonemes/ (Kokoro) or word = respelling\n'
            + rows.filter(([k, v]) => k.trim() && v.trim()).map(([k, v]) => `${k} = ${v}`).join('\n') + '\n';
          const a = document.createElement('a');
          a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
          a.download = 'lexicon.txt';
          a.click();
          URL.revokeObjectURL(a.href);
        }}>Download</Button>
        <div className="grow" />
        <Button variant="primary" small disabled={!dirty} onClick={save}>Save</Button>
      </div>
      <p className="hint">Write how a word sounds (<code>sequel</code>), or give Kokoro phonemes between slashes (<code>/kˈOkəɹO/</code>).</p>
    </div>
  );
}

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const voices = useVoices();
  const [s, setS] = useState<{ voice: string; speed: number } | null>(null);
  const [usage, setUsage] = useState<Record<string, number> | null>(null);
  useEffect(() => {
    api.settings().then(setS);
    api.storage().then(setUsage).catch(() => null);
  }, []);
  const save = async (next: { voice: string; speed: number }) => {
    setS(next);
    try {
      await api.saveSettings(next);
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };
  const clear = async (what: string[]) => {
    setUsage(await api.clearStorage(what));
    toast('Cache cleared.');
  };
  return (
    <Modal title="Settings" onClose={onClose} wide>
      <h3>Default voice</h3>
      <p className="hint">Used by lessons that don't set <code>data-voice</code> or <code>data-speed</code> themselves.</p>
      {s && (
        <div className="settings-voice">
          <select value={s.voice} aria-label="Default voice" onChange={(e) => save({ ...s, voice: e.target.value })}>
            {voices.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>
          <NumberField value={s.speed} min={0.5} max={2} step={0.05} suffix="×" onCommit={(v) => save({ ...s, speed: v ?? 1 })} />
          <Button icon="volume" onClick={() => playSample('Welcome to this training. Let us get started.', s.voice, s.speed)}>Listen</Button>
        </div>
      )}
      <h3>Pronunciations for all lessons</h3>
      <p className="hint">Your company's list: acronyms, product and team names. Decisions from a lesson's <b>Words</b> tab land here.
        Paste a list from a glossary, or download it to share with colleagues.</p>
      <LexiconEditor />
      <h3>Storage</h3>
      {usage ? (
        <div className="storage">
          <div><span>Voice cache</span><strong>{fmtBytes(usage.voice)}</strong>
            <Button small onClick={() => clear(['voice'])}>Clear</Button></div>
          <div><span>Rendered slides (incremental render)</span><strong>{fmtBytes(usage.segments)}</strong>
            <Button small onClick={() => clear(['segments'])}>Clear</Button></div>
          <div><span>Finished videos</span><strong>{fmtBytes(usage.renders)}</strong><span className="muted" style={{ fontSize: 12 }}>in each lesson's Videos</span></div>
        </div>
      ) : <p className="muted">Measuring…</p>}
    </Modal>
  );
}
