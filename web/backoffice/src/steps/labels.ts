// Step 4, the labels (R3.5, R3.5a, R3.6): each a choice from the lookups, filled with what the listing worked out.
// Changing one marks it overridden, with "worked out: …" beside it and a way to put it back. An unlisted event's
// fields start with the guesses (GB, U, family) and its title can be a held tournament.
import type { App, View } from '../app';
import { el, fill, setValue, show } from '../dom';
import { shown, type ChoiceGroup, type Choice, type Field } from '../form';
import { PillPicker } from '../pills';

type Control = HTMLSelectElement | HTMLInputElement;

interface Row {
  field: Field;
  root: HTMLElement;
  control: Control;
  /** A label of several values (genres, countries): its pills. */
  picker: PillPicker | null;
  note: HTMLElement;
}

function options(choices: Choice[], blank = true): HTMLOptionElement[] {
  return [
    ...(blank ? [el('option', { value: '' }, '—')] : []),
    ...choices.map((c) => el('option', { value: c.value }, c.label)),
  ];
}

export class LabelsStep {
  readonly root: HTMLElement;
  private readonly rows: Row[] = [];
  private readonly title: HTMLInputElement;
  private readonly titleRow: HTMLElement;
  private readonly heldEvents: HTMLDataListElement;
  private readonly wikipedia: HTMLInputElement;
  private builtFor: unknown = null;

  constructor(private readonly app: App) {
    this.heldEvents = el('datalist', { id: 'held-events' });
    this.title = el('input', {
      id: 'field-title',
      list: 'held-events',
      autocomplete: 'off',
      onchange: () => app.setTitle(this.title.value),
      oninput: () => void app.findEvents(this.title.value),
    });
    this.titleRow = el(
      'div',
      { class: 'field wide' },
      el('label', { for: 'field-title' }, 'Title (for an event: the tournament or tour; a held one can be chosen)'),
      this.title,
      this.heldEvents,
    );
    this.wikipedia = el('input', {
      id: 'field-wikipedia',
      type: 'url',
      placeholder: 'https://en.wikipedia.org/wiki/…',
      onchange: () => app.setWikipedia(this.wikipedia.value),
    });
    this.root = el('section', { class: 'step fields', id: 'step-labels' }, el('h2', {}, 'Labels'));
  }

  private build(view: View): void {
    const c = view.choices;
    if (!c || this.builtFor === c) return;
    this.builtFor = c;
    const make = (field: Field, label: string, control: Control | PillPicker): void => {
      const note = el('span', { class: 'override' });
      const picker = control instanceof PillPicker ? control : null;
      const input = picker ? picker.control : (control as Control);
      const root = el(
        'div',
        { class: 'field' },
        el('label', { for: `field-${field}` }, label),
        picker ? picker.root : input,
        note,
      );
      input.id = `field-${field}`;
      this.rows.push({ field, root, control: input, picker, note });
    };
    const select = (field: Field, choices: Choice[]): HTMLSelectElement =>
      el(
        'select',
        { onchange: (e: Event) => this.app.setLabel(field, (e.target as HTMLSelectElement).value || null) },
        ...options(choices),
      );
    const many = (field: Field, name: string, choices: Choice[] | ChoiceGroup[]): PillPicker =>
      new PillPicker(choices, name, (values) => void this.app.setLabel(field, values));
    make('genres', 'Genres', many('genres', 'a genre', c.genres));
    make('first_shown_on', 'First shown on', select('first_shown_on', c.firstShownOn));
    make('countries', 'Countries', many('countries', 'a country', c.countries));
    make('rating', 'Rating', select('rating', c.ratings));
    make('audience', 'Audience', select('audience', c.audiences));
    make('format', 'Format', select('format', c.formats));
    make(
      'year',
      'Year',
      el('input', {
        type: 'number',
        min: 1900,
        max: 2030,
        onchange: (e: Event) => {
          const v = (e.target as HTMLInputElement).value;
          this.app.setLabel('year', v ? Number(v) : null);
        },
      }),
    );
    make(
      'animated',
      'Animated',
      el('input', {
        type: 'checkbox',
        onchange: (e: Event) => this.app.setLabel('animated', (e.target as HTMLInputElement).checked),
      }),
    );
    fill(
      this.root,
      el('h2', {}, 'Labels'),
      this.titleRow,
      ...this.rows.map((r) => r.root),
      el(
        'div',
        { class: 'field wide' },
        el('label', { for: 'field-wikipedia' }, 'Wikipedia article (if you know it)'),
        this.wikipedia,
      ),
    );
  }

  update(view: View): void {
    this.build(view);
    const form = view.form;
    show(this.titleRow, view.noListing);
    setValue(this.title, form.title);
    fill(this.heldEvents, ...view.events.map((e) => el('option', { value: e.name }, `${e.episodes} held`)));
    setValue(this.wikipedia, form.wikipedia);
    const guessed = view.preview?.worked_out.rating_guessed;
    for (const row of this.rows) {
      const value = form.values[row.field as Exclude<Field, 'kind'>];
      show(row.root, row.field !== 'format' || form.kind !== 'film');
      if (row.picker) {
        row.picker.set((value as string[] | undefined) ?? []);
      } else if (row.control instanceof HTMLInputElement && row.control.type === 'checkbox') {
        row.control.checked = value === true;
      } else {
        setValue(row.control, value === null || value === undefined ? '' : String(value));
      }
      if (form.overridden.has(row.field)) {
        const worked = form.workedOut[row.field];
        const mark = row.field === 'rating' && guessed ? '*' : '';
        fill(
          row.note,
          `overridden · worked out: ${shown(worked)}${mark} `,
          el('button', { type: 'button', class: 'small', onclick: () => this.app.putBack(row.field) }, 'Put back'),
        );
      } else {
        fill(row.note, row.field === 'rating' && guessed && !view.noListing ? '* a guess' : '');
      }
    }
  }
}
