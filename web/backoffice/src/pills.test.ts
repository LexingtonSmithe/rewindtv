// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { PillPicker } from './pills';

const GENRES = [
  {
    label: 'Comedy',
    choices: [
      { value: 'Comedy', label: 'Comedy' },
      { value: 'Stand-up', label: 'Comedy › Stand-up' },
    ],
  },
  { label: 'Sport', choices: [{ value: 'Sport', label: 'Sport' }] },
];

function picker(values: string[] = []) {
  const sent: string[][] = [];
  const p = new PillPicker(GENRES, 'a genre', (v) => sent.push(v));
  p.set(values);
  const pills = () => Array.from(p.root.querySelectorAll('.pill span')).map((s) => s.textContent);
  return { p, sent, pills };
}

describe('the pill picker', () => {
  it('shows every value chosen as a pill, by its label, and says when there are none', () => {
    const { p, pills } = picker(['Comedy', 'Stand-up']);
    expect(pills()).toEqual(['Comedy', 'Comedy › Stand-up']);
    p.set([]);
    expect(pills()).toEqual([]);
    expect(p.root.querySelector('.none')?.textContent).toBe('None chosen');
  });

  it('adds another from the drop-down, which goes back to "Add…" and greys what is chosen', () => {
    const { p, sent } = picker(['Comedy']);
    expect(p.control.options[0]!.textContent).toBe('Add a genre…');
    const greyed = Array.from(p.control.options)
      .filter((o) => o.disabled)
      .map((o) => o.value);
    expect(greyed).toEqual(['Comedy']);
    p.control.value = 'Sport';
    p.control.dispatchEvent(new Event('change'));
    expect(sent).toEqual([['Comedy', 'Sport']]);
    expect(p.control.value).toBe('');
  });

  it('× takes a value away', () => {
    const { p, sent } = picker(['Comedy', 'Sport']);
    const remove = p.root.querySelector<HTMLButtonElement>('button[aria-label="Remove Comedy"]')!;
    expect(remove.textContent).toBe('×');
    remove.click();
    expect(sent).toEqual([['Sport']]);
  });
});
