// The catalogue: every show, film, event and segment on the site, wanted or found, searchable, filterable by type,
// by "in this preset" and "favourites only", and sortable, with its type, first genres, how complete it is, a
// favourite toggle, and (when the chosen profile shows it) when it's next on. The list is catalogue.json, from
// tools/catalogue.py tag; the channels and times come from the profile's listings.json and schedules. Each name
// opens the title's own page.
import '../styles/base.css';
import '../styles/catalogue.css';
import { byId, el, headerMenu, starButton, startClock } from '../lib/dom';
import { currentProfile, dataUrl, fetchBuildStamp } from '../lib/profile';
import { CHANNELS, EPOCH, loadSchedule, nextAirings, nowSec } from '../lib/schedule';
import { ensureFreshFavs, isFav, onFavChange } from '../lib/stars';
import {
  TYPE_NAMES,
  type TitleSummary,
  type TitleType,
  completenessText,
  completenessWhy,
  nameKey,
  titlesUrl,
} from '../lib/titles';
import { type Totals, totalTiles } from '../lib/tiles';
import { LEAST, LETTERS, type SortKey, fromQuery, toQuery } from './address';
import { type Entry, type Filter, favKeyOf, passesFilters } from './filters';

/** One line of a profile's listings.json: what its channels show (its own kinds: show, news, film, tape, reel) */
interface ListingEntry {
  key: string;
  name: string;
  kind: string;
  channels: number[];
}
const FILTERS: [Filter, string][] = [
  ['all', 'All'],
  ['show', 'Shows'],
  ['film', 'Films'],
  ['event', 'Events'],
  ['segment', 'Segments'],
];
const TYPE_ORDER: TitleType[] = ['show', 'film', 'event', 'segment'];
const PER_PAGE = 150; // longer than this, and the list is split into a tab per letter

/** The view: from the address (Back from a title's page, or a link), else the defaults. */
const state = fromQuery(location.search);
const presetId = currentProfile().id;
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
    type: (e) => TYPE_ORDER.indexOf(e.type),
    tags: (e) => e.tags[0] ?? '~',
    year: (e) => e.year ?? 9999,
    completeness: (e) => e.completeness,
    favourite: (e) => (isFav(presetId, favKeyOf(e)) ? 0 : 1),
    next: (e) => e.next ?? Infinity,
  };
  const x = by[state.sort](a);
  const y = by[state.sort](b);
  const c = x < y ? -1 : x > y ? 1 : sortName(a.name).localeCompare(sortName(b.name));
  return state.desc ? -c : c;
}

/** Nothing to watch: greyed, at 0% */
const missing = (e: Entry) => !e.playable;
/** The Type column says nothing when the list is one type already */
const showType = () => state.type === 'all';

function render(): void {
  const matches = entries.filter((e) => passesFilters(e, state, (key) => isFav(presetId, key)));
  // A long list (and no search) gets a tab per letter
  const tabbed = !state.search.trim() && matches.length > PER_PAGE;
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
  byId('typeHead').hidden = !showType();
  keepInAddress();
  byId('rows').replaceChildren(...shown.map(row));
  document.querySelectorAll<HTMLElement>('th[data-sort]').forEach((th) => {
    const on = th.dataset.sort === state.sort;
    th.setAttribute('aria-sort', on ? (state.desc ? 'descending' : 'ascending') : 'none');
  });
}

/** The view in the address, replaced not pushed: Back leaves the catalogue, and comes back to this view. */
function keepInAddress(): void {
  const query = toQuery(state);
  const want = query ? `?${query}` : location.pathname;
  if ((query ? `?${query}` : '') !== location.search) history.replaceState(null, '', want);
}

function row(e: Entry): HTMLTableRowElement {
  const tr = el('tr');
  if (missing(e)) tr.className = 'missing';
  const name = el('td');
  const a = el('a', 'title', e.name);
  a.href = `title.html?t=${encodeURIComponent(e.slug)}`;
  name.append(a);
  const next = el('td', 'next');
  if (e.next !== undefined && e.nextChannel) {
    const link = el('a', '', e.next <= nowSec() ? `On now on ${e.nextChannel}` : fmtAiring(e.next));
    link.href = `index.html?ch=${e.nextChannel}`;
    next.append(link);
  }
  const complete = el('td', 'n', completenessText(e));
  const why = completenessWhy(e);
  if (why) complete.title = why;
  // Favourite the whole title; a title this preset doesn't carry (no channels) shows the star but disabled.
  const fav = el('td', 'n fav');
  fav.append(starButton({ presetId, key: favKeyOf(e), label: e.name, disabled: e.channels.length === 0 }));
  const cells = [name];
  if (showType()) cells.push(el('td', 'type', TYPE_NAMES[e.type]));
  cells.push(el('td', 'tags', e.tags.join(', ')), el('td', 'n', e.year ? String(e.year) : ''), complete, fav, next);
  tr.append(...cells);
  return tr;
}

function controls(): void {
  byId('kinds').replaceChildren(
    ...FILTERS.map(([type, label]) => {
      const b = el('button', '', label);
      b.setAttribute('aria-pressed', String(type === state.type));
      b.addEventListener('click', () => {
        state.type = type;
        if (state.sort === 'type' && type !== 'all') state.sort = 'name';
        byId('kinds')
          .querySelectorAll('button')
          .forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
        render();
      });
      return b;
    }),
  );
  const least = byId<HTMLSelectElement>('least');
  least.replaceChildren(
    ...LEAST.map((n) => {
      const o = el('option', '', n ? `${n}%` : 'X');
      o.value = String(n);
      if (!n) o.title = 'No limit';
      return o;
    }),
  );
  least.value = String(state.least);
  least.addEventListener('change', () => {
    state.least = Number(least.value) || 0;
    render();
  });
  byId<HTMLInputElement>('search').value = state.search;
  byId<HTMLInputElement>('search').addEventListener('input', (ev) => {
    state.search = (ev.target as HTMLInputElement).value;
    render();
  });
  const toggle = (id: 'inPreset' | 'favsOnly') => {
    const b = byId<HTMLButtonElement>(id);
    b.setAttribute('aria-pressed', String(state[id]));
    b.addEventListener('click', () => {
      state[id] = !state[id];
      b.setAttribute('aria-pressed', String(state[id]));
      render();
    });
  };
  toggle('inPreset');
  toggle('favsOnly');
  document.querySelectorAll<HTMLElement>('th[data-sort]').forEach((th) =>
    th.addEventListener('click', () => {
      const key = th.dataset.sort as SortKey;
      state.desc = state.sort === key ? !state.desc : false;
      state.sort = key;
      render();
    }),
  );
}

/** Every title, with the channels the chosen profile shows it on and what its schedules call it. */
function join(titles: TitleSummary[], listing: ListingEntry[]): Entry[] {
  const byName = new Map<string, ListingEntry[]>();
  const byKey = new Map<string, ListingEntry>();
  for (const l of listing) {
    byKey.set(l.key, l);
    const k = nameKey(l.name);
    byName.set(k, [...(byName.get(k) ?? []), l]);
  }
  return titles.map((t) => {
    const found = [
      ...t.join.ids.map((id) => byKey.get(id)).filter((l): l is ListingEntry => !!l),
      ...t.join.names.flatMap((n) => (byName.get(n) ?? []).filter((l) => (t.type === 'film') === (l.kind === 'film'))),
    ];
    return {
      ...t,
      channels: [...new Set(found.flatMap((l) => l.channels))].sort((a, b) => a - b),
      keys: found.map((l) => l.key),
    };
  });
}

async function load(): Promise<void> {
  const [titles, listings] = await Promise.all([
    fetch(titlesUrl('catalogue.json')).then((r) => r.json() as Promise<{ titles: TitleSummary[]; totals?: Totals }>),
    fetch(dataUrl('listings.json'))
      .then((r) => r.json() as Promise<{ entries: ListingEntry[] }>)
      .catch(() => ({ entries: [] as ListingEntry[] })),
  ]);
  const totals = byId('totals');
  if (titles.totals) totals.replaceChildren(...totalTiles(titles.totals));
  totals.hidden = !titles.totals;
  entries = join(titles.titles, listings.entries);
  render();
  // Then when each is next on: every channel's loop, from now
  const now = nowSec();
  const schedules = await Promise.all(CHANNELS.map((n) => loadSchedule(n)));
  const next = new Map(schedules.map((s) => [s.number, nextAirings(s, now)]));
  for (const e of entries) {
    for (const n of e.channels) {
      for (const key of e.keys) {
        const t = next.get(n)?.get(key);
        if (t !== undefined && (e.next === undefined || t < e.next)) {
          e.next = t;
          e.nextChannel = n;
        }
      }
    }
  }
  render();
}

startClock();
controls();
onFavChange(render);
ensureFreshFavs(presetId, fetchBuildStamp)
  .then(() => load())
  .catch(() => (byId('count').textContent = "The catalogue couldn't be loaded."));
headerMenu();
