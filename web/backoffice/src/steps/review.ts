// Step 6, review (R3.8, R3.9): what still stops Save, each linked to its field; the channels that would take it, by
// profile, with the reason for each that wouldn't; then Save (or "Replace and save" for a wrong title).
import type { App, View } from '../app';
import { el, fill } from '../dom';
import { byProfile, fieldName } from '../text';

export class ReviewStep {
  readonly root: HTMLElement;
  private readonly missing: HTMLElement;
  private readonly problems: HTMLElement;
  private readonly channels: HTMLElement;
  readonly save: HTMLButtonElement;

  constructor(private readonly app: App) {
    this.missing = el('div', { class: 'missing', 'aria-live': 'polite' });
    this.problems = el('ul', { class: 'problems', 'aria-live': 'assertive' });
    this.channels = el('div', { class: 'channels' });
    this.save = el('button', { type: 'button', class: 'save', onclick: () => void app.requestSave() }, 'Save');
    this.root = el(
      'section',
      { class: 'step', id: 'step-review' },
      el('h2', {}, 'Review'),
      this.missing,
      this.problems,
      this.channels,
      this.save,
    );
  }

  update(view: View): void {
    const missing = this.app.missing(view).filter((f) => f !== 'preview');
    this.root.hidden = !!view.job && view.job.state !== 'failed' && view.job.state !== 'cancelled' && !view.attach;
    fill(
      this.missing,
      view.previewing ? el('p', { class: 'note' }, 'Working it out…') : null,
      missing.length
        ? el(
            'p',
            {},
            'Still needed: ',
            ...missing.flatMap((f, i) => [
              i ? ', ' : '',
              el('a', { href: `#field-${f === 'season' ? 'episode' : f}` }, fieldName(f)),
            ]),
          )
        : null,
    );
    fill(
      this.problems,
      ...view.problems
        .filter((p) => !['link', 'file'].includes(p.field))
        .map((p) => el('li', {}, `${fieldName(p.field)}: ${p.message}`)),
    );
    const channels = view.preview?.channels ?? [];
    const taking = channels.filter((c) => c.takes);
    fill(
      this.channels,
      channels.length && !taking.length ? el('p', { class: 'warning' }, 'No channel would take this.') : null,
      ...byProfile(channels).map(([profile, list]) =>
        el(
          'details',
          { open: list.some((c) => c.takes) },
          el('summary', {}, `${profile}: ${list.filter((c) => c.takes).length} of ${list.length} channels`),
          el(
            'ul',
            {},
            ...list.map((c) =>
              el('li', { class: c.takes ? 'takes' : 'not' }, c.takes ? `✓ ${c.name}` : `${c.name}: ${c.why}`),
            ),
          ),
        ),
      ),
    );
    this.save.disabled = !this.app.canSave(view);
    fill(this.save, this.app.buttonText(view));
  }
}
