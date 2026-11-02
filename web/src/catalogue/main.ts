// The catalogue: every show, film, news bulletin, tape and reel on Rewind TV, searchable, filterable and sortable,
// with when each is next on. The list comes from listings.json, which tools/catalogue.py writes with the schedules.
import '../styles/base.css';
import '../styles/catalogue.css';
import { byId, el, headerMenu, startClock } from '../lib/dom';
import { dataUrl } from '../lib/profile';
import { CHANNELS, EPOCH, loadSchedule, nextAirings, nowSec } from '../lib/schedule';

type Kind = 'show' | 'film' | 'news' | 'tape' | 'reel';
interface Entry {
  key: string;
  name: string;
  kind: Kind;
  year: number | null;
  episodes: number;
  channels: number[];
  /** When it's next on (seconds since EPOCH), on whichever of its channels comes first */
  next?: number;
  nextChannel?: number;
}
type SortKey = 'name' | 'year' | 'episodes' | 'channel' | 'next';

const KINDS: [Kind | 'all', string][] = [
  ['all', 'All'],
  ['show', 'Shows'],
  ['film', 'Films'],
  ['news', 'News'],
  ['tape', 'Tapes'],
  ['reel', 'Ads & continuity'],
];
const LETTERS = [...'ABCDEFGHIJKLMNOPQRSTUVWXYZ', '0–9'];
const PER_PAGE = 150; // longer than this, and the list is split into a tab per letter

const state = {
  search: '',
  kind: 'all' as Kind | 'all',
  channel: 0,
  letter: 'A',
  sort: 'name' as SortKey,
  desc: false,
};
let entries: Entry[] = [];

/** Sorting ignores a leading "The" and punctuation: "The Bill" is under B. */
const sortName = (n: string) =>
  n
    .toLowerCase()
    .replace(/^the\s+/, '')
    .replace(/[^a-z0-9 ]/g, '')
    .trim();
const letterOf = (n: string) => {
  const c = sortName(n)[0]?.toUpperCase() ?? '';
  return c >= 'A' && c <= 'Z' ? c : '0–9';
};

/** "Nov 18th, 17:45" */
function fmtAiring(sec: number): string {
  const d = new Date(EPOCH + sec * 1000);
  const day = d.getDate();
  const th =
    day % 10 === 1 && day !== 11
      ? 'st'
      : day % 10 === 2 && day !== 12
        ? 'nd'
        : day % 10 === 3 && day !== 13
          ? 'rd'
          : 'th';
  const time = d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  return `${d.toLocaleDateString('en-GB', { month: 'short' })} ${day}${th}, ${time}`;
}

function compare(a: Entry, b: Entry): number {
  const by: Record<SortKey, (e: Entry) => string | number> = {
    name: (e) => sortName(e.name),
    year: (e) => e.year ?? 9999,
    episodes: (e) => e.episodes,
    channel: (e) => e.channels[0] ?? 9,
    next: (e) => e.next ?? Infinity,
  };
  const x = by[state.sort](a);
  const y = by[state.sort](b);
  const c = x < y ? -1 : x > y ? 1 : sortName(a.name).localeCompare(sortName(b.name));
  return state.desc ? -c : c;
}

function render(): void {
  const q = state.search.trim().toLowerCase();
  const matches = entries.filter(
    (e) =>
      (state.kind === 'all' || e.kind === state.kind) &&
      (!state.channel || e.channels.includes(state.channel)) &&
      (!q || e.name.toLowerCase().includes(q)),
  );
  // A long list (and no search) gets a tab per letter
  const tabbed = !q && matches.length > PER_PAGE;
  const letters = byId('letters');
  letters.hidden = !tabbed;
  let shown = matches;
  if (tabbed) {
    const have = new Set(matches.map((e) => letterOf(e.name)));
    if (!have.has(state.letter)) state.letter = LETTERS.find((l) => have.has(l)) ?? 'A';
    letters.replaceChildren(
      ...LETTERS.map((l) => {
        const b = el('button', '', l);
        b.setAttribute('role', 'tab');
        b.setAttribute('aria-selected', String(l === state.letter));
        b.disabled = !have.has(l);
        b.addEventListener('click', () => {
          state.letter = l;
          render();
        });
        return b;
      }),
    );
    shown = matches.filter((e) => letterOf(e.name) === state.letter);
  }
  shown = [...shown].sort(compare);

  byId('count').textContent =
    `${matches.length.toLocaleString('en-GB')} of ${entries.length.toLocaleString('en-GB')}` +
    (tabbed ? ` · showing ${shown.length} under ${state.letter}` : '');
  byId('rows').replaceChildren(...shown.map(row));
  document.querySelectorAll<HTMLElement>('th[data-sort]').forEach((th) => {
    const on = th.dataset.sort === state.sort;
    th.setAttribute('aria-sort', on ? (state.desc ? 'descending' : 'ascending') : 'none');
  });
}

function row(e: Entry): HTMLTableRowElement {
  const tr = el('tr');
  const name = el('td', '', e.name);
  if (e.kind !== 'show') name.append(el('span', `kind ${e.kind}`, e.kind === 'reel' ? 'ads' : e.kind));
  const next = el('td', 'next');
  if (e.next !== undefined && e.nextChannel) {
    const a = el('a', '', e.next <= nowSec() ? `On now on ${e.nextChannel}` : fmtAiring(e.next));
    a.href = `index.html?ch=${e.nextChannel}`;
    next.append(a);
  } else next.textContent = '–';
  tr.append(
    name,
    el('td', 'n', e.year ? String(e.year) : '–'),
    el('td', 'n', String(e.episodes)),
    el('td', 'n', e.channels.join(', ')),
    next,
  );
  return tr;
}

function controls(): void {
  byId('kinds').replaceChildren(
    ...KINDS.map(([kind, label]) => {
      const b = el('button', '', label);
      b.setAttribute('aria-pressed', String(kind === state.kind));
      b.addEventListener('click', () => {
        state.kind = kind;
        byId('kinds')
          .querySelectorAll('button')
          .forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
        render();
      });
      return b;
    }),
  );
  const select = byId<HTMLSelectElement>('channel');
  select.replaceChildren(el('option', '', 'All'), ...CHANNELS.map((n) => el('option', '', String(n))));
  select.addEventListener('change', () => {
    state.channel = Number(select.value) || 0;
    render();
  });
  byId<HTMLInputElement>('search').addEventListener('input', (ev) => {
    state.search = (ev.target as HTMLInputElement).value;
    render();
  });
  document.querySelectorAll<HTMLElement>('th[data-sort]').forEach((th) =>
    th.addEventListener('click', () => {
      const key = th.dataset.sort as SortKey;
      state.desc = state.sort === key ? !state.desc : false;
      state.sort = key;
      render();
    }),
  );
}

async function load(): Promise<void> {
  const listings = (await fetch(dataUrl('listings.json')).then((r) => r.json())) as { entries: Entry[] };
  entries = listings.entries;
  render();
  // Then when each is next on: every channel's loop, from now
  const now = nowSec();
  const schedules = await Promise.all(CHANNELS.map((n) => loadSchedule(n)));
  const next = new Map(schedules.map((s) => [s.number, nextAirings(s, now)]));
  for (const e of entries) {
    for (const n of e.channels) {
      const t = next.get(n)?.get(e.key);
      if (t !== undefined && (e.next === undefined || t < e.next)) {
        e.next = t;
        e.nextChannel = n;
      }
    }
  }
  render();
}

startClock();
controls();
load().catch(() => (byId('count').textContent = "The catalogue couldn't be loaded."));
headerMenu();
