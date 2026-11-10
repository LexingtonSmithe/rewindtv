// The Titles page's view (title-values R4.2, R4.3): every held title as a report, after the site's catalogue
// page (a search, kind and filter chips, sortable columns, a tab per letter when long), Edit on each; then each label
// with what the rules worked out, the owner's value (with "Clear") and a note; the episodes by series (a series'
// rating, each episode special or regular); Save and its
// prompt.
import { el, fill, setValue, show } from '../dom';
import { shown, type Choice, type ChoiceGroup } from '../form';
import { PillPicker } from '../pills';
import { waitingLine } from '../steps/job';
import { day, fieldName } from '../text';
import { isActive } from '../types';
import type { Replacing, ValuesApp, ValuesView } from './app';
import {
  current,
  FIELDS,
  LABEL_FIELDS,
  NAMES,
  copiesOf,
  looseCopies,
  seasonRating,
  seriesLine,
  seriesName,
  seriesOf,
  specialMark,
  spotName,
  usable,
  workedOut,
  type LabelField,
  type CopyRow,
  type Series,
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
import { clashes, holdBack, resultLine, spotLabel, type ItemChoice, type ItemPreview, type ItemResult } from './item';

const KIND_NAMES: Record<string, string> = { show: 'TV show', film: 'Film', event: 'Event', segment: 'Off-air tape' };
const SOURCE_NAMES: Record<string, string> = { hand: 'set by you', 'hand-link': 'given with its link' };

function options(choices: Choice[], blank = true): HTMLOptionElement[] {
  return [
    ...(blank ? [el('option', { value: '' }, '—')] : []),
    ...choices.map((c) => el('option', { value: c.value }, c.label)),
  ];
}

interface Row {
  field: ValueField;
  root: HTMLElement;
  control: HTMLSelectElement | HTMLInputElement | null;
  /** A label of several values (genres, subjects, countries): its pills. */
  picker: PillPicker | null;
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
  private readonly episodes: HTMLElement;
  private readonly copiesBlock: HTMLElement;
  private readonly itemBlock: HTMLElement;
  /** The series whose episodes are open (kept across redraws). */
  private readonly openSeries = new Set<string>();
  private readonly titleSection: HTMLElement;
  private readonly message: HTMLElement;
  private readonly problems: HTMLElement;
  private readonly saveButton: HTMLButtonElement;
  private readonly prompt: HTMLElement;
  private readonly promptLines: HTMLElement;
  private readonly promptYes: HTMLButtonElement;
  /** Delete's "Never use this upload for any title" (upload-excludes R4.1): the tickbox, why, and what else it marks. */
  private readonly excludeBlock: HTMLElement;
  private readonly excludeOn: HTMLInputElement;
  private readonly excludeReason: HTMLInputElement;
  private readonly excludeMore: HTMLElement;
  private promptOpen = false;
  private rows: Row[] = [];
  /** The view being drawn (the copy lines read what's being replaced from it). */
  private view: ValuesView | null = null;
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
    this.episodes = el('div', { class: 'episodes' });
    this.copiesBlock = el('div', { class: 'copies' });
    this.itemBlock = el('div', { class: 'item-block' });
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
      this.episodes,
      this.copiesBlock,
      this.itemBlock,
      this.problems,
      el('p', {}, this.saveButton),
    );
    this.promptLines = el('div', { class: 'lines' });
    this.promptYes = el('button', { type: 'button', onclick: () => void app.answerPrompt(true) }, 'Yes (Y)');
    this.excludeOn = el('input', {
      type: 'checkbox',
      id: 'exclude-on',
      onchange: () => void app.setExcludeOn(this.excludeOn.checked),
    });
    this.excludeReason = el('input', {
      type: 'text',
      id: 'exclude-reason',
      placeholder: 'why (a fan edit, the American version…)',
      'aria-label': 'Why it’s never to be used',
      oninput: () => app.setExcludeReason(this.excludeReason.value),
    });
    this.excludeMore = el('div', { class: 'lines' });
    this.excludeBlock = el(
      'div',
      { class: 'exclude' },
      el('label', { class: 'choice' }, this.excludeOn, ' Never use this upload for any title'),
      this.excludeReason,
      this.excludeMore,
    );
    this.prompt = el(
      'div',
      { class: 'prompt', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'prompt-title', hidden: true },
      el(
        'div',
        { class: 'box' },
        el('h2', { id: 'prompt-title' }, 'Are you sure?'),
        this.promptLines,
        this.excludeBlock,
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
      if (e.target === this.excludeReason && k !== 'escape' && k !== 'enter') return; // (typing why)
      if (k === 'enter' && e.target === this.excludeReason) {
        void app.answerPrompt(true);
        e.preventDefault();
        return;
      }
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
    const pills = (field: ValueField, adding: string, choices: Choice[] | ChoiceGroup[]) => (): PillPicker =>
      new PillPicker(choices, adding, (values) => app.setField(field, values));
    const controls: Record<LabelField | 'wikipedia_link', () => HTMLSelectElement | HTMLInputElement | PillPicker> = {
      wikipedia_link: () =>
        el('input', { type: 'url', placeholder: 'https://en.wikipedia.org/wiki/…', class: 'link-box' }),
      genres: pills('genres', 'a genre', c.genres),
      subjects: pills('subjects', 'a subject', c.genres),
      first_shown_on: () => el('select', {}, ...options(c.firstShownOn)),
      countries: pills('countries', 'a country', c.countries),
      rating: () => el('select', {}, ...options(c.ratings)),
      audience: () => el('select', {}, ...options(c.audiences)),
      format: () => el('select', {}, ...options(c.formats)),
      animated: () => el('input', { type: 'checkbox' }),
      after_watershed: () => el('input', { type: 'checkbox' }),
    };
    this.rows = FIELDS.filter((f) => f !== 'seasons' && f !== 'special').map((field) => {
      const make = controls[field as LabelField | 'wikipedia_link'] as
        (() => HTMLSelectElement | HTMLInputElement | PillPicker) | undefined;
      const made = make ? make() : null;
      const picker = made instanceof PillPicker ? made : null;
      const control = picker ? picker.control : (made as HTMLSelectElement | HTMLInputElement | null);
      if (picker) picker.control.id = `field-${field}`;
      else if (control) {
        control.id = `field-${field}`;
        control.addEventListener('change', () => {
          if (control instanceof HTMLInputElement && control.type === 'checkbox') app.setField(field, control.checked);
          else if (field === 'wikipedia_link') app.setField(field, control.value.trim());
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
        { class: field === 'wikipedia_link' ? 'field wide' : 'field' },
        el('label', { for: `field-${field}` }, NAMES[field]),
        picker ? picker.root : (control ?? shownValue),
        owner,
        note,
      );
      return { field, root, control, picker, shownValue, owner, note };
    });
    fill(this.fields, ...this.rows.map((r) => r.root));
  }

  private updateRow(row: Row, state: ValuesState): void {
    const { value, owner } = current(state, row.field);
    const held = state.answer.values[row.field];
    const isLabel = (LABEL_FIELDS as readonly string[]).includes(row.field);
    const link = row.field === 'wikipedia_link';
    show(row.root, isLabel || link || !!held);
    if (row.picker) {
      row.picker.set(Array.isArray(value) ? (value as string[]) : []);
    } else if (row.control instanceof HTMLInputElement && row.control.type === 'checkbox') {
      row.control.checked = value === true;
    } else if (row.control) {
      setValue(row.control, value === null || value === undefined ? '' : String(value));
    } else if (row.shownValue) {
      fill(row.shownValue, shown(value));
    }
    const canClear = (!!held && !state.clears.has(row.field)) || row.field in state.edits;
    const linked = link && typeof value === 'string' && value ? value : null;
    fill(
      row.owner,
      isLabel ? `${owner ? '' : 'worked out · '}rules give: ${shown(workedOut(state, row.field))} ` : '',
      link && !owner ? (value ? 'found by enrich ' : 'none found yet ') : '',
      link && owner && value === '' ? 'none: kept empty ' : '',
      linked ? el('a', { href: linked, target: '_blank', rel: 'noopener' }, 'open') : null,
      linked ? ' ' : null,
      link && value !== ''
        ? el(
            'button',
            { type: 'button', class: 'small', onclick: () => this.app.setField('wikipedia_link', '') },
            'Remove',
          )
        : null,
      link ? ' ' : null,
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

  private updateEpisodes(view: ValuesView, state: ValuesState): void {
    const all = seriesOf(state.answer.episodes);
    show(this.episodes, all.length > 0);
    if (!all.length || !view.choices) return;
    const ratings = view.choices.ratings;
    fill(
      this.episodes,
      el('h3', {}, 'Episodes'),
      el(
        'p',
        { class: 'note' },
        'Open a series to rate it as a whole or mark its episodes special or regular. “—” and “as listed” leave ' +
          'what the listing and the rules say.',
      ),
      ...all.map((series) => {
        const id = String(series.season);
        const details = el(
          'details',
          { class: 'series', open: this.openSeries.has(id) },
          el(
            'summary',
            {},
            el('strong', {}, seriesName(series.season)),
            el('span', { class: 'note' }, ` · ${seriesLine(state, series)}`),
          ),
        );
        details.addEventListener('toggle', () => {
          if (details.open) this.openSeries.add(id);
          else this.openSeries.delete(id);
          this.fillSeries(details, state, series, ratings);
        });
        this.fillSeries(details, state, series, ratings);
        return details;
      }),
    );
  }

  /** A series' body, drawn only while it's open (a soap has thousands of episodes). */
  private fillSeries(details: HTMLDetailsElement, state: ValuesState, series: Series, ratings: Choice[]): void {
    const summary = details.querySelector('summary')!;
    if (!details.open) {
      details.replaceChildren(summary);
      return;
    }
    const season = series.season;
    const rating =
      season === null
        ? null
        : el(
            'select',
            {
              'aria-label': `${seriesName(season)} rating`,
              onchange: (e: Event) => this.app.setSeasonRating(season, (e.target as HTMLSelectElement).value || null),
            },
            ...options(ratings),
          );
    if (rating) rating.value = seasonRating(state, season!) ?? '';
    const rows = series.episodes.map((e) => {
      const copies = copiesOf(state, e.season, e.number);
      const mark = e.season !== null && e.number !== null ? specialMark(state, e.season, e.number) : null;
      const special =
        e.season === null || e.number === null
          ? el('span', { class: 'note' }, e.special ? 'special' : 'regular')
          : el(
              'select',
              {
                'aria-label': `${e.season}x${e.number} special or regular`,
                class: mark === null ? '' : 'mine',
                onchange: (ev: Event) => {
                  const v = (ev.target as HTMLSelectElement).value;
                  this.app.setSpecial(e.season!, e.number!, v === '' ? null : v === 'true');
                },
              },
              el('option', { value: '' }, 'as listed'),
              el('option', { value: 'true' }, 'special'),
              el('option', { value: 'false' }, 'regular'),
            );
      if (special instanceof HTMLSelectElement) special.value = mark === null ? '' : String(mark);
      return el(
        'tr',
        { class: (mark ?? e.special) ? 'special' : '' },
        el('td', { class: 'n' }, e.number ?? ''),
        el('td', { class: 'name' }, e.title ?? '—'),
        el('td', {}, e.aired ?? ''),
        el('td', {}, e.rating ?? '—'),
        el('td', {}, special),
        el(
          'td',
          { class: 'copy-cell' },
          ...copies.map((c) => this.copyLine(c)),
          copies.length ? null : el('span', { class: 'warning' }, 'none '),
          copies.some(usable) ? null : this.addLink(e.season, e.number),
        ),
      );
    });
    details.replaceChildren(
      summary,
      ...(rating ? [el('div', { class: 'row series-rating' }, 'Rate the whole series ', rating)] : []),
      el(
        'div',
        { class: 'table-wrap' },
        el(
          'table',
          { class: 'report episodes' },
          el(
            'thead',
            {},
            el(
              'tr',
              {},
              ...['No.', 'Title', 'Aired', 'Rating', 'Special', 'Copies'].map((h) => el('th', { scope: 'col' }, h)),
            ),
          ),
          el('tbody', {}, ...rows),
        ),
      ),
    );
  }

  /** One copy: its file, linked to its archive.org item, its state, and Delete and Replace (with the replace form
   * when it's the one being replaced). */
  private copyLine(c: CopyRow): HTMLElement {
    const view = this.view;
    const state = c.wrong
      ? `marked wrong (${c.wrong.replace(/^hand: /, '')})`
      : c.playable === false
        ? "doesn't play"
        : c.replaced_by
          ? `displaced by copy ${c.replaced_by}`
          : '';
    const r = view?.replacing?.mode === 'replace' && view.replacing.copyId === c.id ? view.replacing : null;
    return el(
      'div',
      { class: `copy${usable(c) ? '' : ' gone'}` },
      el('a', { href: c.item_url, target: '_blank', rel: 'noopener', title: c.identifier }, c.file),
      state ? el('span', { class: 'note' }, ` · ${state}`) : null,
      ' ',
      c.wrong
        ? null
        : el('button', { type: 'button', class: 'small', onclick: () => this.app.askDelete(c.id) }, 'Delete'),
      ' ',
      r
        ? null
        : el('button', { type: 'button', class: 'small', onclick: () => this.app.startReplace(c.id) }, 'Replace'),
      r ? this.replaceForm(r) : null,
    );
  }

  /** "Add a link" for a spot with no usable copy, or its box while it's open (item-links R1). */
  private addLink(season: number | null, episode: number | null): HTMLElement {
    const r = this.view?.replacing;
    const open = r?.mode === 'add' && r.season === season && r.episode === episode;
    return open
      ? this.replaceForm(r)
      : el(
          'button',
          { type: 'button', class: 'small', onclick: () => this.app.startAdd(season, episode) },
          'Add a link',
        );
  }

  private replaceForm(r: Replacing): HTMLElement {
    const link = el('input', {
      type: 'url',
      class: 'link-box',
      placeholder: 'https://archive.org/details/…',
      'aria-label': 'The new archive.org link',
      value: r.link,
      onchange: (e: Event) => void this.app.setReplaceLink((e.target as HTMLInputElement).value),
    });
    const videos = r.videos ?? [];
    const file =
      videos.length > 1
        ? el(
            'select',
            {
              'aria-label': 'Which video',
              onchange: (e: Event) => this.app.setReplaceFile((e.target as HTMLSelectElement).value || null),
            },
            el('option', { value: '' }, 'choose the video…'),
            ...videos.map((v) => el('option', { value: v.file }, `${v.file} (${Math.round(v.length / 60)} min)`)),
          )
        : null;
    if (file) file.value = r.file ?? '';
    return el(
      'div',
      { class: 'replace' },
      link,
      r.checking ? el('span', { class: 'note' }, ' looking it up…') : null,
      videos.length === 1 ? el('span', { class: 'note' }, ` ${videos[0]!.file}`) : null,
      file,
      ' ',
      el(
        'button',
        {
          type: 'button',
          class: 'small',
          disabled: !r.link.trim() || r.checking || (videos.length > 1 && !r.file),
          onclick: () => void this.app.submitReplace(),
        },
        r.mode === 'add' ? 'Add this link' : 'Put this link in its place',
      ),
      ' ',
      el('button', { type: 'button', class: 'small', onclick: () => this.app.cancelReplace() }, 'Cancel'),
      ...r.problems.map((p) => el('p', { class: 'problem' }, p.message)),
    );
  }

  private updateCopies(state: ValuesState): void {
    const loose = looseCopies(state);
    const episodic = state.answer.episodes.length > 0;
    show(this.copiesBlock, loose.length > 0 || !episodic);
    fill(
      this.copiesBlock,
      el('h3', {}, episodic ? 'Copies on no episode' : 'Copies'),
      ...(loose.length
        ? loose.map((c) =>
            el('div', { class: 'copy-row' }, el('span', { class: 'note' }, `${spotName(c)}: `), this.copyLine(c)),
          )
        : [el('p', { class: 'warning' }, 'No copies held.')]),
      !episodic && !state.answer.copies.some(usable) ? this.addLink(null, null) : null,
    );
  }

  /** Add a whole archive.org item (item-links R2, R3): its link, where each video would go, the owner's choices,
   * then the save's progress and result. Shows and films only. */
  private updateItem(view: ValuesView, state: ValuesState): void {
    const kind = state.answer.title.kind;
    show(this.itemBlock, kind === 'show' || kind === 'film');
    const it = view.item;
    if (!it) {
      fill(
        this.itemBlock,
        el('button', { type: 'button', class: 'small', onclick: () => this.app.openItem() }, 'Add a whole item…'),
      );
      return;
    }
    const link = el('input', {
      type: 'url',
      class: 'link-box',
      placeholder: 'https://archive.org/details/…',
      'aria-label': 'The archive.org item',
      value: it.link,
      onchange: (e: Event) => void this.app.previewItem((e.target as HTMLInputElement).value),
    });
    const running = isActive(it.job);
    const hold = it.preview ? holdBack(it.choices, kind) : null;
    const taken = clashes(it.choices);
    fill(
      this.itemBlock,
      el('h3', {}, 'Add a whole item'),
      el(
        'p',
        { class: 'note' },
        'Paste an archive.org item: each video is placed on its episode as the copy search would, for you to check ' +
          'before anything is saved.',
      ),
      el(
        'div',
        { class: 'row' },
        link,
        el('button', { type: 'button', class: 'small', onclick: () => this.app.closeItem() }, 'Close'),
      ),
      it.loading ? el('p', { class: 'note' }, 'Reading the item…') : null,
      ...it.problems.map((x) => el('p', { class: 'problem' }, x.message)),
      it.preview ? this.itemTable(it.preview, it.choices, kind, taken) : null,
      it.preview
        ? el(
            'p',
            {},
            el(
              'button',
              {
                type: 'button',
                disabled: !!hold || running || view.busy,
                onclick: () => this.app.askItemSave(),
              },
              'Save these copies',
            ),
            hold ? el('span', { class: 'warning' }, ` ${hold}`) : null,
          )
        : null,
      it.job && running
        ? el(
            'p',
            { class: 'note' },
            it.job.state === 'queued'
              ? waitingLine(it.job)
              : `${it.job.lines.at(-1) ?? 'Working'} (${it.job.progress.done}/${it.job.progress.total ?? '?'})`,
          )
        : null,
      it.result ? this.itemResult(it.result) : null,
    );
  }

  private itemTable(preview: ItemPreview, choices: ItemChoice[], kind: string, taken: Set<string>): HTMLElement {
    const episodes = preview.episodes.filter((e) => e.season !== null && e.episode !== null);
    const where = (c: ItemChoice): HTMLElement | string => {
      if (kind !== 'show') return 'the film';
      const select = el(
        'select',
        {
          'aria-label': `Where ${c.row.file} goes`,
          onchange: (ev: Event) => {
            const [season, episode] = (ev.target as HTMLSelectElement).value.split('x').map(Number);
            if (season !== undefined && episode !== undefined) this.app.moveItemRow(c.row.file, season, episode);
          },
        },
        el('option', { value: '' }, 'choose…'),
        ...episodes.map((e) =>
          el('option', { value: `${e.season}x${e.episode}` }, `${e.season}x${e.episode} ${e.title ?? ''}`.trim()),
        ),
      );
      select.value = c.episode !== null ? `${c.season}x${c.episode}` : '';
      return select;
    };
    const what = (c: ItemChoice): string => {
      if (c.skip) return c.row.why ? `skipped · ${c.row.why}` : 'skipped';
      if (c.instead !== null) return `replaces copy ${c.instead} (marked wrong)`;
      if (c.how === 'hand-link' && c.how !== c.row.how) return 'add (moved by you)';
      return c.row.action === 'replace' ? `add, displacing weaker copy ${c.row.replaces}` : 'add';
    };
    return el(
      'div',
      { class: 'table-wrap' },
      el(
        'table',
        { class: 'report item' },
        el(
          'thead',
          {},
          el(
            'tr',
            {},
            ...['Video', 'Length', 'Goes to', 'Placed by', 'What happens', ''].map((h) =>
              el('th', { scope: 'col' }, h),
            ),
          ),
        ),
        el(
          'tbody',
          {},
          ...choices.map((c) =>
            el(
              'tr',
              {
                class: [
                  c.skip ? 'skipped' : '',
                  !c.skip && c.episode !== null && taken.has(`${c.season}x${c.episode}`) ? 'clash' : '',
                ]
                  .filter(Boolean)
                  .join(' '),
              },
              el('td', { class: 'name' }, c.row.file),
              el('td', { class: 'n' }, c.row.length ? `${Math.round(c.row.length / 60)} min` : ''),
              el('td', {}, where(c)),
              el('td', {}, c.how),
              el('td', {}, what(c)),
              el(
                'td',
                {},
                el(
                  'button',
                  { type: 'button', class: 'small', onclick: () => this.app.skipItemRow(c.row.file, !c.skip) },
                  c.skip ? 'Include' : 'Skip',
                ),
                c.row.action === 'kept' && c.instead === null && c.row.holder !== null
                  ? el(
                      'button',
                      { type: 'button', class: 'small', onclick: () => this.app.useItemRowInstead(c.row.file) },
                      'Use this instead',
                    )
                  : null,
              ),
            ),
          ),
        ),
      ),
    );
  }

  private itemResult(r: ItemResult): HTMLElement {
    return el(
      'div',
      { class: 'item-result' },
      el('p', { class: 'takes' }, resultLine(r)),
      ...r.saved.map((x) => el('p', { class: 'note' }, `${spotLabel(x)}: ${x.file} (copy ${x.copy_id})`)),
      ...r.left_out.map((x) => el('p', { class: 'warning' }, `Left out ${x.file}: ${x.why}`)),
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
    const toggle = (key: 'mine' | 'guessed' | 'noChannel' | 'late', label: string): HTMLButtonElement =>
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
      toggle('late', 'After the watershed'),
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
    fill(this.count, view.rows ? countLine(s, v.desc) : 'Loading the titles…');
    const columns: [SortKey | null, string, string][] = [
      ['name', 'Name', ''],
      ...(f.kind === 'all' ? ([['kind', 'Kind', '']] as [SortKey, string, string][]) : []),
      ['year', 'Year', 'n'],
      ['copies', 'Copies', 'n'],
      ['rating', 'Rating', ''],
      ['first_shown_on', 'First shown on', ''],
      ['genres', 'Genres', ''],
      ['values', 'Your values', ''],
      ['added', 'Added', 'n'],
      ['last_copy', 'Last copy', 'n'],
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
      el('td', { class: 'n date' }, row.added ? day(row.added.slice(0, 10)) : '—'),
      el('td', { class: 'n date' }, row.last_copy ? day(row.last_copy.slice(0, 10)) : '—'),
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
      if (this.builtFor !== state.answer.title.key) this.openSeries.clear();
      this.build(view, state);
      for (const row of this.rows) this.updateRow(row, state);
      this.view = view;
      this.updateEpisodes(view, state);
      this.updateCopies(state);
      this.updateItem(view, state);
      this.saveButton.disabled = view.busy;
      if (!state.answer.worked_out) fill(this.message, 'This tape has no copy placed: its labels can’t be worked out.');
    }
    show(this.prompt, !!view.prompt);
    fill(
      this.promptLines,
      ...(view.prompt?.lines ?? []).map((l) => el('p', {}, l)),
      ...(view.prompt?.warnings ?? []).map((w) => el('p', { class: 'warning' }, w)),
    );
    const exclude = view.prompt?.exclude;
    show(this.excludeBlock, !!exclude);
    if (exclude) {
      this.excludeOn.checked = exclude.on;
      show(this.excludeReason, exclude.on);
      setValue(this.excludeReason, exclude.reason);
      fill(
        this.excludeMore,
        exclude.on && exclude.others === null ? el('p', { class: 'note' }, 'Looking for its other copies…') : null,
        ...(exclude.on && exclude.others?.length
          ? [el('p', {}, `Also marked wrong: ${exclude.others.join(', ')}.`)]
          : []),
        exclude.on
          ? el('p', { class: 'note' }, 'Searches won’t find it again until you lift it on the Excluded page.')
          : null,
        exclude.problem ? el('p', { class: 'warning' }, exclude.problem) : null,
      );
    }
    if (view.prompt && !this.promptOpen) this.promptYes.focus(); // (on opening only: not while typing why)
    this.promptOpen = !!view.prompt;
  }
}
