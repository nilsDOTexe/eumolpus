import { useEffect, useMemo, useRef, useState } from 'react';
import { api, urls } from './api';
import { navigate } from './nav';
import type { DirectionPackInfo, UploadDiff } from './types';
import { Button, Icon, Modal, Seg, Spinner, fmtBytes, toast } from './ui';

type DeckMode = 'hybrid' | 'exact-ooxml' | 'pdf-cinema';

function stripJsonFence(raw: string): string {
  const s = raw.trim();
  const m = s.match(/^```(?:json)?\s*\n([\s\S]*?)\n```$/i);
  return m ? m[1].trim() : s;
}

/**
 * Import a PowerPoint (.pptx), a PowerPoint PDF export (.pdf), or a standalone PDF slide deck.
 * Builds the lesson plus the Studio Direction Pack (annotated maps, clusters, reading order, starter plan).
 */
export function ImportDeckDialog({
  initialPptx = null,
  initialPdf = null,
  initialFonts = [],
  onClose,
}: {
  initialPptx?: File | null;
  initialPdf?: File | null;
  initialFonts?: File[];
  onClose: () => void;
}) {
  const [pptx, setPptx] = useState<File | null>(initialPptx);
  const [pdf, setPdf] = useState<File | null>(initialPdf);
  const [fonts, setFonts] = useState<File[]>(initialFonts);
  const [mode, setMode] = useState<DeckMode>(initialPptx ? 'hybrid' : initialPdf ? 'pdf-cinema' : 'hybrid');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pptxInput = useRef<HTMLInputElement>(null);
  const pdfInput = useRef<HTMLInputElement>(null);
  const fontsInput = useRef<HTMLInputElement>(null);

  const pickPptx = (f: File | null) => {
    setError(null);
    setPptx(f);
    if (f && mode === 'pdf-cinema') setMode('hybrid');
  };
  const pickPdf = (f: File | null) => {
    setError(null);
    setPdf(f);
    if (f && !pptx) setMode('pdf-cinema');
  };

  const canSubmit = !busy && (mode === 'pdf-cinema' ? !!pdf : !!pptx);
  const missingPdfForPptx = !!pptx && !pdf && mode !== 'pdf-cinema';

  const submit = async () => {
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.importDeck({
        pptx: mode === 'pdf-cinema' ? undefined : pptx ?? undefined,
        pdf: pdf ?? undefined,
        fonts,
        mode,
      });
      const fb = res.fallbackSlides.length
        ? ` · ${res.fallbackSlides.length} slide${res.fallbackSlides.length === 1 ? '' : 's'} upgraded from PDF`
        : '';
      toast(`Imported ${res.slides} slides${fb}. Direction Pack is ready.`);
      onClose();
      navigate(`/lesson/${encodeURIComponent(res.id)}?pack=1`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal
      title="Import PowerPoint or PDF deck"
      onClose={busy ? () => {} : onClose}
      wide
      footer={
        <>
          <div className="grow" />
          <Button disabled={busy} onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!canSubmit} onClick={submit}>
            {busy ? <><Spinner size={14} /> Importing deck…</> : 'Import & build Direction Pack'}
          </Button>
        </>
      }
    >
      <p className="hint" style={{ marginTop: 0 }}>
        Studio converts your slides into a clean Eumolpus lesson and builds a <b>Direction Pack</b> (annotated slide map,
        grouped visual clusters, and causal reading order) so Copilot gets animation order right on the first pass.
      </p>

      <div className="deck-slots">
        <div
          className={`deck-slot${pptx ? ' filled' : ''}`}
          onDragOver={(e) => { e.preventDefault(); }}
          onDrop={(e) => {
            e.preventDefault();
            const f = Array.from(e.dataTransfer.files).find((x) => /\.pptx$/i.test(x.name));
            if (f) pickPptx(f);
          }}
        >
          <div className="deck-slot-head">
            <span className="deck-step-badge">1</span>
            <div>
              <strong>PowerPoint deck (<code>.pptx</code>)</strong>
              <small className="muted">Shapes, text, tables, charts, speaker notes &amp; timings</small>
            </div>
            <div className="grow" />
            {pptx ? (
              <Button small variant="ghost" icon="close" tip="Remove .pptx" disabled={busy} onClick={() => pickPptx(null)} />
            ) : (
              <Button small icon="upload" disabled={busy} onClick={() => pptxInput.current?.click()}>Choose .pptx</Button>
            )}
          </div>
          {pptx && (
            <div className="deck-file-pill">
              <Icon name="checkCircle" size={14} />
              <span className="clip">{pptx.name}</span>
              <span className="muted mono">{fmtBytes(pptx.size)}</span>
            </div>
          )}
          <input
            ref={pptxInput}
            type="file"
            accept=".pptx"
            hidden
            onChange={(e) => { const f = e.target.files?.[0]; if (f) pickPptx(f); e.target.value = ''; }}
          />
        </div>

        <div
          className={`deck-slot${pdf ? ' filled' : ''}`}
          onDragOver={(e) => { e.preventDefault(); }}
          onDrop={(e) => {
            e.preventDefault();
            const f = Array.from(e.dataTransfer.files).find((x) => /\.(pdf|zip)$/i.test(x.name));
            if (f) pickPdf(f);
          }}
        >
          <div className="deck-slot-head">
            <span className="deck-step-badge">2</span>
            <div>
              <strong>PDF export (<code>.pdf</code>)</strong>
              <small className="muted">
                {pptx
                  ? 'Export from PowerPoint (File → Save as PDF). Required by Copilot alongside .pptx.'
                  : 'For a PDF-only slide deck, Studio creates a Guided Cinema lesson with region spotlights.'}
              </small>
            </div>
            <div className="grow" />
            {pdf ? (
              <Button small variant="ghost" icon="close" tip="Remove .pdf" disabled={busy} onClick={() => pickPdf(null)} />
            ) : (
              <Button small icon="upload" disabled={busy} onClick={() => pdfInput.current?.click()}>Choose .pdf</Button>
            )}
          </div>
          {pdf && (
            <div className="deck-file-pill">
              <Icon name="checkCircle" size={14} />
              <span className="clip">{pdf.name}</span>
              <span className="muted mono">{fmtBytes(pdf.size)}</span>
            </div>
          )}
          <input
            ref={pdfInput}
            type="file"
            accept=".pdf,.zip"
            hidden
            onChange={(e) => { const f = e.target.files?.[0]; if (f) pickPdf(f); e.target.value = ''; }}
          />
        </div>

        <div className="deck-slot compact">
          <div className="deck-slot-head">
            <span className="deck-step-badge muted-badge">Opt</span>
            <div>
              <strong>Brand fonts</strong>
              <small className="muted">Optional <code>.ttf</code> / <code>.otf</code> / <code>.woff2</code> files used by the deck</small>
            </div>
            <div className="grow" />
            {fonts.length > 0 && (
              <Button small variant="ghost" disabled={busy} onClick={() => setFonts([])}>Clear ({fonts.length})</Button>
            )}
            <Button small disabled={busy} onClick={() => fontsInput.current?.click()}>Add fonts</Button>
          </div>
          {fonts.length > 0 && (
            <div className="deck-font-list">
              {fonts.map((f) => <span key={f.name} className="pill">{f.name}</span>)}
            </div>
          )}
          <input
            ref={fontsInput}
            type="file"
            accept=".ttf,.otf,.woff,.woff2"
            multiple
            hidden
            onChange={(e) => {
              const list = Array.from(e.target.files ?? []);
              if (list.length) setFonts((prev) => [...prev, ...list]);
              e.target.value = '';
            }}
          />
        </div>
      </div>

      <div className="deck-mode-row">
        <span className="field-label">Conversion mode</span>
        <Seg
          value={mode}
          onChange={setMode}
          label="Conversion mode"
          options={[
            { value: 'hybrid', label: 'Hybrid OOXML + PDF fallback', disabled: !pptx || busy, title: 'Editable PowerPoint elements; SmartArt/3D slides automatically use the PDF image' },
            { value: 'exact-ooxml', label: 'Exact OOXML only', disabled: !pptx || busy, title: 'Keep every slide as editable OOXML shapes, even if warnings occur' },
            { value: 'pdf-cinema', label: 'PDF Guided Cinema', disabled: !pdf || busy, title: 'High-resolution PDF slide pages with camera focus/pan/mark regions' },
          ]}
        />
      </div>

      {missingPdfForPptx && (
        <div className="note note-warn" style={{ marginTop: 10 }}>
          <Icon name="warn" size={15} />
          <span>
            <b>Tip:</b> Attach PowerPoint&apos;s PDF export too (<code>File → Save as PDF</code>). The Copilot agent requires
            <b> .pptx + .pdf + Studio Direction Pack</b> together so it can see exact visual layout and fix SmartArt/font fallbacks.
          </span>
        </div>
      )}

      {error && <div className="note note-error" style={{ marginTop: 10 }}><Icon name="error" size={15} /> {error}</div>}
    </Modal>
  );
}

/**
 * Show the Studio Direction Pack for an imported PowerPoint/PDF deck:
 * preview annotated slide maps, download the pack, copy the Copilot prompt,
 * and paste/upload Copilot's plan.json back into Studio with diff + ORDER OK verification.
 */
export function DirectionPackDialog({
  id,
  onClose,
  onStaged,
}: {
  id: string;
  onClose: () => void;
  onStaged: (diff: UploadDiff) => void;
}) {
  const [pack, setPack] = useState<DirectionPackInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedSlide, setSelectedSlide] = useState<number | null>(null);
  const [extraNote, setExtraNote] = useState('');
  const [planText, setPlanText] = useState('');
  const [applying, setApplying] = useState(false);
  const [planError, setPlanError] = useState<string | null>(null);
  const planFile = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setLoading(true);
    api.directionPack(id)
      .then((d) => setPack(d))
      .catch((e) => toast((e as Error).message, 'error'))
      .finally(() => setLoading(false));
  }, [id]);

  const promptText = useMemo(() => {
    const base = pack?.prompt?.trim() ?? '';
    const note = extraNote.trim();
    if (!note) return base;
    return `${base}\n\nAdditional instructions for this deck:\n${note}`;
  }, [pack?.prompt, extraNote]);

  const copyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(promptText);
      toast('Copilot prompt copied. Attach all required files and paste it into Copilot.');
    } catch {
      toast('Copying is not allowed here: select the prompt and press Ctrl+C.', 'error');
    }
  };

  const submitPlan = async (raw: string) => {
    const clean = stripJsonFence(raw);
    if (!clean) {
      setPlanError('Paste plan.json from Copilot or choose a .json file first.');
      return;
    }
    let parsed: unknown;
    try {
      parsed = JSON.parse(clean);
    } catch (e) {
      setPlanError(`Not valid JSON: ${(e as Error).message}`);
      return;
    }
    setApplying(true);
    setPlanError(null);
    try {
      const staged = await api.applyPlan(id, parsed, true);
      onClose();
      onStaged(staged);
    } catch (e) {
      setPlanError((e as Error).message);
      setApplying(false);
    }
  };

  const onPickPlanFile = async (f: File) => {
    try {
      const text = await f.text();
      setPlanText(text);
      setPlanError(null);
      await submitPlan(text);
    } catch (e) {
      setPlanError((e as Error).message);
    }
  };

  const isPdfOnly = pack?.sourceKind === 'pdf';
  const mapUrl = selectedSlide != null
    ? urls.directionPack(id, 'map', selectedSlide)
    : urls.directionPack(id, 'map');

  return (
    <Modal
      title="Copilot Direction Pack"
      onClose={onClose}
      wide
      footer={<><div className="grow" /><Button onClick={onClose}>Close</Button></>}
    >
      {loading ? (
        <div className="row gap-s" style={{ padding: '18px 0' }}><Spinner size={16} /><span className="muted">Loading Direction Pack…</span></div>
      ) : !pack?.available ? (
        <p className="hint">This lesson does not have a Studio Direction Pack (it was imported as HTML rather than a PowerPoint/PDF deck).</p>
      ) : (
        <ol className="export-steps deck-pack-steps">
          <li>
            <div className="row gap-s" style={{ flexWrap: 'wrap' }}>
              <strong>Download the Studio Direction Pack</strong>
              <span className="pill">{isPdfOnly ? 'PDF Guided Cinema' : pack.pdfAttached ? 'PPTX + PDF' : 'PPTX only'}</span>
              {pack.slides && <span className="pill">{pack.slides.length} slides</span>}
              {!!pack.fallbackSlides?.length && (
                <span className="pill warn">PDF fallback: slide {pack.fallbackSlides.join(', ')}</span>
              )}
              <div className="grow" />
              <a className="btn btn-primary btn-sm" href={urls.directionPack(id, 'zip')} download>
                <Icon name="download" size={14} /><span>direction-pack.zip</span>
              </a>
            </div>
            <div className="row gap-s" style={{ marginTop: 6, flexWrap: 'wrap' }}>
              <a className="btn btn-ghost btn-sm" href={urls.directionPack(id, 'brief')} download>
                <Icon name="download" size={13} /><span>deck-brief.json</span>
              </a>
              {pack.hasOverview && (
                <a className="btn btn-ghost btn-sm" href={urls.directionPack(id, 'map')} download="slides-annotated.png">
                  <Icon name="download" size={13} /><span>slides-annotated.png</span>
                </a>
              )}
              <a className="btn btn-ghost btn-sm" href={urls.directionPack(id, 'starter')} download>
                <Icon name="download" size={13} /><span>starter-plan.json</span>
              </a>
            </div>

            {pack.hasOverview && (
              <div className="deck-map-box">
                <div className="deck-map-bar">
                  <span className="muted">
                    {selectedSlide != null ? `Slide ${selectedSlide} annotated clusters` : 'Annotated contact sheet (green = C0..Ck clusters, cyan = reveal order)'}
                  </span>
                  <div className="grow" />
                  <div className="deck-map-pills">
                    <button type="button" className={`map-chip${selectedSlide === null ? ' active' : ''}`} onClick={() => setSelectedSlide(null)}>All</button>
                    {(pack.slides ?? []).map((s) => (
                      <button
                        key={s.number}
                        type="button"
                        className={`map-chip${selectedSlide === s.number ? ' active' : ''}`}
                        title={`Slide ${s.number}: ${s.title || '(untitled)'} · ${s.clusters} clusters`}
                        onClick={() => setSelectedSlide(s.number)}
                      >
                        {s.number}
                      </button>
                    ))}
                  </div>
                </div>
                <a href={mapUrl} target="_blank" rel="noreferrer" title="Open full size in a new tab">
                  <img className="deck-map-img" src={mapUrl} alt="Annotated slide map" />
                </a>
              </div>
            )}

            {!!pack.warnings?.length && (
              <details className="deck-warnings">
                <summary>{pack.warnings.length} import notice{pack.warnings.length === 1 ? '' : 's'}</summary>
                <ul>{pack.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
              </details>
            )}
          </li>

          <li>
            <div className="row gap-s">
              <strong>Attach required files in Copilot &amp; paste this prompt</strong>
              <div className="grow" />
              <Button small variant="primary" icon="copy" onClick={copyPrompt}>Copy prompt</Button>
            </div>
            <div className="deck-checklist">
              {isPdfOnly ? (
                <>
                  <span><b>Attach both to Copilot:</b></span>
                  <span className="pill ok">1. Your .pdf deck</span>
                  <span className="pill ok">2. Studio&apos;s direction-pack.zip</span>
                </>
              ) : (
                <>
                  <span><b>Attach all 3 to Copilot:</b></span>
                  <span className="pill ok">1. Your .pptx</span>
                  <span className={`pill ${pack.pdfAttached ? 'ok' : 'warn'}`}>2. PowerPoint .pdf export</span>
                  <span className="pill ok">3. Studio&apos;s direction-pack.zip</span>
                </>
              )}
            </div>
            <textarea
              className="export-request"
              rows={2}
              value={extraNote}
              onChange={(e) => setExtraNote(e.target.value)}
              placeholder="Optional notes for Copilot (e.g. target audience, pace, what to emphasize on slide 3)…"
            />
            <pre className="export-message">{promptText}</pre>
          </li>

          <li>
            <div className="row gap-s">
              <strong>Apply Copilot&apos;s <code>plan.json</code></strong>
              <div className="grow" />
              <Button small icon="upload" disabled={applying} onClick={() => planFile.current?.click()}>
                Upload plan.json
              </Button>
              <input
                ref={planFile}
                type="file"
                accept=".json,application/json"
                hidden
                onChange={(e) => { const f = e.target.files?.[0]; if (f) void onPickPlanFile(f); e.target.value = ''; }}
              />
            </div>
            <p className="hint" style={{ margin: '4px 0 6px' }}>
              Upload the <code>plan.json</code> Copilot returns (or paste it below). Studio checks <b>DESIGN KEPT</b> and
              <b> ORDER OK</b> and shows a slide-by-slide diff before replacing your lesson.
            </p>
            <textarea
              className="export-request mono"
              rows={4}
              value={planText}
              onChange={(e) => { setPlanText(e.target.value); setPlanError(null); }}
              placeholder='Paste plan.json here (```json fences are stripped automatically)…'
            />
            {planError && <div className="note note-error" style={{ marginTop: 6 }}><Icon name="error" size={14} /> {planError}</div>}
            <div className="row gap-s" style={{ marginTop: 8 }}>
              <div className="grow" />
              <Button small variant="primary" disabled={applying || !planText.trim()} onClick={() => void submitPlan(planText)}>
                {applying ? <><Spinner size={12} /> Checking plan…</> : 'Preview & apply plan'}
              </Button>
            </div>
          </li>
        </ol>
      )}
    </Modal>
  );
}
