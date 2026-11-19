// Rewind Video, the shop (rewind-video R2): this week's tapes on the shelves (U and PG, 12 and 15, 18), a group that
// outgrows a shelf taking another beneath. Selecting a box opens
// out its back; Rent puts the tape in the VCR (vhs.html). One tape out at a time.
import '../styles/base.css';
import '../styles/video.css';
import { byId, el, headerMenu, prefersLessMotion, startClock } from '../lib/dom';
import { collectOverdue, forgetLate, lateFee, load, rent, save } from '../lib/rental';
import { type Rating, type VhsFilm, type Week, currentWeek, daysInto, makeTape } from '../lib/tape';
import { loadFilms, loadPreroll, loadWeeks } from '../lib/vhsData';
import { fall } from '../lib/falling';
import {
  type Filler,
  NEXT_SHELF,
  SHELF_SIZE,
  SHELVES,
  estimateNote,
  factLine,
  rentState,
  previewSeason,
  ratingText,
  seasonSign,
  sticker,
  stockShelf,
} from './shop';

const shelves = byId('shelves');
/** The week on the shelves, for how far into it a film is rented. */
let thisWeek: Week | null = null;
let open: { key: string; back: HTMLElement; box: HTMLButtonElement } | null = null;

function shut(message: string): void {
  byId('shopWeek').textContent = message;
  shelves.replaceChildren();
}

function showOut(films: Map<string, VhsFilm>): void {
  const out = load().out;
  const line = byId('shopOut');
  line.hidden = !out;
  if (!out) return;
  const name = out.box?.name ?? films.get(out.film)?.name ?? 'A tape';
  line.replaceChildren(`You have ${name} out. `, Object.assign(el('a', '', 'Watch it'), { href: 'vhs.html' }));
}

/** A box's front (R2.2): the title, the year and the rating, no pictures. */
function boxFront(film: VhsFilm, rating: Rating, outOfStock: boolean, season: string | null): HTMLButtonElement {
  const box = el('button', `box r${rating}`);
  box.type = 'button';
  box.setAttribute('aria-expanded', 'false');
  box.append(
    el('span', 'cert', ratingText(film) || rating),
    el('strong', 'box-title', film.name),
    el('span', 'box-year', film.year ? String(film.year) : ''),
    el('span', 'box-vhs', outOfStock ? 'OUT OF STOCK' : 'VHS'),
  );
  if (season) box.append(el('span', 'box-sticker', season));
  if (outOfStock) box.classList.add('gone');
  return box;
}

/** A box's back (R2.3): the blurb and the facts, and Rent or why not. */
function boxBack(film: VhsFilm, outOfStock: boolean, back: HTMLElement): void {
  back.replaceChildren();
  back.append(el('h2', '', film.name), el('p', 'facts', factLine(film)));
  if (film.summary) back.append(el('p', 'blurb', film.summary));
  const labels = [...(film.genres ?? []), ...(film.countries ?? [])];
  if (labels.length) back.append(el('p', 'labels', labels.join(' · ')));
  const note = estimateNote(film);
  if (note) back.append(el('p', 'estimate-note', note));

  const actions = el('div', 'actions');
  const state = rentState(film, outOfStock, load());
  if (state.kind === 'rent') {
    const b = el('button', 'rent', 'Rent');
    b.type = 'button';
    b.addEventListener('click', () => void rentFilm(film, b));
    actions.append(b);
  } else if (state.kind === 'yours') {
    actions.append(el('span', 'state', 'Rented by you'), Object.assign(el('a', 'rent', 'Watch'), { href: 'vhs.html' }));
  } else if (state.kind === 'other-out') {
    actions.append(
      el('span', 'state', `Return ${state.film} first`),
      Object.assign(el('a', 'rent', 'To the VCR'), { href: 'vhs.html' }),
    );
  } else {
    actions.append(el('span', 'state', 'Out of stock'));
  }
  back.append(actions);
}

async function rentFilm(film: VhsFilm, button: HTMLButtonElement): Promise<void> {
  button.disabled = true;
  button.textContent = 'Fetching the tape…';
  const pool = await loadPreroll();
  const result = rent(load(), film.key, () =>
    makeTape(
      film,
      pool ?? { loudness_target: null, adverts: [], cartoons: [], trailers: [] },
      Math.random,
      new Date(),
      thisWeek ? daysInto(thisWeek, Date.now()) : 0,
    ),
  );
  if (!result.ok) {
    button.textContent = 'Return your tape first';
    return;
  }
  save(result.rentals);
  location.href = 'vhs.html';
}

function toggle(film: VhsFilm, outOfStock: boolean, box: HTMLButtonElement, back: HTMLElement): void {
  const same = open?.key === film.key;
  if (open) {
    open.back.hidden = true;
    open.box.setAttribute('aria-expanded', 'false');
    open.box.classList.remove('picked');
    open = null;
  }
  if (same) return;
  boxBack(film, outOfStock, back);
  back.hidden = false;
  box.setAttribute('aria-expanded', 'true');
  box.classList.add('picked');
  open = { key: film.key, back, box };
  back.scrollIntoView({ block: 'nearest', behavior: prefersLessMotion() ? 'auto' : 'smooth' });
}

/** A box that isn't a film: an empty case, or a reminder of what's at the counter. Not a control. */
function fillerBox(filler: Filler): HTMLElement {
  if (filler.kind === 'snack') {
    const box = el('div', 'box snack');
    box.setAttribute('role', 'note');
    box.setAttribute('aria-label', `${filler.name}: ${filler.line}`);
    box.append(
      el('span', 'snack-tag', 'AT THE COUNTER'),
      el('strong', 'box-title', filler.name),
      el('span', 'snack-line', filler.line),
    );
    return box;
  }
  const box = el('div', 'box empty');
  box.setAttribute('aria-hidden', 'true');
  box.append(el('span', 'box-vhs', filler.kind === 'rented' ? 'RENTED' : 'OUT OF STOCK'));
  return box;
}

function drawShelves(week: Week, films: Map<string, VhsFilm>): void {
  const gone = new Set(week.out_of_stock);
  shelves.replaceChildren(
    ...SHELVES.flatMap(({ ratings, name }, i) => {
      const onShelf = ratings.flatMap((rating) =>
        (week.films[rating] ?? []).filter((k) => films.has(k)).map((key) => ({ key, rating })),
      );
      if (!onShelf.length) return [];
      const shelf = el('section', 'shelf');
      shelf.setAttribute('aria-label', `Rated ${ratings.join(' and ')}: ${name}`);
      const sign = el('div', 'shelf-sign');
      sign.append(...ratings.map((r) => el('span', `cert r${r}`, r)), el('span', '', name));
      const rows: HTMLElement[] = [];
      const back = el('div', 'back');
      back.hidden = true;
      back.id = `back-${i}`;
      for (const [n, item] of stockShelf(onShelf, `${week.start}:${i}`).entries()) {
        if (n % SHELF_SIZE === 0) rows.push(el('div', 'boxes'));
        const row = rows[rows.length - 1]!;
        if ('filler' in item) {
          row.append(fillerBox(item.filler));
          continue;
        }
        const { key, rating } = item.film;
        const film = films.get(key)!;
        const box = boxFront(film, rating, gone.has(key), sticker(week, key));
        box.setAttribute('aria-controls', back.id);
        box.addEventListener('click', () => toggle(film, gone.has(key), box, back));
        row.append(box);
      }
      shelf.append(sign, ...rows, back);
      return [shelf];
    }),
  );
}

/** A tape kept past its week, taken back (open question 2): told once, with a joke late fee, then forgotten. */
function tellLate(): void {
  const rentals = load();
  const late = rentals.late;
  if (!late) return;
  save(forgetLate(rentals));
  byId('lateText').textContent =
    `${late.name} was still out when the new tapes went on the shelves, so we've collected it.`;
  byId('lateFee').textContent =
    `Late fee: ${lateFee(late.days)} (${late.days} day${late.days === 1 ? '' : 's'} at ${lateFee(1)}). Just this once, it's on the house.`;
  const dialog = byId<HTMLDialogElement>('lateNotice');
  byId('lateOk').onclick = () => dialog.close();
  dialog.showModal();
}

async function openShop(weeks: Week[] | null): Promise<void> {
  const films = await loadFilms();
  if (!weeks || !films) return shut('The shop is shut. Back soon.');
  const week = currentWeek(weeks, Date.now());
  if (!week) return shut('The shop opens soon.');
  thisWeek = week;
  byId('shopWeek').textContent = `This week's tapes · ${NEXT_SHELF}`;
  const season = previewSeason(location.search) ?? week.season;
  const sign = byId('shopSeason');
  sign.textContent = seasonSign(season) ?? '';
  sign.hidden = !season;
  if (season) sign.dataset.season = season.id;
  fall(byId('falling'), season?.id ?? null, prefersLessMotion());
  showOut(films);
  drawShelves(week, films);
}

// With a tape out, the place to be is the VCR (owner, 12 Nov 2026): the shop is for choosing a tape, which comes once
// it's back. `replace`, so Back doesn't bounce between the two. A tape out since before this week's shelves is taken
// back first (open question 2), and the shop says so.
async function start(): Promise<void> {
  const weeks = await loadWeeks();
  const rentals = load();
  const collected = weeks ? collectOverdue(rentals, weeks, Date.now()) : rentals;
  if (collected !== rentals) save(collected);
  if (collected.out) return location.replace('vhs.html');
  startClock();
  headerMenu();
  tellLate();
  void openShop(weeks);
}

void start();
