// The first step, find (R7.1, R7.2): one search box over TVmaze and TMDB, as the owner types; the candidates in two
// columns, TV or Film, held ones marked; held titles no listing matched; held events; and, only when a search found
// nothing, "No results for your title, would you like to add manually?". Picking one folds the results away to a
// line saying what was picked, with "Change" to open them again.
import type { App, View } from '../app';
import { el, fill, show } from '../dom';
import { heldNote, years } from '../text';
import type { FoundCandidate } from '../types';

const KIND_NAMES: Record<string, string> = { show: 'TV show', film: 'Film', event: 'Event' };

/** A link to edit a held title on the Titles page (title-values R4.2). */
export function valuesLink(key: string): HTMLAnchorElement {
  return el('a', { href: `./titles.html?${new URLSearchParams({ key }).toString()}` }, 'Edit');
}

/** A candidate as its column shows it: "Red Dwarf, 1988–2020". */
export function resultLine(c: FoundCandidate): string {
  const y = years(c.years[0], c.years[1]);
  return c.name + (y ? `, ${y}` : '');
}

/** What was picked, for the folded line: "TV: Red Dwarf, 1988–2020"; null when nothing has been. */
export function pickedLine(view: View): string | null {
  if (view.mode === 'held' && view.held) {
    return `${KIND_NAMES[view.held.kind] ?? view.held.kind}: ${view.held.name} (held)`;
  }
  if (view.mode !== 'form') return null;
  const l = view.form.listing;
  const c = l ? view.find.candidates.find((x) => x.source === l.source && x.id === l.id) : undefined;
  if (c) return `${c.source === 'tvmaze' ? 'TV' : 'Film'}: ${resultLine(c)}`;
  return view.noListing ? `Adding by hand: ${view.form.title || view.find.name}` : null;
}

export class FindStep {
  readonly root: HTMLElement;
  private readonly name: HTMLInputElement;
  private readonly year: HTMLInputElement;
  private readonly status: HTMLElement;
  private readonly results: HTMLElement;
  private readonly columns: HTMLElement;
  private readonly tv: HTMLElement;
  private readonly films: HTMLElement;
  private readonly held: HTMLElement;
  private readonly events: HTMLElement;
  private readonly manual: HTMLElement;
  private readonly picked: HTMLElement;
  private readonly replacing: HTMLElement;
  private open = false; // the owner asked to see the results again after picking
  private last: View | null = null;

  constructor(private readonly app: App) {
    const search = (): void => {
      this.open = true;
      const y = Number(this.year.value);
      void app.search(this.name.value, Number.isInteger(y) && y > 0 ? y : null);
    };
    this.name = el('input', { id: 'field-find', type: 'search', autocomplete: 'off', oninput: search });
    this.year = el('input', { type: 'number', min: 1900, max: 2030, class: 'year', oninput: search });
    this.status = el('p', { class: 'note', 'aria-live': 'polite' });
    this.tv = el('ul', { class: 'candidates' });
    this.films = el('ul', { class: 'candidates' });
    this.columns = el(
      'div',
      { class: 'columns' },
      el('div', { class: 'column' }, el('h3', {}, 'TV'), this.tv),
      el('div', { class: 'or' }, 'OR'),
      el('div', { class: 'column' }, el('h3', {}, 'Film'), this.films),
    );
    this.held = el('ul', { class: 'candidates' });
    this.events = el('ul', { class: 'candidates' });
    this.manual = el('div', { class: 'manual', 'aria-live': 'polite' });
    this.results = el('div', { class: 'results' }, this.columns, this.held, this.events, this.manual);
    this.picked = el('p', { class: 'picked-line', 'aria-live': 'polite' });
    this.replacing = el('p', { class: 'warning', 'aria-live': 'polite' });
    this.root = el(
      'section',
      { class: 'step', id: 'step-find' },
      el('h2', {}, 'Find the title'),
      el('label', { for: 'field-find' }, 'Name'),
      el('div', { class: 'row' }, this.name, el('label', {}, 'Year ', this.year)),
      this.replacing,
      this.status,
      this.picked,
      this.results,
    );
  }

  /** Pick something: the results fold away. */
  private pick(then: () => unknown): void {
    this.open = false;
    void then();
  }

  private candidate(c: FoundCandidate, view: View): HTMLElement {
    const l = view.form.listing;
    const isPicked = view.mode === 'form' && l?.source === c.source && l.id === c.id;
    return el(
      'li',
      { class: isPicked ? 'picked' : '' },
      el(
        'button',
        { type: 'button', onclick: () => this.pick(() => this.app.pickCandidate(c)) },
        isPicked ? '✓ ' : '',
        resultLine(c),
        c.kind === 'event' ? ' (event)' : '',
      ),
      ' ',
      el('a', { href: c.url, target: '_blank', rel: 'noopener' }, 'listing'),
      c.held ? ` · ${heldNote(c)}` : null,
      c.held ? ' · ' : null,
      c.held ? valuesLink(c.held) : null,
    );
  }

  private column(list: HTMLElement, found: FoundCandidate[], view: View): void {
    fill(list, ...(found.length ? found.map((c) => this.candidate(c, view)) : [el('li', { class: 'note' }, 'None')]));
  }

  update(view: View): void {
    this.last = view;
    const f = view.find;
    fill(this.status, f.searching ? 'Searching…' : '');
    const line = pickedLine(view);
    const folded = line !== null && !this.open;
    show(this.picked, folded);
    show(this.results, !folded);
    const reopen = (): void => {
      this.open = true;
      if (this.last) this.update(this.last);
    };
    fill(this.picked, line, ' ', el('button', { type: 'button', onclick: reopen }, 'Change'));
    show(this.columns, f.candidates.length > 0);
    this.column(
      this.tv,
      f.candidates.filter((c) => c.source === 'tvmaze'),
      view,
    );
    this.column(
      this.films,
      f.candidates.filter((c) => c.source !== 'tvmaze'),
      view,
    );
    fill(
      this.held,
      ...f.held.map((h) =>
        el(
          'li',
          {},
          el(
            'button',
            { type: 'button', onclick: () => this.pick(() => this.app.pickHeld(h)) },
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
          el('button', { type: 'button', onclick: () => this.pick(() => this.app.pickEvent(e)) }, `Event: ${e.name}`),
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
      el('button', { type: 'button', onclick: () => this.pick(() => this.app.addManually()) }, 'Add manually'),
    );
    fill(
      this.replacing,
      view.replacing ? `${view.replacing.name} is marked wrong: find the right title, and Save will replace it.` : null,
    );
  }
}
