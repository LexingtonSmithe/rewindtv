// "Which came first?" (P502, teletext-games R10, design 9): draws the pair from first_pool.json (written by `quiz`),
// takes the keys and taps. The rules are in game.ts.
import '../../styles/base.css';
import '../../styles/games.css';
import { el, headerMenu, prefersLessMotion, startClock } from '../../lib/dom';
import { typingPage } from '../../lib/teletext';
import { read, write } from '../quiz/store';
import { browserStore } from '../../lib/storage';
import { type Entry, type Round, type Side, earlier, newRound, next, pick, pickedRight, what } from './game';

const BEST_KEY = 'first:best';
/** How long both years show after a right pick before the next pair (not with less motion: NEXT moves on). */
const SHOW_MS = 1500;

const root = document.getElementById('first')!;
let pool: Entry[] = [];
let round: Round | null = null;
let playing = false;
let timer: number | undefined;

function loadBest(): number {
  const b = read(browserStore(), BEST_KEY);
  return typeof b === 'number' && b > 0 ? b : 0;
}

function saveBest(run: number): number {
  const best = Math.max(loadBest(), run);
  if (run > 0 && best === run) write(browserStore(), BEST_KEY, best);
  return best;
}

function button(text: string, onClick: () => void, className = 'quiz-button'): HTMLButtonElement {
  const b = el('button', className, text);
  b.type = 'button';
  b.addEventListener('click', onClick);
  return b;
}

function drawMenu(): void {
  const best = loadBest();
  const parts: HTMLElement[] = [
    el('h1', 'quiz-title', 'WHICH CAME FIRST?'),
    el('p', '', 'Two shows or films from the catalogue. Pick the one that began, or came out, first.'),
    el('p', '', 'Get it right and the earlier one stays for the next. One wrong and it’s over.'),
  ];
  if (best) parts.push(el('p', 'quiz-note', `Best run: ${best}.`));
  if (pool.length > 1) parts.push(button('PLAY', start, 'quiz-button go'));
  else parts.push(el('p', 'quiz-note', 'Nothing to play yet.'));
  parts.push(el('p', 'quiz-keys', 'Pick with the red or green key, ← or →, A or B, or a tap.'));
  root.replaceChildren(...parts);
}

function card(r: Round, side: Side): HTMLButtonElement {
  const e = r.pair[side];
  const b = button('', () => choose(side), `fc-pick ${side === 0 ? 'key-red' : 'key-green'}`);
  b.append(el('span', 'letter', side === 0 ? 'A' : 'B'), el('span', 'fc-name', e.name), el('span', 'fc-what', what(e)));
  if (r.picked !== null) {
    b.disabled = true;
    b.append(el('span', 'fc-year', String(e.year)));
    b.classList.add(side === earlier(r) ? 'right' : 'wrong');
  }
  b.setAttribute(
    'aria-label',
    `${side === 0 ? 'A' : 'B'}: ${e.name}, ${what(e)}${r.picked !== null ? `, ${e.year}` : ''}`,
  );
  return b;
}

function drawRound(r: Round): void {
  const status = el('div', 'quiz-status');
  status.append(el('span', 'q-count', `RUN ${r.run}`), el('span', 'q-score', `BEST ${Math.max(loadBest(), r.run)}`));
  const pair = el('div', 'fc-pair');
  pair.append(card(r, 0), card(r, 1));
  const parts: HTMLElement[] = [status, el('h2', 'q-text', 'Which came first?'), pair];
  if (r.picked !== null) {
    const ok = pickedRight(r);
    const said = el('div', `verdict ${ok ? 'right' : 'wrong'}`);
    const [a, b] = r.pair;
    said.append(el('p', 'verdict-line', `${ok ? 'RIGHT!' : 'WRONG.'} ${a.year} · ${b.year}`));
    if (ok) said.append(button('NEXT ▶', advance, 'quiz-button go'));
    parts.push(said);
  }
  root.replaceChildren(...parts);
}

function drawOver(r: Round): void {
  const best = saveBest(r.run);
  const parts: HTMLElement[] = [el('h1', 'quiz-title', 'GAME OVER')];
  const [a, b] = r.pair;
  const first = r.pair[earlier(r)];
  parts.push(
    el('p', '', `${first.name} came first: ${a.name} ${a.year}, ${b.name} ${b.year}.`),
    el('p', 'quiz-score', `Your run: ${r.run}.`),
    el('p', 'quiz-note', r.run >= best && r.run > 0 ? 'A new best!' : `Best run: ${best}.`),
    button('PLAY AGAIN', start, 'quiz-button go'),
    button('BACK', toMenu),
  );
  root.replaceChildren(...parts);
}

function draw(): void {
  if (!playing || !round) drawMenu();
  else if (round.over) drawOver(round);
  else drawRound(round);
  root.querySelector<HTMLElement>('.quiz-button.go')?.focus({ preventScroll: true });
}

function start(): void {
  window.clearTimeout(timer);
  round = newRound(pool, Math.random, round?.recent ?? []);
  playing = !!round;
  draw();
}

function choose(side: Side): void {
  if (!round || round.picked !== null || round.over) return;
  round = pick(round, side);
  if (!pickedRight(round)) {
    // (the years show for a moment before the end, as a right pick's do)
    drawRound(round);
    timer = window.setTimeout(draw, prefersLessMotion() ? 0 : SHOW_MS);
    return;
  }
  draw();
  if (!prefersLessMotion()) timer = window.setTimeout(advance, SHOW_MS);
}

function advance(): void {
  window.clearTimeout(timer);
  if (!round || round.picked === null || !pickedRight(round)) return;
  round = next(round, pool);
  draw();
}

function toMenu(): void {
  window.clearTimeout(timer);
  playing = false;
  draw();
}

document.addEventListener('keydown', (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey || typingPage()) return;
  const target = e.target as HTMLElement;
  if (target.matches?.('input, textarea, select')) return;
  if (!playing || !round) return;
  const key = e.key.toLowerCase();
  if (round.picked === null && !round.over) {
    const side = key === 'a' || key === 'arrowleft' ? 0 : key === 'b' || key === 'arrowright' ? 1 : null;
    if (side !== null) {
      e.preventDefault();
      choose(side);
    }
  } else if (key === 'enter' && round.picked !== null && pickedRight(round)) {
    e.preventDefault();
    advance();
  }
  if (key === 'escape') toMenu();
});

startClock();
headerMenu();
void (async () => {
  try {
    const r = await fetch('games/first_pool.json', { cache: 'no-cache' });
    pool = r.ok ? ((await r.json()) as Entry[]).filter((e) => typeof e.year === 'number' && !!e.name) : [];
  } catch {
    pool = [];
  }
  draw();
})();
