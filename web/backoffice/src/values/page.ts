// The Title values page's view (title-values R4.2, R4.3): every held title as a report, after the site's catalogue
// page (a search, kind and filter chips, sortable columns, a tab per letter when long), Edit on each; then each label
// with what the rules worked out, the owner's value (with "Clear") and a note; series ratings; specials; Save and its
// prompt.
import { chosen, el, fill, setChosen, setValue, show } from '../dom';
import { shown, type Choice, type ChoiceGroup } from '../form';
import { fieldName } from '../text';
import type { ValuesApp, ValuesView } from './app';
import {
  current,
  FIELDS,
  LABEL_FIELDS,
  NAMES,
  seasonRating,
  specialMark,
  workedOut,
  type LabelField,
  type ValueField,
  type ValuesState,
} from './model';
import {
  countLine,
  KIND_FILTERS,
  LETTERS,
  shown as shownReport,
  type ReportFilters,
  type ReportRow,
  type SortKey,
} from './report';

const KIND_NAMES: Record<string, string> = { show: 'TV show', film: 'Film', event: 'Event', segment: 'Off-air tape' };
const SOURCE_NAMES: Record<string, string> = { hand: 'set by you', 'hand-link': 'given with its link' };

function options(choices: Choice[], blank = true): HTMLOptionElement[] {
  return [
    ...(blank ? [el('option', { value: '' }, '—')] : []),
    ...choices.map((c) => el('option', { value: c.value }, c.label)),
  ];
}

const groups = (gs: ChoiceGroup[]): HTMLOptGroupElement[] =>
  gs.map((g) => el('optgroup', { label: g.label }, ...options(g.choices, false)));

interface Row {
  field: ValueField;
  root: HTMLElement;
  control: HTMLSelectElement | HTMLInputElement | null;
  shownValue: HTMLElement | null;
  owner: HTMLElement;
  note: HTMLInputElement;
}

/** "set by you, 8 Nov 2026 · from a request" for an owner's value as held. */
export function ownerLine(state: ValuesState, field: ValueField): string {
  if (state.clears.has(field)) return 'to be cleared';
  if (field in state.edits) return 'changed, not saved';
  const held = state.answer.values[field];
  if (!held) return '';
  return [SOURCE_NAMES[held.source] ?? held.source, held.set_at.slice(0, 10), held.from_request ? 'from a request' : '']
    .filter(Boolean)
    .join(' · ');
}

export class ValuesPage {
  readonly root: HTMLElement;
  private readonly search: HTMLInputElement;
  private readonly kinds: HTMLElement;
  private readonly toggles: HTMLElement;
  private readonly letters: HTMLElement;
  private readonly count: HTMLElement;
  private readonly heads: HTMLTableRowElement;
  private readonly table: HTMLTableSectionElement;
  private readonly reportSection: HTMLElement;
  private readonly heading: HTMLElement;
  private readonly fields: HTMLElement;
  private readonly seasons: HTMLElement;
  private readonly specials: HTMLElement;
  private readonly specialsList: HTMLElement;
  private readonly titleSection: HTMLElement;
  private readonly message: HTMLElement;
  private readonly problems: HTMLElement;
  private readonly saveButton: HTMLButtonElement;
  private readonly prompt: HTMLElement;
  private readonly promptLines: HTMLElement;
  private readonly promptYes: HTMLButtonElement;
  private rows: Row[] = [];
  private builtFor: unknown = null;

  constructor(private readonly app: ValuesApp) {
    this.search = el('input', {
      id: 'field-find',
      type: 'search',
      autocomplete: 'off',
      placeholder: 'Search names, genres…',
      'aria-label': 'Search the held titles',
      oninput: () => app.filter({ search: this.search.value }),
    });
    this.kinds = el('div', { class: 'chips', role: 'group', 'aria-label': 'What to show' });
    this.toggles = el('div', { class: 'chips', role: 'group', 'aria-label': 'Filter the list' });
    this.letters = el('div', { class: 'letters', role: 'tablist', 'aria-label': 'First letter' });
    this.count = el('p', { class: 'count', 'aria-live': 'polite' }, 'Loading the titles…');
    this.heads = el('tr', {});
    this.table = el('tbody', {});
    this.reportSection = el(
      'section',
      { class: 'step', id: 'step-report' },
      el('h2', {}, 'Held titles'),
      el('div', { class: 'filters' }, this.search, this.kinds, this.toggles),
      this.letters,
      this.count,
      el('div', { class: 'table-wrap' }, el('table', { class: 'report' }, el('thead', {}, this.heads), this.table)),
      el('p', { class: 'note' }, '* a rating worked out, not given: worth a look.'),
    );
    this.heading = el('h2', {});
    this.fields = el('div', { class: 'fields' });
    this.seasons = el('div', {});
    this.specialsList = el('ul', { class: 'candidates' });
    const se = el('input', { type: 'text', placeholder: '1x3', size: 6, 'aria-label': 'Series x episode' });
    const mark = el(
      'select',
      { 'aria-label': 'Special or regular' },
      el('option', { value: 'true' }, 'special'),
      el('option', { value: 'false' }, 'regular'),
    );
    const addMark = (): void => {
      const m = /^\s*(\d+)\s*x\s*(\d+)\s*$/i.exec(se.value);
      if (!m) return;
      app.setSpecial(Number(m[1]), Number(m[2]), mark.value === 'true');
      se.value = '';
    };
    this.specials = el(
      'div',
      {},
      el('h3', {}, 'Specials'),
      el('p', { class: 'note' }, 'An episode made a special (or a special made regular) by hand.'),
      this.specialsList,
      el('div', { class: 'row' }, se, mark, el('button', { type: 'button', class: 'small', onclick: addMark }, 'Mark')),
    );
    this.message = el('p', { class: 'warning', 'aria-live': 'assertive' });
    this.problems = el('ul', { class: 'problems' });
    this.saveButton = el('button', { type: 'button', onclick: () => app.save() }, 'Save');
    this.titleSection = el(
      'section',
      { class: 'step', id: 'step-values' },
      el(
        'p',
        {},
        el('button', { type: 'button', class: 'small', onclick: () => void app.back() }, '‹ Back to results'),
      ),
      this.heading,
      this.fields,
      this.seasons,
      this.specials,
      this.problems,
      el('p', {}, this.saveButton),
    );
    this.promptLines = el('div', { class: 'lines' });
    this.promptYes = el('button', { type: 'button', onclick: () => void app.answerPrompt(true) }, 'Yes (Y)');
    this.prompt = el(
      'div',
      { class: 'prompt', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'prompt-title', hidden: true },
      el(
        'div',
        { class: 'box' },
        el('h2', { id: 'prompt-title' }, 'Are you sure?'),
        this.promptLines,
        el(
          'p',
          {},
          this.promptYes,
          ' ',
          el('button', { type: 'button', onclick: () => void app.answerPrompt(false) }, 'No (N)'),
        ),
      ),
    );
    document.addEventListener('keydown', (e) => {
      if (this.prompt.hidden) return;
      const k = e.key.toLowerCase();
      if (k === 'y') void app.answerPrompt(true);
      else if (k === 'n' || k === 'escape') void app.answerPrompt(false);
      else return;
      e.preventDefault();
    });
    this.root = el('div', {}, this.reportSection, this.message, this.titleSection, this.prompt);
  }

  private build(view: ValuesView, state: ValuesState): void {
    const c = view.choices;
    if (!c || this.builtFor === state.answer.title.key) return;
    this.builtFor = state.answer.title.key;
    const app = this.app;
    const controls: Record<LabelField, () => HTMLSelectElement | HTMLInputElement> = {
      genres: () => el('select', { multiple: true, size: 8 }, ...groups(c.genres)),
      subjects: () => el('select', { multiple: true, size: 5 }, ...groups(c.genres)),
      first_shown_on: () => el('select', {}, ...options(c.firstShownOn)),
      countries: () => el('select', { multiple: true, size: 4 }, ...options(c.countries, false)),
      rating: () => el('select', {}, ...options(c.ratings)),
      audience: () => el('select', {}, ...options(c.audiences)),
      format: () => el('select', {}, ...options(c.formats)),
      animated: () => el('input', { type: 'checkbox' }),
    };
    this.rows = FIELDS.filter((f) => f !== 'seasons' && f !== 'special').map((field) => {
      const make = controls[field as LabelField] as (() => HTMLSelectElement | HTMLInputElement) | undefined;
      const control = make ? make() : null;
      if (control) {
        control.id = `field-${field}`;
        control.addEventListener('change', () => {
          if (control instanceof HTMLSelectElement && control.multiple) app.setField(field, chosen(control));
          else if (control instanceof HTMLInputElement && control.type === 'checkbox')
            app.setField(field, control.checked);
          else app.setField(field, control.value || null);
        });
      }
      const shownValue = control ? null : el('span', {});
      const owner = el('span', { class: 'override' });
      const note = el('input', {
        type: 'text',
        class: 'note-box',
        placeholder: 'note (why)',
        'aria-label': `${NAMES[field]} note`,
        onchange: (e: Event) => app.setNote(field, (e.target as HTMLInputElement).value),
      });
      const root = el(
        'div',
        { class: 'field' },
        el('label', { for: `field-${field}` }, NAMES[field]),
        control ?? shownValue,
        owner,
        note,
      );
      return { field, root, control, shownValue, owner, note };
    });
    fill(this.fields, ...this.rows.map((r) => r.root));
  }

  private updateRow(row: Row, state: ValuesState): void {
    const { value, owner } = current(state, row.field);
    const held = state.answer.values[row.field];
    const isLabel = (LABEL_FIELDS as readonly string[]).includes(row.field);
    show(row.root, isLabel || !!held);
    if (row.control instanceof HTMLSelectElement && row.control.multiple) {
      setChosen(row.control, Array.isArray(value) ? (value as string[]) : []);
    } else if (row.control instanceof HTMLInputElement && row.control.type === 'checkbox') {
      row.control.checked = value === true;
    } else if (row.control) {
      setValue(row.control, value === null || value === undefined ? '' : String(value));
    } else if (row.shownValue) {
      fill(row.shownValue, shown(value));
    }
    const canClear = (!!held && !state.clears.has(row.field)) || row.field in state.edits;
    fill(
      row.owner,
      isLabel ? `${owner ? '' : 'worked out · '}rules give: ${shown(workedOut(state, row.field))} ` : '',
      ownerLine(state, row.field),
      canClear ? ' ' : null,
      canClear
        ? el(
            'button',
            { type: 'button', class: 'small', onclick: () => this.app.clearField(row.field) },
            held ? 'Clear' : 'Undo',
          )
        : null,
    );
    show(row.note, owner);
    setValue(row.note, state.notes[row.field] ?? held?.note ?? '');
  }

  private updateSeasons(view: ValuesView, state: ValuesState): void {
    const numbers = [...new Set(state.answer.episodes.map((e) => e.season).filter((s): s is number => !!s))].sort(
      (a, b) => a - b,
    );
    show(this.seasons, numbers.length > 0);
    if (!numbers.length || !view.choices) return;
    const ratings = view.choices.ratings;
    fill(
      this.seasons,
      el('h3', {}, 'Series ratings'),
      el('p', { class: 'note' }, 'A whole series rated by hand; “—” leaves each episode’s own rating.'),
      ...numbers.map((n) => {
        const own = [...new Set(state.answer.episodes.filter((e) => e.season === n).map((e) => e.rating ?? '?'))];
        const select = el(
          'select',
          {
            'aria-label': `Series ${n} rating`,
            onchange: (e: Event) => this.app.setSeasonRating(n, (e.target as HTMLSelectElement).value || null),
          },
          ...options(ratings),
        );
        select.value = seasonRating(state, n) ?? '';
        return el(
          'div',
          { class: 'row' },
          `Series ${n} `,
          select,
          el('span', { class: 'note' }, ` now ${own.join(', ')}`),
        );
      }),
    );
  }

  private updateSpecials(state: ValuesState): void {
    show(this.specials, state.answer.episodes.length > 0);
    const marks = state.answer.episodes
      .filter((e) => e.season !== null && e.number !== null && specialMark(state, e.season, e.number) !== null)
      .map((e) => ({ e, mark: specialMark(state, e.season!, e.number!)! }));
    fill(
      this.specialsList,
      ...marks.map(({ e, mark }) =>
        el(
          'li',
          {},
          `${e.season}x${e.number}${e.title ? ` ${e.title}` : ''}: ${mark ? 'special' : 'regular'} `,
          el(
            'button',
            { type: 'button', class: 'small', onclick: () => this.app.setSpecial(e.season!, e.number!, null) },
            'As listed',
          ),
        ),
      ),
    );
  }

  private updateReport(view: ValuesView): void {
    const v = view.report;
    const f = v.filters;
    const all = view.rows ?? [];
    const s = shownReport(all, v);
    fill(
      this.kinds,
      ...KIND_FILTERS.map(([kind, label]) =>
        el(
          'button',
          { type: 'button', 'aria-pressed': String(f.kind === kind), onclick: () => this.app.filter({ kind }) },
          label,
        ),
      ),
    );
    const toggle = (key: 'mine' | 'guessed' | 'noChannel', label: string): HTMLButtonElement =>
      el(
        'button',
        { type: 'button', 'aria-pressed': String(f[key]), onclick: () => this.app.filter({ [key]: !f[key] }) },
        label,
      );
    fill(
      this.toggles,
      toggle('mine', 'With your values'),
      toggle('guessed', 'Guessed ratings'),
      toggle('noChannel', 'No first channel'),
    );
    show(this.letters, s.tabbed);
    fill(
      this.letters,
      ...LETTERS.map((l) =>
        el(
          'button',
          {
            type: 'button',
            role: 'tab',
            'aria-selected': String(l === s.letter),
            disabled: !s.have.has(l),
            onclick: () => this.app.showLetter(l),
          },
          l,
        ),
      ),
    );
    fill(this.count, view.rows ? countLine(s) : 'Loading the titles…');
    const columns: [SortKey | null, string, string][] = [
      ['name', 'Name', ''],
      ...(f.kind === 'all' ? ([['kind', 'Kind', '']] as [SortKey, string, string][]) : []),
      ['year', 'Year', 'n'],
      ['copies', 'Copies', 'n'],
      ['rating', 'Rating', ''],
      ['first_shown_on', 'First shown on', ''],
      ['genres', 'Genres', ''],
      ['values', 'Your values', ''],
      [null, '', ''],
    ];
    fill(
      this.heads,
      ...columns.map(([key, label, cls]) =>
        el(
          'th',
          {
            scope: 'col',
            class: cls,
            'aria-sort': key && key === v.sort ? (v.desc ? 'descending' : 'ascending') : key ? 'none' : null,
          },
          key ? el('button', { type: 'button', onclick: () => this.app.sortBy(key) }, label) : label,
        ),
      ),
    );
    fill(this.table, ...s.rows.map((row) => this.reportRow(row, f)));
  }

  private reportRow(row: ReportRow, f: ReportFilters): HTMLTableRowElement {
    const tags = [...row.genres, ...row.subjects.map((x) => `${x} (subject)`)];
    return el(
      'tr',
      {},
      el('td', { class: 'name' }, row.name),
      f.kind === 'all' ? el('td', {}, KIND_NAMES[row.kind] ?? row.kind) : null,
      el('td', { class: 'n' }, row.year ?? ''),
      el('td', { class: 'n' }, row.copies),
      el('td', { class: (row.rating ?? '').endsWith('*') ? 'guess' : '' }, row.rating ?? '—'),
      el('td', {}, row.first_shown_on ?? '—'),
      el('td', { class: 'genres' }, tags.join(', ') || '—'),
      el('td', { class: 'mine' }, row.values.map((x) => NAMES[x as ValueField] ?? x).join(', ')),
      el(
        'td',
        {},
        el('button', { type: 'button', class: 'small', onclick: () => void this.app.open(row.key) }, 'Edit'),
      ),
    );
  }

  update(view: ValuesView): void {
    this.updateReport(view);
    fill(this.message, view.message ?? '');
    show(this.message, !!view.message);
    fill(
      this.problems,
      ...view.problems.map((p) => el('li', {}, `${NAMES[p.field as ValueField] ?? fieldName(p.field)}: ${p.message}`)),
    );
    const state = view.state;
    show(this.reportSection, !state);
    show(this.titleSection, !!state);
    if (state) {
      const t = state.answer.title;
      fill(
        this.heading,
        `${t.name}${t.year ? ` (${t.year})` : ''} · ${KIND_NAMES[t.kind] ?? t.kind} · ${t.copies} ${
          t.copies === 1 ? 'copy' : 'copies'
        }`,
      );
      this.build(view, state);
      for (const row of this.rows) this.updateRow(row, state);
      this.updateSeasons(view, state);
      this.updateSpecials(state);
      this.saveButton.disabled = view.busy;
      if (!state.answer.worked_out) fill(this.message, 'This tape has no copy placed: its labels can’t be worked out.');
    }
    show(this.prompt, !!view.prompt);
    fill(this.promptLines, ...(view.prompt ?? []).map((l) => el('p', {}, l)));
    if (view.prompt) this.promptYes.focus();
  }
}
