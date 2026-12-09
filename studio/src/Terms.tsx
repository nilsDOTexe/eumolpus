import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { playSample } from './Settings';
import { termsCache } from './termsCache';
import type { Term } from './types';
import { Button, Icon, Seg, toast } from './ui';

type Choice = 'spell' | 'word' | 'suggested' | 'keep' | 'custom';
type Scope = 'all' | 'lesson';

const ph = (p: string | null) => (p ? `/${p}/` : null);

function spellLabel(text: string): string {
  if (/^[A-Z]{2,}s$/.test(text)) return `${text.slice(0, -1).split('').join('-')}s`;
  return text.split('').filter((x) => /[A-Za-z0-9]/.test(x)).join('-');
}

/** Which choice a pronunciation entry stands for. */
function choiceOf(t: Term): Choice | null {
  const v = t.entry?.value;
  if (v == null) return null;
  if (v === ph(t.spelled)) return 'spell';
  if (v === ph(t.asWord)) return 'word';
  if (t.suggested && v.toLowerCase() === t.suggested.toLowerCase()) return 'suggested';
  if (v.toLowerCase() === t.text.toLowerCase()) return 'keep';
  return 'custom';
}

function valueOf(t: Term, c: Choice, custom: string): string | null {
  if (c === 'spell') return ph(t.spelled);
  if (c === 'word') return ph(t.asWord);
  if (c === 'suggested') return t.suggested ?? null;
  if (c === 'keep') return t.text;
  return custom.trim() || null;
}

const TAG: Record<Term['kind'], string> = { acronym: 'Acronym', name: 'Name', word: 'Word', symbol: 'Math' };

const SAID: Record<string, string> = {
  spelled: 'spells it out',
  word: 'says it as a word',
  guess: "doesn't know it and guesses from the spelling",
};

/** Acronyms and names in this lesson, with one-click pronunciation decisions. */
export function TermsPanel({ lessonId, voice, version, onGo, onOpenSettings }: {
  lessonId: string; voice: string; version: string; onGo: (slide: number) => void; onOpenSettings?: () => void;
}) {
  const [terms, setTerms] = useState<Term[] | null>(() => termsCache.get(lessonId)?.terms ?? null);
  const [scope, setScope] = useState<Scope>('all');
  const [filter, setFilter] = useState<'all' | 'open'>('all');
  const [query, setQuery] = useState('');
  const [busy, setBusy] = useState<string | null>(null);

  // Show the cached list immediately, refresh in the background (also when the lesson text changed).
  const load = useCallback(() => {
    let stale = false;
    api.terms(lessonId).then((d) => {
      termsCache.set(lessonId, version, d.terms);
      if (!stale) setTerms(d.terms);
    }).catch((e) => toast((e as Error).message, 'error'));
    return () => { stale = true; };
  }, [lessonId, version]);
  useEffect(() => {
    setTerms(termsCache.get(lessonId)?.terms ?? null);
    return load();
  }, [load, lessonId]);

  /** Write decisions into the pronunciation list of the chosen scope. */
  const decide = async (items: { term: Term; value: string | null }[]) => {
    setBusy(items.length === 1 ? items[0].term.text : '*');
    try {
      const [mine, all] = await Promise.all([api.lexicon(lessonId), api.lexicon()]);
      const lists = { lesson: { ...mine.entries }, all: { ...all.entries } };
      const drop = (list: Record<string, string>, w: string) => {
        for (const k of Object.keys(list)) if (k.toLowerCase() === w.toLowerCase()) delete list[k];
      };
      for (const { term, value } of items) {
        drop(lists.lesson, term.text);
        if (scope === 'all') drop(lists.all, term.text);
        if (value) lists[scope][term.text] = value;
      }
      await api.saveLexicon(lists.lesson, lessonId);
      if (scope === 'all') await api.saveLexicon(lists.all);
      toast(items.length === 1 ? `Saved for ${scope === 'all' ? 'all lessons' : 'this lesson'}. Sentences with “${items[0].term.text}” are spoken again.`
        : `${items.length} terms saved.`);
      load();
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setBusy(null);
    }
  };

  // Like the server's warning: acronyms need a decision; names are optional.
  const open = terms?.filter((t) => !t.entry && t.kind === 'acronym') ?? [];
  const decidedCount = terms?.filter((t) => !!t.entry).length ?? 0;
  const head = (
    <>
      <div className="pane-head">
        <h2>Words</h2>
        {open.length > 0 && <span className="badge warn">{open.length} to decide</span>}
        <div className="grow" />
        {onOpenSettings && <Button small variant="ghost" icon="settings" tip="Edit company glossary in Settings" className="tip-left" onClick={onOpenSettings}>Glossary</Button>}
      </div>
      <p className="pane-sub">Acronyms and names Kokoro may say differently than your company does. Decide once:
        with <b>All lessons</b> the choice goes into your company's pronunciation list.</p>
    </>
  );
  if (!terms) return <>{head}<p className="muted">Looking for acronyms, names and math…</p></>;
  if (!terms.length) {
    return <>{head}<div className="check-ok"><Icon name="checkCircle" size={20} /> No acronyms, unusual names or math in the narration.</div></>;
  }
  const noVoice = terms.every((t) => t.phonemes === null && t.said === null);
  // Open decisions first, then the decided ones.
  const rank = (t: Term) => (t.entry ? 2 : t.kind === 'acronym' ? 0 : 1);
  const q = query.trim().toLowerCase();
  const sorted = [...terms]
    .filter((t) => (filter === 'open' ? !t.entry : true))
    .filter((t) => (!q || t.text.toLowerCase().includes(q) || (t.example ?? '').toLowerCase().includes(q)))
    .sort((a, b) => rank(a) - rank(b));
  return (
    <div className="terms">
      {head}
      <div className="terms-bar">
        <span className="muted" style={{ fontSize: 12 }}>Save for</span>
        <Seg value={scope} onChange={setScope} label="Save for" options={[{ value: 'all', label: 'All lessons' }, { value: 'lesson', label: 'This lesson' }]} />
      </div>
      {(decidedCount > 0 || terms.length >= 6) && (
        <div className="terms-filter-row">
          {decidedCount > 0 && decidedCount < terms.length && (
            <Seg value={filter} onChange={setFilter} label="Filter words" options={[
              { value: 'all', label: `All (${terms.length})` },
              { value: 'open', label: `Open (${terms.length - decidedCount})` },
            ]} />
          )}
          {terms.length >= 6 && (
            <label className="terms-search">
              <Icon name="search" size={13} />
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter words…" aria-label="Filter words" />
              {query && <button type="button" className="search-clear" aria-label="Clear filter" onClick={() => setQuery('')}><Icon name="close" size={12} /></button>}
            </label>
          )}
        </div>
      )}
      {open.filter((t) => t.kind === 'acronym').length > 1 && (
        <Button small disabled={!!busy} tip="Keep how Kokoro says every acronym that has no decision yet"
          onClick={() => decide(open.filter((t) => t.kind === 'acronym').map((t) => ({ term: t, value: t.text })))}>Keep the rest as they are</Button>
      )}
      {noVoice && <p className="note note-info">The voice engine isn't available, so Eumolpus can't tell how Kokoro says these words.</p>}
      {sorted.length === 0 ? (
        <p className="hint">No matching words. <button type="button" className="linklike" onClick={() => { setFilter('all'); setQuery(''); }}>Show all</button></p>
      ) : sorted.map((t) => (
        <TermRow key={`${t.kind}:${t.text}`} term={t} lessonId={lessonId} voice={voice} busy={busy === t.text || busy === '*'}
          onDecide={(value) => decide([{ term: t, value }])} onGo={onGo} />
      ))}
    </div>
  );
}

function TermRow({ term: t, lessonId, voice, busy, onDecide, onGo }: {
  term: Term; lessonId: string; voice: string; busy: boolean; onDecide: (value: string | null) => void; onGo: (slide: number) => void;
}) {
  const current = choiceOf(t);
  const [custom, setCustom] = useState(current === 'custom' ? t.entry!.value : '');
  useEffect(() => { if (choiceOf(t) === 'custom') setCustom(t.entry!.value); }, [t]);
  const listen = (c: Choice | null) => {
    const v = c ? valueOf(t, c, custom) : null;
    // In its sentence, so the intonation is the real one; without the saved entry when comparing.
    playSample(t.example || t.text, voice, undefined, lessonId, { [t.text]: v ?? t.text });
  };
  const options: { c: Choice; label: string; title: string }[] = [
    ...(t.kind === 'acronym' && t.spelled ? [{ c: 'spell' as Choice, label: spellLabel(t.text), title: 'Spell it out, letter by letter' }] : []),
    ...(t.kind === 'acronym' && t.asWord ? [{ c: 'word' as Choice, label: 'as a word', title: `Read it like a word (“${t.text.toLowerCase()}”)` }] : []),
    ...(t.suggested ? [{ c: 'suggested' as Choice, label: `“${t.suggested}”`, title: `Say it as “${t.suggested}”` }] : []),
    { c: 'keep', label: t.kind === 'acronym' ? 'keep' : 'sounds right', title: 'Keep how Kokoro says it now' },
  ];
  return (
    <div className={`term${t.entry ? ' decided' : t.kind === 'acronym' ? ' open' : ''}`}>
      <div className="term-head">
        <strong className="term-text">{t.text}</strong>
        <span className="tag">{TAG[t.kind]}</span>
        {t.entry && <span className="term-state ok"><Icon name="check" size={13} /> {t.entry.scope === 'all' ? 'all lessons' : 'this lesson'}</span>}
        {!t.entry && t.kind !== 'acronym' && <span className="term-state muted">optional</span>}
        <span className="muted term-where">{t.count}× · slide{t.slides.length > 1 ? 's' : ''}{' '}
          {t.slides.map((n, i) => <button type="button" key={n} className="linklike" onClick={() => onGo(n)}>{n}{i < t.slides.length - 1 ? ',' : ''}</button>)}</span>
      </div>
      <div className="term-now">
        <Button icon="volume" small variant="ghost" tip="How Kokoro says it now" onClick={() => listen(null)} />
        <span>{t.issue ? <span className="term-issue">{t.issue}</span> : t.spoken ? <>Said as “{t.spoken}”</> : t.said ? <>Kokoro {SAID[t.said]}</> : 'How Kokoro says it now'}{t.example ? <span className="muted"> · “{t.example}”</span> : null}</span>
      </div>
      <div className="term-options">
        {options.map((o) => (
          <span key={o.c} className={`term-opt${current === o.c ? ' active' : ''}`}>
            <button type="button" className="term-pick" title={o.title} disabled={busy} onClick={() => onDecide(valueOf(t, o.c, custom))}>{o.label}</button>
            <button type="button" className="term-play" aria-label={`Listen: ${o.label}`} onClick={() => listen(o.c)}><Icon name="volume" size={13} /></button>
          </span>
        ))}
        <span className={`term-opt term-custom${current === 'custom' ? ' active' : ''}`}>
          <input value={custom} placeholder="sounds like…" onChange={(e) => setCustom(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && custom.trim()) onDecide(custom.trim()); }} />
          <button type="button" className="term-play" aria-label="Listen to this spelling" disabled={!custom.trim()} onClick={() => listen('custom')}><Icon name="volume" size={13} /></button>
          <button type="button" className="term-pick" disabled={busy || !custom.trim()} onClick={() => onDecide(custom.trim())}>Use</button>
        </span>
        {t.entry && <button type="button" className="linklike term-reset" disabled={busy} onClick={() => onDecide(null)}>reset</button>}
      </div>
    </div>
  );
}
