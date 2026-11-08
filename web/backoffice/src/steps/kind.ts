// Step 2, what it is (R3.3, R3.5b): TV show, film or event, with the listing's suggestion when it differs.
import type { App, View } from '../app';
import { el, fill } from '../dom';
import type { Kind } from '../types';

export class KindStep {
  readonly root: HTMLElement;
  private readonly choices: HTMLElement;
  private readonly suggestion: HTMLElement;

  constructor(private readonly app: App) {
    this.choices = el('div', { class: 'choices', role: 'radiogroup', 'aria-label': 'Kind', id: 'field-kind' });
    this.suggestion = el('p', { class: 'note', 'aria-live': 'polite' });
    this.root = el(
      'section',
      { class: 'step', id: 'step-kind' },
      el('h2', {}, '2 What it is'),
      this.choices,
      this.suggestion,
    );
  }

  update(view: View): void {
    const kinds = view.choices?.kinds ?? [];
    fill(
      this.choices,
      ...kinds.map((k) =>
        el(
          'label',
          { class: 'choice' },
          el('input', {
            type: 'radio',
            name: 'kind',
            value: k.value,
            checked: view.form.kind === k.value,
            onchange: () => this.app.setKind(k.value as Kind),
          }),
          ` ${k.label}`,
        ),
      ),
    );
    const suggested = view.preview?.suggested_kind;
    if (suggested && suggested !== view.form.kind) {
      const label = kinds.find((k) => k.value === suggested)?.label ?? suggested;
      fill(
        this.suggestion,
        `${view.preview?.suggested_why ?? ''}. `,
        el('button', { type: 'button', onclick: () => this.app.setKind(suggested) }, `Make it ${label.toLowerCase()}`),
      );
    } else {
      fill(this.suggestion);
    }
  }
}
