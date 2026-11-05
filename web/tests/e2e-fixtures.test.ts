// The end-to-end fixtures (e2e/fixtures/public/, written by e2e/fixtures/make.ts) read through the site's own
// parsers, so they can't drift from the formats tools/catalogue.py writes without a test noticing.
import { describe, expect, it } from 'vitest';
import { PROFILES } from '../src/lib/profile';
import { CHANNELS, Schedule, type ScheduleFile } from '../src/lib/schedule';
import type { Title, TitleSummary } from '../src/lib/titles';

const files = import.meta.glob<ScheduleFile>('../e2e/fixtures/public/schedules/*/*_schedule_*.json', {
  eager: true,
  import: 'default',
});
const stats = import.meta.glob<{ built?: string; channels?: { number: number }[] }>(
  '../e2e/fixtures/public/schedules/*/*_stats.json',
  { eager: true, import: 'default' },
);
const listings = import.meta.glob<{ channels: Record<string, { kind: string }[]>; entries: { kind: string }[] }>(
  '../e2e/fixtures/public/schedules/*/*_listings.json',
  { eager: true, import: 'default' },
);

const presetOf = (path: string) => /schedules\/([^/]+)\//.exec(path)![1]!;

describe('e2e fixtures', () => {
  it('has schedules for some presets and leaves preset_5 unbuilt', () => {
    const presets = new Set(Object.keys(files).map(presetOf));
    expect([...presets].every((p) => PROFILES.some((x) => x.id === p))).toBe(true);
    expect(presets.has('preset_0')).toBe(true);
    expect(presets.has('preset_5')).toBe(false);
  });

  it.each(Object.entries(files))('%s is a version 2 schedule of whole days', (path, file) => {
    expect(file.version).toBe(2);
    expect(CHANNELS).toContain(file.number);
    expect(path).toContain(`_schedule_${file.number}.json`);
    for (const [m] of file.slots ?? []) expect(file.media?.[m]).toBeDefined();
    const s = Schedule.fromFile(file);
    expect(s.total % 86400).toBe(0);
    expect(s.slots.every((x) => x.duration > 0)).toBe(true);
  });

  it.each(Object.entries(stats))('%s carries a build stamp and a row per channel built', (path, s) => {
    expect(s.built).toMatch(/^\d{4}-\d{2}-\d{2}T/);
    const built = Object.keys(files)
      .filter((f) => presetOf(f) === presetOf(path))
      .map((f) => Number(/_schedule_(\d)\.json$/.exec(f)![1]));
    expect(s.channels?.map((c) => c.number).sort()).toEqual(built.sort());
  });

  it.each(Object.entries(listings))('%s uses only the kinds the scheduler writes', (_, l) => {
    const kinds = new Set(['show', 'news', 'tape', 'film', 'reel']);
    expect(l.entries.every((e) => kinds.has(e.kind))).toBe(true);
    expect(
      Object.values(l.channels)
        .flat()
        .every((e) => kinds.has(e.kind)),
    ).toBe(true);
  });
});

const catalogue = import.meta.glob<{ titles: TitleSummary[] }>('../e2e/fixtures/public/catalogue.json', {
  eager: true,
  import: 'default',
});
const titlePages = import.meta.glob<Title>('../e2e/fixtures/public/titles/*.json', { eager: true, import: 'default' });

describe('e2e catalogue fixtures', () => {
  const titles = Object.values(catalogue)[0]!.titles;

  it('has unique slugs, and enough titles for the letter tabs', () => {
    expect(new Set(titles.map((t) => t.slug)).size).toBe(titles.length);
    expect(titles.length).toBeGreaterThan(150);
  });

  it.each(Object.entries(titlePages))('%s matches its catalogue line', (path, page) => {
    expect(path).toContain(`/${page.slug}.json`);
    const line = titles.find((t) => t.slug === page.slug);
    expect(line?.name).toBe(page.name);
    expect(line?.type).toBe(page.type);
    for (const g of page.groups ?? []) expect(g.episodes.length).toBe(g.total);
  });
});
