// Stats: the numbers behind the schedule, from stats.json, which tools/catalogue.py writes with the schedules.
// Per-profile: dataUrl('stats.json') resolves to the current profile's file, and chooseProfile reloads the page.
import '../styles/base.css';
import '../styles/stats.css';
import { byId, el, headerMenu, startClock } from '../lib/dom';
import { dataUrl } from '../lib/profile';

interface ChannelStats {
  number: number;
  loop_days: number;
  programmes: number;
  episodes: number;
  episode_hours: number;
  tapes: number;
  tape_hours: number;
  films: number;
  hours: [number, number];
  biggest: { name: string; episodes: number }[];
}

interface Stats {
  updated: string;
  hours: number;
  episodes: number;
  programmes: number;
  films: number;
  tapes: number;
  channels: ChannelStats[];
}

const fmt = (n: number) => n.toLocaleString('en-GB');
const onAir = ([a, b]: [number, number]) =>
  b - a >= 24 ? '24 hours' : `${String(a).padStart(2, '0')}:00–${String(b).padStart(2, '0')}:00`;

function row(cells: (string | [string, string])[], header = false): HTMLTableRowElement {
  const tr = el('tr');
  for (const cell of cells) {
    const [text, className] = typeof cell === 'string' ? [cell, ''] : cell;
    tr.append(el(header ? 'th' : 'td', className, text));
  }
  return tr;
}

function tile(value: string, label: string): HTMLElement {
  const t = el('div', 'tile');
  t.append(el('b', '', value), el('span', '', label));
  return t;
}

function show(s: Stats): void {
  byId('updated').textContent =
    `updated ${new Date(s.updated).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}`;
  byId('tiles').replaceChildren(
    tile(fmt(s.hours), 'hours of television'),
    tile(fmt(s.episodes), 'episodes'),
    tile(fmt(s.programmes), 'programmes'),
    tile(fmt(s.films), 'films'),
    tile(fmt(s.tapes), 'off-air tapes'),
  );

  byId('channels').replaceChildren(
    row(['Ch', 'On air', ['Loop', 'n'], ['Shows', 'n'], ['Episodes', 'n'], ['Tapes', 'n'], ['Films', 'n']], true),
    ...s.channels.map((c) =>
      row([
        [String(c.number), 'ch'],
        onAir(c.hours),
        [`${c.loop_days} days`, 'n'],
        [fmt(c.programmes), 'n'],
        [`${fmt(c.episodes)} (${fmt(c.episode_hours)}h)`, 'n'],
        [`${fmt(c.tapes)} (${fmt(c.tape_hours)}h)`, 'n'],
        [fmt(c.films), 'n'],
      ]),
    ),
  );

  byId('biggest').replaceChildren(
    row(['Ch', 'Show', ['Episodes', 'n']], true),
    ...s.channels.flatMap((c) =>
      c.biggest.map((b, i) => row([[i ? '' : String(c.number), 'ch'], b.name, [fmt(b.episodes), 'n']])),
    ),
  );
}

fetch(dataUrl('stats.json'))
  .then((r) => r.json() as Promise<Stats>)
  .then(show)
  .catch(() => byId('tiles').replaceChildren(tile('–', 'statistics unavailable')));
headerMenu();
startClock();
