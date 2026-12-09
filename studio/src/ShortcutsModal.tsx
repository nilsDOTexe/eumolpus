import { Button, Modal } from './ui';

type Row = { keys: string[]; label: string };

const GROUPS: { title: string; rows: Row[] }[] = [
  {
    title: 'Playback & Navigation',
    rows: [
      { keys: ['Space'], label: 'Play / pause' },
      { keys: ['←', '→'], label: 'Step one frame back / forward' },
      { keys: ['Shift', '←', '→'], label: 'Jump 1 second back / forward' },
      { keys: ['PgUp', 'PgDn'], label: 'Previous / next slide' },
      { keys: ['Home', 'End'], label: 'Jump to start / end of lesson' },
      { keys: ['M'], label: 'Mute / unmute preview audio' },
    ],
  },
  {
    title: 'Editing & Workspace',
    rows: [
      { keys: ['Ctrl', 'Z'], label: 'Undo' },
      { keys: ['Ctrl', 'Shift', 'Z'], label: 'Redo' },
      { keys: ['Ctrl', '↵'], label: 'Apply narration text changes' },
      { keys: ['Del'], label: 'Remove selected pause or cue' },
      { keys: ['['], label: 'Show / hide the slide list' },
      { keys: ['Esc'], label: 'Deselect or close dialog' },
      { keys: ['?'], label: 'Show this shortcuts guide' },
    ],
  },
  {
    title: 'Timeline & Preview Gestures',
    rows: [
      { keys: ['Ctrl', 'Wheel'], label: 'Zoom timeline around cursor' },
      { keys: ['Shift', 'Wheel'], label: 'Scroll timeline horizontally' },
      { keys: ['Alt', 'Drag cue'], label: 'Place cue freely between words' },
      { keys: ['Shift', 'Click word'], label: 'Select a range of words for speed or voice' },
      { keys: ['Double-click text'], label: 'Edit slide text inline right in the preview' },
      { keys: ['Drag slide'], label: 'Reorder slides in the left strip' },
      { keys: ['Drop file'], label: 'Upload a new .html or .zip version anywhere in the editor' },
    ],
  },
];

export function ShortcutsModal({ onClose }: { onClose: () => void }) {
  return (
    <Modal title="Keyboard shortcuts & tips" onClose={onClose} wide
      footer={<><span className="hint" style={{ margin: 0 }}>Tip: drag the edges of the timeline or right panel to resize them; double-click an edge to reset.</span><div className="grow" /><Button variant="primary" onClick={onClose}>Got it</Button></>}>
      <div className="shortcuts-grid">
        {GROUPS.map((g) => (
          <section key={g.title} className="shortcut-group">
            <h3>{g.title}</h3>
            <ul>
              {g.rows.map((r) => (
                <li key={r.label}>
                  <span className="shortcut-label">{r.label}</span>
                  <span className="shortcut-keys">
                    {r.keys.map((k, i) => (
                      <span key={k + i} className="shortcut-key-wrap">
                        {i > 0 && <span className="shortcut-plus">+</span>}
                        <kbd>{k}</kbd>
                      </span>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </Modal>
  );
}
