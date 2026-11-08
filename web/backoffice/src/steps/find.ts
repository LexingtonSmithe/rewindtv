// The first step, find (R7.1, R7.2): one search box over TVmaze and TMDB, as the owner types; the candidates with
// their kind, held ones marked; held titles no listing matched; held events; and, only when a search found nothing,
// "No results for your title, would you like to add manually?".
import type { App, View } from '../app';
import { el, fill, show } from '../dom';
import { candidateLine, heldNote } from '../text';

const KIND_NAMES: Record<string, string> = { show: 'TV show', film: 'Film', event: 'Event' };

/** A link to edit a held title on the Titles page (title-values R4.2). */
export function valuesLink(key: string): HTMLAnchorElement {
  return el('a', { href: `./titles.html?${new URLSearchParams({ key }).toString()}` }, 'Edit');
}

export class FindStep {
  readonly root: HTMLElement;
  private readonly name: HTMLInputElement;
  private readonly year: HTMLInputElement;
  private readonly status: HTMLElement;
  private readonly list: HTMLElement;
  private readonly held: HTMLElement;
  private readonly events: HTMLElement;
  private readonly manual: HTMLElement;
  private readonly replacing: HTMLElement;

  constructor(private readonly app: App) {
    const search = (): void => {
      const y = Number(this.year.value);
      void app.search(this.name.value, Number.isInteger(y) && y > 0 ? y : null);
    };
    this.name = el('input', { id: 'field-find', type: 'search', autocomplete: 'off', oninput: search });
    this.year = el('input', { type: 'number', min: 1900, max: 2030, class: 'year', oninput: search });
    this.status = el('p', { class: 'note', 'aria-live': 'polite' });
    this.list = el('ul', { class: 'candidates' });
    this.held = el('ul', { class: 'candidates' });
    this.events = el('ul', { class: 'candidates' });
    this.manual = el('div', { class: 'manual', 'aria-live': 'polite' });
    this.replacing = el('p', { class: 'warning', 'aria-live': 'polite' });
    this.root = el(
      'section',
      { class: 'step', id: 'step-find' },
      el('h2', {}, 'Find the title'),
      el('label', { for: 'field-find' }, 'Name'),
      el('div', { class: 'row' }, this.name, el('label', {}, 'Year ', this.year)),
      this.replacing,
      this.status,
      this.list,
      this.held,
      this.events,
      this.manual,
    );
  }

  update(view: View): void {
    const f = view.find;
    fill(this.status, f.searching ? 'Searching…' : '');
    const picked = view.form.listing;
    fill(
      this.list,
      ...f.candidates.map((c) => {
        const isPicked = view.mode === 'form' && picked?.source === c.source && picked.id === c.id;
        return el(
          'li',
          { class: isPicked ? 'picked' : '' },
          el(
            'button',
            { type: 'button', onclick: () => this.app.pickCandidate(c) },
            isPicked ? '✓ ' : '',
            `${KIND_NAMES[c.kind] ?? c.kind}: ${candidateLine(c)}`,
          ),
          ' ',
          el('a', { href: c.url, target: '_blank', rel: 'noopener' }, 'listing'),
          c.held ? ` · ${heldNote(c)}` : null,
          c.held ? ' · ' : null,
          c.held ? valuesLink(c.held) : null,
        );
      }),
    );
    fill(
      this.held,
      ...f.held.map((h) =>
        el(
          'li',
          {},
          el(
            'button',
            { type: 'button', onclick: () => this.app.pickHeld(h) },
            `${KIND_NAMES[h.kind]}: ${h.name} (no listing)`,
          ),
          ` · held, ${h.copies} ${h.copies === 1 ? 'copy' : 'copies'}`,
          ' · ',
          valuesLink(h.key),
        ),
      ),
    );
    fill(
      this.events,
      ...f.events.map((e) =>
        el(
          'li',
          {},
          el('button', { type: 'button', onclick: () => this.app.pickEvent(e) }, `Event: ${e.name}`),
          ` · held, ${e.episodes} ${e.episodes === 1 ? 'episode' : 'episodes'}: add another`,
          ' · ',
          valuesLink(e.key),
        ),
      ),
    );
    show(this.manual, this.app.offerManual(view));
    fill(
      this.manual,
      el('p', {}, 'No results for your title, would you like to add manually?'),
      el('button', { type: 'button', onclick: () => this.app.addManually() }, 'Add manually'),
    );
    fill(
      this.replacing,
      view.replacing ? `${view.replacing.name} is marked wrong: find the right title, and Save will replace it.` : null,
    );
  }
}
