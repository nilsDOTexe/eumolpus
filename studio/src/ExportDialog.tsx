import { useMemo, useState } from 'react';
import { urls } from './api';
import type { Issue, LayoutIssue, LessonState } from './types';
import { Button, Icon, Modal, toast } from './ui';

/**
 * Take the current version back to Copilot: the HTML (with every Studio edit) and a message that
 * tells Copilot to continue from this file and fix what SlideSync found.
 */
export function ExportDialog({ id, state, layout, onClose }: {
  id: string; state: LessonState; layout: LayoutIssue[]; onClose: () => void;
}) {
  const [request, setRequest] = useState('');
  const name = state.meta.filename || 'lesson.html';
  const file = state.hasFiles ? name.replace(/\.html?$/i, '') + '.zip' : name;
  const problems = useMemo(() => {
    const list: string[] = [];
    const where = (i: { slide: number | null; line?: number | null }) =>
      [i.slide ? `Slide ${i.slide}` : null, i.line ? `line ${i.line}` : null].filter(Boolean).join(', ');
    for (const i of state.issues as Issue[]) {
      if (i.kind === 'terms') continue; // pronunciation is decided in SlideSync, not in the HTML
      list.push(`- ${i.level === 'error' ? 'ERROR' : 'Warning'}${where(i) ? ` (${where(i)})` : ''}: ${i.message}`);
    }
    for (const l of layout) {
      list.push(`- Warning (Slide ${l.slide + 1}): “${l.label}” ${l.kind === 'outside' ? 'reaches outside the slide' : 'is cut off: its content does not fit'}.`);
    }
    return list;
  }, [state.issues, layout]);

  const message = [
    `Here is the current version of my SlideSync lesson (${file}). I changed it in SlideSync Studio, so use this file as the starting point, not an earlier version from this chat. Keep everything SlideSync added in the parts you don't change: cue offsets like [click +0.3], [pause], [voice], [mark], data-duration, data-delay, data-lead-in, data-tail, data-transition and data-mark.`,
    problems.length ? `\nSlideSync found these problems. Please fix them:\n${problems.join('\n')}` : '',
    request.trim() ? `\nPlease change this:\n${request.trim()}` : '',
    '\nCheck the lesson with the checker and give me the new file.',
  ].join('\n').replace(/\n{3,}/g, '\n\n');

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message);
      toast('Message copied. Paste it into the Copilot chat together with the file.');
    } catch {
      toast('Copying is not allowed here: select the text and press Ctrl+C.', 'error');
    }
  };

  return (
    <Modal title="Export the current version" onClose={onClose} wide
      footer={<><div className="grow" /><Button onClick={onClose}>Done</Button></>}>
      <p className="hint">Copilot still has the version you uploaded. Everything you changed here (moved cues, pauses,
        durations, voices, transitions, marks) is only in this export, so give Copilot this file before you ask for more changes.</p>
      <ol className="export-steps">
        <li>
          <div className="row gap-s">
            <strong>Download the lesson</strong>
            <div className="grow" />
            <a className="btn btn-primary btn-sm" href={urls.download(id, state.hasFiles)} download>
              <Icon name="download" size={15} /><span>{file}</span></a>
            {state.hasFiles && <a className="btn btn-ghost btn-sm" href={urls.download(id)} download title="Only the HTML, without images and fonts">HTML only</a>}
          </div>
          {state.hasFiles && <p className="hint">The zip contains the HTML and its images and fonts.</p>}
        </li>
        <li>
          <strong>What should Copilot change?</strong> <span className="muted">(optional)</span>
          <textarea className="export-request" rows={3} value={request} onChange={(e) => setRequest(e.target.value)}
            placeholder="e.g. Shorten slide 3 and add a slide about loading ramps after it." />
        </li>
        <li>
          <div className="row gap-s">
            <strong>Copy the message for Copilot</strong>
            <span className="muted">{problems.length ? `${problems.length} problem(s) from the check included` : 'no open problems'}</span>
            <div className="grow" />
            <Button small variant="primary" icon="copy" onClick={copy}>Copy</Button>
          </div>
          <pre className="export-message">{message}</pre>
        </li>
        <li><strong>In the Copilot chat,</strong> attach the file, paste the message and send it. Upload the file
          Copilot gives back with <b>Upload</b>; Studio shows what changed before it replaces this version.</li>
      </ol>
    </Modal>
  );
}
