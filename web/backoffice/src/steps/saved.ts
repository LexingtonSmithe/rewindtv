// After saving (R3.10): what was saved, and "Add another link".
import type { App, View } from '../app';
import { el, fill, show } from '../dom';

export function savedLine(view: View): string {
  const s = view.saved;
  if (!s) return '';
  const where =
    s.spot[0] === null
      ? ''
      : s.spot[0] === 0
        ? ` · special ${s.spot[1]}`
        : ` · series ${s.spot[0]}, episode ${s.spot[1]}`;
  const what = s.outcome === 'held' ? 'Already held: nothing changed.' : `Saved copy ${s.copy_id}.`;
  return `${s.name ?? s.title_key}${where}. ${what}`;
}

export class SavedView {
  readonly root: HTMLElement;
  private readonly line: HTMLElement;

  constructor(app: App) {
    this.line = el('p', {});
    this.root = el(
      'section',
      { class: 'step saved', hidden: true },
      el('h2', {}, 'Saved'),
      this.line,
      el('button', { type: 'button', onclick: () => app.addAnother() }, 'Add another link'),
    );
  }

  update(view: View): void {
    show(this.root, !!view.saved);
    fill(this.line, savedLine(view));
  }
}
