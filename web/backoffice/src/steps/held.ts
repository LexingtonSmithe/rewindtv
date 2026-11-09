// A title the catalogue already holds (R7.8): its copies, "Search for more copies?", and "Wrong title?" for one that
// came from a listing (R5.2).
import type { App, View } from '../app';
import { el, fill } from '../dom';
import { isActive } from '../types';

const KIND_NAMES: Record<string, string> = { show: 'TV show', film: 'Film' };

export class HeldView {
  readonly root: HTMLElement;
  private readonly about: HTMLElement;
  private readonly actions: HTMLElement;

  constructor(private readonly app: App) {
    this.about = el('p', {});
    this.actions = el('p', {});
    this.root = el(
      'section',
      { class: 'step', id: 'step-held' },
      el('h2', {}, 'Already held'),
      this.about,
      this.actions,
    );
  }

  update(view: View): void {
    const h = view.held;
    if (!h) return;
    fill(
      this.about,
      `${h.name} (${KIND_NAMES[h.kind]}) is held, with ${h.copies} ${h.copies === 1 ? 'copy' : 'copies'}.`,
    );
    const running = isActive(view.job) || view.busy;
    fill(
      this.actions,
      el(
        'button',
        { type: 'button', disabled: running, onclick: () => void this.app.searchHeld() },
        'Search for more copies?',
      ),
      h.candidate ? ' ' : null,
      h.candidate
        ? el(
            'button',
            { type: 'button', class: 'small', onclick: () => this.app.markWrong(h.candidate) },
            'Wrong title?',
          )
        : null,
    );
  }
}
