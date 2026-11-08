// Step 1, the link (R3.1, R3.2): paste it, see the item and its videos, choose one, watch it, and the two checks.
import type { App, View } from '../app';
import { el, fill, setValue, show } from '../dom';
import { length } from '../text';

export function checksLine(view: View): string {
  const c = view.checks;
  if (!c) return view.form.file ? 'Checking…' : '';
  const plays = c.plays === true ? 'yes' : c.plays === false ? 'no' : "can't tell";
  return `Plays: ${plays} · Language: ${c.language ?? 'not found'}`;
}

export class LinkStep {
  readonly root: HTMLElement;
  private readonly input: HTMLInputElement;
  private readonly about: HTMLElement;
  private readonly videos: HTMLElement;
  private readonly player: HTMLVideoElement;
  private readonly checks: HTMLElement;
  private readonly problem: HTMLElement;
  private playing = '';

  constructor(private readonly app: App) {
    this.input = el('input', {
      id: 'field-link',
      type: 'url',
      placeholder: 'https://archive.org/details/…',
      autocomplete: 'off',
      onchange: () => void app.loadItem(this.input.value),
      onpaste: () => setTimeout(() => void app.loadItem(this.input.value), 0),
    });
    this.about = el('div', { class: 'about' });
    this.videos = el('div', { class: 'choices', role: 'radiogroup', 'aria-label': 'Videos' });
    this.player = el('video', { controls: true, preload: 'metadata', class: 'player' });
    this.checks = el('p', { class: 'checks', 'aria-live': 'polite' });
    this.problem = el('p', { class: 'problem', 'aria-live': 'polite' });
    this.root = el(
      'section',
      { class: 'step', id: 'step-link' },
      el('h2', {}, 'The link'),
      el('label', { for: 'field-link' }, 'archive.org link'),
      this.input,
      this.problem,
      this.about,
      this.videos,
      this.player,
      this.checks,
    );
  }

  update(view: View): void {
    setValue(this.input, view.form.link);
    const linkProblems = view.problems.filter((p) => p.field === 'link' || p.field === 'file');
    fill(this.problem, linkProblems.map((p) => p.message).join(' '));
    const item = view.item;
    fill(this.about, item ? el('strong', {}, item.title) : null, item?.date ? ` · ${item.date}` : null);
    fill(
      this.videos,
      ...(item?.videos ?? []).map((v) =>
        el(
          'label',
          { class: 'choice' },
          el('input', {
            type: 'radio',
            name: 'video',
            value: v.file,
            checked: view.form.file === v.file,
            onchange: () => void this.app.chooseFile(v.file),
          }),
          ` ${v.file} · ${length(v.length)}`,
        ),
      ),
    );
    if (item && !item.selected && item.videos.length > 1 && !view.form.file) {
      this.videos.prepend(el('p', {}, 'Choose the video.'));
    }
    const chosen = item?.videos.find((v) => v.file === view.form.file);
    show(this.player, !!chosen);
    if (chosen && this.playing !== chosen.link) {
      this.playing = chosen.link;
      this.player.src = chosen.link;
    }
    fill(this.checks, checksLine(view));
    this.checks.classList.toggle('bad', !!view.checks && !view.checks.ok);
    if (view.checks?.why) this.checks.append(el('br'), view.checks.why);
  }
}
