// Step 3, the listing (R3.4, R3.6, R5.2): search as you type, the candidates with held ones marked, "No listing" for
// an event, and "Wrong title?" on a held one.
import type { App, View } from '../app';
import { el, fill, show } from '../dom';
import { candidateLine, heldNote } from '../text';

export class ListingStep {
  readonly root: HTMLElement;
  private readonly name: HTMLInputElement;
  private readonly year: HTMLInputElement;
  private readonly list: HTMLElement;
  private readonly status: HTMLElement;
  private readonly noListing: HTMLButtonElement;
  private readonly replacing: HTMLElement;

  constructor(private readonly app: App) {
    const search = (): void => {
      const y = Number(this.year.value);
      void app.search(this.name.value, Number.isInteger(y) && y > 0 ? y : null);
    };
    this.name = el('input', { id: 'field-listing', type: 'search', autocomplete: 'off', oninput: search });
    this.year = el('input', { type: 'number', min: 1900, max: 2030, class: 'year', oninput: search });
    this.list = el('ul', { class: 'candidates' });
    this.status = el('p', { class: 'note', 'aria-live': 'polite' });
    this.noListing = el('button', { type: 'button', onclick: () => app.chooseNoListing() }, 'No listing');
    this.replacing = el('p', { class: 'warning', 'aria-live': 'polite' });
    this.root = el(
      'section',
      { class: 'step', id: 'step-listing' },
      el('h2', {}, '3 Listing'),
      el('label', { for: 'field-listing' }, 'Name'),
      el('div', { class: 'row' }, this.name, el('label', {}, 'Year ', this.year)),
      this.status,
      this.list,
      this.noListing,
      this.replacing,
    );
  }

  update(view: View): void {
    const picked = view.form.listing;
    fill(this.status, view.searching ? 'Searching…' : view.noListing ? 'No listing: fill in its details below.' : '');
    fill(
      this.list,
      ...view.candidates.map((c) => {
        const isPicked = picked?.source === c.source && picked.id === c.id;
        const wrong = view.replacing?.held === c.held && c.held !== null;
        return el(
          'li',
          { class: isPicked ? 'picked' : '' },
          el(
            'button',
            { type: 'button', onclick: () => this.app.pickListing(c) },
            isPicked ? '✓ ' : '',
            candidateLine(c),
          ),
          ' ',
          el('a', { href: c.url, target: '_blank', rel: 'noopener' }, 'listing'),
          c.held ? ` · ${heldNote(c)} ` : null,
          c.held
            ? el(
                'button',
                { type: 'button', class: 'small', onclick: () => this.app.markWrong(wrong ? null : c) },
                wrong ? 'Not wrong' : 'Wrong title?',
              )
            : null,
        );
      }),
    );
    show(this.noListing, view.form.kind === 'event');
    fill(
      this.replacing,
      view.replacing
        ? `${view.replacing.name} is marked wrong: pick the right listing, and Save will replace it.`
        : null,
    );
  }
}
