// The copy searches under way (back-office R7.10): the one running, with how far it has got, and the ones waiting
// their turn, each with Cancel. Shown on the add page while there are any, so the owner can carry on adding titles.
import type { App, View } from '../app';
import { el, fill } from '../dom';
import { progressLine } from './job';

export class QueuePanel {
  readonly root: HTMLElement;
  private readonly list: HTMLElement;
  private readonly note: HTMLElement;

  constructor(private readonly app: App) {
    this.list = el('ol', { class: 'queue' });
    this.note = el('p', { class: 'note' });
    this.root = el(
      'section',
      { class: 'step', id: 'queue', 'aria-live': 'polite' },
      el('h2', {}, 'Searches'),
      this.note,
      this.list,
    );
  }

  update(view: View): void {
    const { running, waiting } = view.queue;
    this.root.hidden = !running && waiting.length === 0;
    fill(this.note, view.queued ?? '');
    this.note.hidden = !view.queued;
    fill(
      this.list,
      running
        ? el('li', { class: 'running' }, el('b', {}, running.name), ` · searching · ${progressLine(running)}`)
        : null,
      ...waiting.map((job) =>
        el(
          'li',
          {},
          el('b', {}, job.name),
          ' · waiting ',
          el(
            'button',
            {
              type: 'button',
              class: 'small',
              'aria-label': `Cancel the search for ${job.name}`,
              onclick: () => void this.app.cancelJob(job.id),
            },
            'Cancel',
          ),
        ),
      ),
    );
  }
}
