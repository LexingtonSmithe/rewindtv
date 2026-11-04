// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PanelInfo } from '../lib/panel';
import { EPOCH, Schedule, type Slot } from '../lib/schedule';
import { NowPanel } from './now';

// The ids P301 reads; the panel throws if any is missing, so the test page carries them all.
const IDS = [
  'tlStart',
  'tlEnd',
  'tlFill',
  'tlLeft',
  'nowMeta',
  'nowTitle',
  'nowEp',
  'nowSum',
  'nowKind',
  'nowAired',
  'nowRating',
  'nowTags',
  'nowEstimateNote',
  'tapeLink',
  'showLink',
  'aboutShow',
];

function page(): void {
  document.body.innerHTML = IDS.map((id) =>
    id === 'tapeLink' || id === 'showLink' ? `<a id="${id}" href="#"></a>` : `<div id="${id}"></div>`,
  ).join('');
}

function scheduleOf(slot: Omit<Slot, 'key'>): Schedule {
  return new Schedule(1, 'Channel 1', [{ ...slot, key: `1/0:${slot.id}/${slot.file}` }]);
}

const text = (id: string) => document.getElementById(id)!.textContent;

describe('NowPanel', () => {
  beforeEach(() => {
    page();
    // Freeze the clock at EPOCH so the slot on air starts at second 0.
    vi.useFakeTimers();
    vi.setSystemTime(EPOCH);
  });
  afterEach(() => vi.useRealTimers());

  it('shows a break without crashing and blanks the programme fields', () => {
    const schedule = scheduleOf({
      id: 'break',
      file: '',
      title: 'Adverts',
      break: true,
      duration: 120,
      chapters: [{ at: 0, title: 'Adverts' }],
    });
    const panel = new NowPanel();
    expect(() => panel.update(schedule.locate(0))).not.toThrow();
    expect(text('nowTitle')).toBe('Adverts');
    expect(text('nowEp')).toBe('');
    expect(text('nowSum')).toBe('');
    expect(text('nowTags')).toBe('');
    expect(document.getElementById('nowKind')!.hidden).toBe(true);
    expect(document.getElementById('aboutShow')!.hidden).toBe(true);
  });

  it('shows a closedown (chapterless slot) without crashing', () => {
    const schedule = scheduleOf({
      id: 'closedown',
      file: '',
      title: 'Closedown',
      closedown: true,
      duration: 3600,
      chapters: [],
    });
    const panel = new NowPanel();
    expect(() => panel.update(schedule.locate(0))).not.toThrow();
    expect(text('nowTitle')).toBe('Closedown');
    expect(text('nowSum')).toBe('');
  });

  it('reads a programme chapter through c.info', () => {
    const info: PanelInfo = {
      kind: 'show',
      show: 'Sharpe',
      season: 2,
      episode: 5,
      episodeTitle: "Sharpe's Eagle",
      episodeSummary: 'Sharpe wins the colours back.',
      rating: 'PG',
      tags: ['Drama', 'War'],
      wikipediaLink: 'https://en.wikipedia.org/wiki/Sharpe',
      archive: { id: 'sharpe-ep5' },
    };
    const schedule = scheduleOf({
      id: 'sharpe',
      file: 'sharpe.mp4',
      title: 'Sharpe',
      duration: 3000,
      chapters: [{ at: 0, title: 'Sharpe', info }],
    });
    const panel = new NowPanel();
    panel.update(schedule.locate(0));
    expect(text('nowTitle')).toBe('Sharpe');
    expect(text('nowEp')).toBe("S02 E05 · Sharpe's Eagle");
    expect(text('nowSum')).toBe('Sharpe wins the colours back.');
    expect(text('nowTags')).toBe('Drama · War');
    expect((document.getElementById('tapeLink') as HTMLAnchorElement).href).toBe(
      'https://archive.org/details/sharpe-ep5',
    );
    expect(document.getElementById('aboutShow')!.hidden).toBe(false);
  });
});
