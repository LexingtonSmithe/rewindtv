// Step 5, where the copy goes (R3.7): a show's episode from its listing, nothing for a film, an event's episode
// (a held one, or who played and the date). The owner always sees and confirms the spot.
import type { App, View } from '../app';
import { el, fill, setValue, show } from '../dom';
import { day, episodeLabel } from '../text';

export function spotSummary(view: View): string {
  const f = view.form;
  if (f.kind === 'film') return 'The whole film: one copy of it.';
  if (f.kind === 'show') {
    const e = view.preview?.episodes.find(
      (x) => x.season === Number(f.spot.season) && x.number === Number(f.spot.episode),
    );
    return e ? `This copy is ${episodeLabel(e)}.` : 'Choose the episode.';
  }
  if (f.kind === 'event') {
    return f.spot.who && f.spot.date
      ? `This copy is ${f.spot.who}, ${day(f.spot.date)}.`
      : 'Say who played and the date.';
  }
  return '';
}

export class SpotStep {
  readonly root: HTMLElement;
  private readonly episodes: HTMLSelectElement;
  private readonly showRow: HTMLElement;
  private readonly typedRow: HTMLElement;
  private readonly season: HTMLInputElement;
  private readonly number: HTMLInputElement;
  private readonly eventRow: HTMLElement;
  private readonly held: HTMLSelectElement;
  private readonly who: HTMLInputElement;
  private readonly date: HTMLInputElement;
  private readonly summary: HTMLElement;

  private view: View | null = null;

  constructor(app: App) {
    this.episodes = el('select', {
      id: 'field-episode',
      onchange: () => {
        const [season, episode] = this.episodes.value.split('x').map(Number);
        app.setSpot({ season: season ?? null, episode: episode ?? null });
      },
    });
    this.showRow = el('div', { class: 'field' }, el('label', { for: 'field-episode' }, 'Episode'), this.episodes);
    // A show added by hand has no episode list: its series and episode are typed (R7.7).
    const typed = (): void => {
      const n = (input: HTMLInputElement): number | null => (input.value === '' ? null : Number(input.value));
      void app.setSpot({ season: n(this.season), episode: n(this.number) });
    };
    this.season = el('input', { id: 'field-season', type: 'number', min: 0, class: 'year', onchange: typed });
    this.number = el('input', { type: 'number', min: 1, class: 'year', onchange: typed });
    this.typedRow = el(
      'div',
      { class: 'row' },
      el('label', { for: 'field-season' }, 'Series ', this.season),
      el('label', {}, 'Episode ', this.number),
    );
    this.held = el('select', {
      onchange: () => {
        const e = this.view?.preview?.episodes[Number(this.held.value)];
        if (e) app.setSpot({ who: e.title, date: e.aired });
      },
    });
    this.who = el('input', {
      id: 'field-who',
      autocomplete: 'off',
      onchange: () => app.setSpot({ who: this.who.value }),
    });
    this.date = el('input', { id: 'field-date', type: 'date', onchange: () => app.setSpot({ date: this.date.value }) });
    this.eventRow = el(
      'div',
      {},
      el('div', { class: 'field' }, el('label', {}, 'A held episode'), this.held),
      el('div', { class: 'field' }, el('label', { for: 'field-who' }, 'Who played (or the night’s name)'), this.who),
      el('div', { class: 'field' }, el('label', { for: 'field-date' }, 'Date'), this.date),
    );
    this.summary = el('p', { class: 'note' });
    this.root = el(
      'section',
      { class: 'step', id: 'step-spot' },
      el('h2', {}, 'Where the copy goes'),
      this.showRow,
      this.typedRow,
      this.eventRow,
      this.summary,
    );
  }

  update(view: View): void {
    this.view = view;
    const f = view.form;
    const episodes = view.preview?.episodes ?? [];
    show(this.showRow, f.kind === 'show' && !!f.listing);
    show(this.typedRow, f.kind === 'show' && !f.listing);
    setValue(this.season, f.spot.season === undefined || f.spot.season === null ? '' : String(f.spot.season));
    setValue(this.number, f.spot.episode === undefined || f.spot.episode === null ? '' : String(f.spot.episode));
    show(this.eventRow, f.kind === 'event');
    if (f.kind === 'show' && f.listing && document.activeElement !== this.episodes) {
      fill(
        this.episodes,
        el('option', { value: '' }, '—'),
        ...episodes.map((e) => el('option', { value: `${e.season}x${e.number}` }, episodeLabel(e))),
      );
      this.episodes.value =
        f.spot.season !== undefined && f.spot.season !== null ? `${f.spot.season}x${f.spot.episode}` : '';
    }
    if (f.kind === 'event' && document.activeElement !== this.held) {
      fill(
        this.held,
        el('option', { value: '' }, episodes.length ? '— or a new one below —' : 'none held yet'),
        ...episodes.map((e, i) => el('option', { value: String(i) }, `${e.title ?? ''} · ${day(e.aired)}`)),
      );
    }
    setValue(this.who, f.spot.who ?? '');
    setValue(this.date, f.spot.date ?? '');
    fill(this.summary, spotSummary(view));
  }
}
