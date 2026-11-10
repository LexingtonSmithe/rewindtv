// A label that takes several values (genres, subjects, countries) as pills: each chosen value a pill with × to take
// it away, and a drop-down beneath to add another (a value already chosen is greyed in it). In place of a multiple
// select, which takes a second value only with Ctrl held and hides what's chosen out of its scroll.
import { el, fill } from './dom';
import type { Choice, ChoiceGroup } from './form';

export class PillPicker {
  readonly root: HTMLElement;
  /** The drop-down, which the field's label points at (its id). */
  readonly control: HTMLSelectElement;
  private readonly list: HTMLElement;
  private readonly labels = new Map<string, string>();
  private values: string[] = [];

  constructor(
    choices: Choice[] | ChoiceGroup[],
    adding: string,
    private readonly onChange: (values: string[]) => void,
  ) {
    const option = (c: Choice): HTMLOptionElement => {
      this.labels.set(c.value, c.label);
      return el('option', { value: c.value }, c.label);
    };
    const content = choices.map((c) =>
      'choices' in c ? el('optgroup', { label: c.label }, ...c.choices.map(option)) : option(c),
    );
    this.control = el(
      'select',
      { onchange: () => this.add(this.control.value) },
      el('option', { value: '' }, `Add ${adding}…`),
      ...content,
    );
    this.list = el('ul', { class: 'pills' });
    this.root = el('div', { class: 'pill-picker' }, this.list, this.control);
  }

  /** Show these values as the chosen ones. */
  set(values: readonly string[]): void {
    this.values = [...values];
    fill(
      this.list,
      ...this.values.map((v) => {
        const label = this.labels.get(v) ?? v;
        return el(
          'li',
          { class: 'pill' },
          el('span', {}, label),
          el(
            'button',
            { type: 'button', class: 'remove', 'aria-label': `Remove ${label}`, onclick: () => this.remove(v) },
            '×',
          ),
        );
      }),
    );
    if (!this.values.length) this.list.append(el('li', { class: 'none' }, 'None chosen'));
    for (const o of Array.from(this.control.options)) o.disabled = !!o.value && this.values.includes(o.value);
  }

  private add(value: string): void {
    this.control.value = '';
    if (!value || this.values.includes(value)) return;
    this.onChange([...this.values, value]);
  }

  private remove(value: string): void {
    this.onChange(this.values.filter((v) => v !== value));
  }
}
