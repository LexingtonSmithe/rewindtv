// The "are you sure?" prompt (R3.5a, R5.2): each override, or what a replace would delete. Y saves; N (or Escape)
// sends nothing and, for overrides, puts every overridden field back so the owner looks again.
import type { App, View } from '../app';
import { el, fill, show } from '../dom';

export class PromptView {
  readonly root: HTMLElement;
  private readonly lines: HTMLElement;
  private readonly yes: HTMLButtonElement;
  private open = false;

  constructor(private readonly app: App) {
    this.lines = el('div', { class: 'lines' });
    this.yes = el('button', { type: 'button', onclick: () => void app.answerPrompt(true) }, 'Yes (Y)');
    const no = el('button', { type: 'button', onclick: () => void app.answerPrompt(false) }, 'No (N)');
    this.root = el(
      'div',
      { class: 'prompt', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'prompt-title', hidden: true },
      el(
        'div',
        { class: 'box' },
        el('h2', { id: 'prompt-title' }, 'Are you sure?'),
        this.lines,
        el('p', {}, this.yes, ' ', no),
      ),
    );
    document.addEventListener('keydown', (e) => this.key(e));
  }

  private key(e: KeyboardEvent): void {
    if (!this.open) return;
    const k = e.key.toLowerCase();
    if (k === 'y') void this.app.answerPrompt(true);
    else if (k === 'n' || k === 'escape') void this.app.answerPrompt(false);
    else return;
    e.preventDefault();
  }

  update(view: View): void {
    const prompt = view.prompt;
    this.open = !!prompt;
    show(this.root, this.open);
    fill(this.lines, ...(prompt?.lines ?? []).map((l) => el('p', {}, l)));
    if (prompt) this.yes.focus();
  }
}
