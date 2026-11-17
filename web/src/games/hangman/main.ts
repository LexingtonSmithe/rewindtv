// No Signal (P503, teletext-games R12, design 11.3): today's five puzzles and practice, drawn from what `quiz` writes
// to public/games/. The rules are in game.ts; this draws them and takes the keys and taps.
import '../../styles/base.css';
import '../../styles/games.css';
import { el, headerMenu, startClock } from '../../lib/dom';
import { typingPage } from '../../lib/teletext';
import { dayAt, ukDate } from '../days';
import {
  type Game,
  KIND_NAMES,
  LOSSES,
  MISSES,
  type Puzzle,
  type PuzzleDay,
  clue,
  finished,
  guess,
  hit,
  lastOne,
  losses,
  newGame,
  next,
  nextPractice,
  points,
  resultLine,
  shownAnswer,
  solved,
  solvedCount,
  worth,
} from './game';
import { picture } from './picture';
import { addSeen, loadBest, loadSeen, loadToday, saveBest, saveToday } from './store';

const ROWS = ['QWERTYUIOP', 'ASDFGHJKL', 'ZXCVBNM'] as const;

const root = document.getElementById('hangman')!;
let today: PuzzleDay | null = null;
let poolFiles: string[] = [];
let poolAt = -1;
let pool: Puzzle[] = [];
let game: Game | null = null;
let showingAnswers = false;
let moving = false;

async function getJson<T>(file: string): Promise<T | null> {
  try {
    const r = await fetch(`games/${file}`, { cache: 'no-cache' });
    return r.ok ? ((await r.json()) as T) : null;
  } catch {
    return null;
  }
}

// ---------- practice's puzzles, a pool file at a time ----------

async function loadPoolFile(): Promise<boolean> {
  if (!poolFiles.length) return false;
  poolAt = poolAt < 0 ? Math.floor(Math.random() * poolFiles.length) : (poolAt + 1) % poolFiles.length;
  const file = poolFiles[poolAt];
  const ps = file ? await getJson<Puzzle[]>(file) : null;
  if (!ps?.length) return false;
  pool = ps;
  return true;
}

async function practicePuzzle(asked: Puzzle[]): Promise<Puzzle | null> {
  for (let tries = 0; tries <= poolFiles.length; tries++) {
    const p = nextPractice(pool, loadSeen(), asked);
    if (p) return p;
    if (!(await loadPoolFile())) break;
  }
  return nextPractice(pool, [], asked);
}

// ---------- drawing ----------

function button(text: string, onClick: () => void, className = 'quiz-button'): HTMLButtonElement {
  const b = el('button', className, text);
  b.type = 'button';
  b.addEventListener('click', onClick);
  return b;
}

function copyButton(line: string): HTMLButtonElement {
  const b = button('COPY RESULT', () => {
    const done = () => (b.textContent = 'COPIED');
    navigator.clipboard?.writeText(line).then(done, () => (b.textContent = 'SELECT AND COPY ABOVE'));
  });
  return b;
}

function answersList(puzzles: Puzzle[], solvedIds: Map<string, boolean>): HTMLElement {
  const list = el('ol', 'quiz-answers');
  for (const p of puzzles) {
    const ok = solvedIds.get(p.id);
    const li = el('li', ok ? 'right' : 'wrong');
    const mark = ok === undefined ? '-' : ok ? '✓' : '✗';
    li.append(el('span', 'a-q', KIND_NAMES[p.kind]), el('span', 'a-mine', `${mark} ${p.answer}`));
    list.append(li);
  }
  return list;
}

function drawMenu(): void {
  const parts: HTMLElement[] = [el('h1', 'quiz-title', 'NO SIGNAL')];
  const todayBox = el('div', 'quiz-card');
  if (!today) {
    todayBox.append(el('h2', '', "TODAY'S PUZZLES"), el('p', '', 'No puzzles today. Try some practice.'));
  } else {
    const go = loadToday(today.day);
    todayBox.append(el('h2', '', `TODAY'S PUZZLES · ${ukDate(today.day)}`));
    if (go) {
      const won = go.outcomes.filter((o) => o.solved).length;
      const line = resultLine(today.day, won, today.puzzles.length, go.score);
      todayBox.append(
        el('p', 'quiz-score', `You scored ${go.score}: ${won} of ${today.puzzles.length} found.`),
        el('p', 'result-line', line),
        copyButton(line),
        button(showingAnswers ? 'HIDE THE ANSWERS' : 'THE ANSWERS', () => {
          showingAnswers = !showingAnswers;
          draw();
        }),
        el('p', 'quiz-note', 'New puzzles at midnight.'),
      );
      if (showingAnswers)
        todayBox.append(answersList(today.puzzles, new Map(go.outcomes.map((o) => [o.id, o.solved]))));
    } else {
      todayBox.append(
        el('p', '', `A show, a film or an actor, a letter at a time. ${today.puzzles.length} puzzles. One go a day.`),
        button('PLAY TODAY’S PUZZLES', () => void start('today'), 'quiz-button go'),
      );
    }
  }
  const practiceBox = el('div', 'quiz-card');
  const best = loadBest();
  practiceBox.append(
    el('h2', '', 'PRACTICE'),
    el('p', '', `Puzzles until you lose ${LOSSES}.${best ? ` Best score: ${best}.` : ''}`),
  );
  if (poolFiles.length) practiceBox.append(button('PRACTISE', () => void start('practice')));
  else practiceBox.append(el('p', 'quiz-note', 'No practice puzzles yet.'));
  parts.push(
    todayBox,
    practiceBox,
    el('p', 'quiz-keys', `Type a letter or tap it. ${MISSES} wrong letters and the signal's gone. ? shows a clue.`),
  );
  root.replaceChildren(...parts);
}

function keyboard(g: Game): HTMLElement {
  const round = g.round!;
  const done = finished(round);
  const board = el('div', 'hm-keys');
  board.setAttribute('role', 'group');
  board.setAttribute('aria-label', 'Letters');
  for (const row of ROWS) {
    const line = el('div', 'hm-row');
    for (const l of row) {
      const tried = round.tried.includes(l);
      const found = tried && hit(round, l);
      const k = button(l, () => play(l), `hm-key${tried ? (found ? ' right' : ' wrong') : ''}`);
      k.disabled = tried || done;
      k.setAttribute('aria-label', tried ? `${l}, ${found ? 'right' : 'wrong'}` : l);
      line.append(k);
    }
    board.append(line);
  }
  return board;
}

function drawPuzzle(g: Game): void {
  const r = g.round!;
  const p = r.puzzle;
  const done = finished(r);
  const status = el('div', 'quiz-status');
  const count = g.mode === 'today' ? `${g.at + 1}/${g.puzzles.length}` : `${solvedCount(g)} FOUND`;
  const lostLine = g.mode === 'practice' ? ` · ${LOSSES - losses(g)} TO LOSE` : '';
  status.append(
    el('span', 'q-count', `${count}${lostLine}`),
    el('span', 'hm-left', `${MISSES - r.misses} WRONG LEFT`),
    el('span', 'q-score', `SCORE ${g.score}`),
  );

  const word = el('p', 'hm-answer');
  word.setAttribute('aria-label', done ? p.answer : `${KIND_NAMES[p.kind]}: ${describe(g)}`);
  for (const c of shownAnswer(r, done)) {
    if (c.ch === ' ') word.append(el('span', 'hm-gap'));
    else word.append(el('span', c.shown ? 'hm-ch' : 'hm-ch hidden', c.shown ? c.ch : ''));
  }

  const parts: HTMLElement[] = [status, el('h2', 'hm-kind', KIND_NAMES[p.kind]), picture(r.misses), word];
  if (r.clued && p.clue) parts.push(el('p', 'hint', `CLUE: ${p.clue}`));
  if (!done) {
    parts.push(keyboard(g));
    const foot = el('div', 'quiz-foot');
    if (p.clue && !r.clued) foot.append(button('CLUE', doClue, 'quiz-button reveal'));
    foot.append(el('span', 'q-worth', `For ${worth(r)} points`));
    parts.push(foot);
  } else {
    const ok = solved(r);
    const said = el('div', `verdict ${ok ? 'right' : 'wrong'}`);
    said.append(el('p', 'verdict-line', ok ? `FOUND IT! ${points(r)} POINTS` : `NO SIGNAL. It was ${p.answer}.`));
    if (p.link) {
      const a = el('a', 'title-link', 'More in the catalogue');
      a.href = p.link;
      said.append(a);
    }
    said.append(button(lastOne(g) ? 'YOUR SCORE ▶' : 'NEXT ▶', () => void advance(), 'quiz-button go'));
    parts.push(said);
  }
  root.replaceChildren(...parts);
}

/** The answer read out as it stands: "R, blank, D, …" is too much; say the letters found and how many are left. */
function describe(g: Game): string {
  const r = g.round!;
  const chars = shownAnswer(r);
  const left = chars.filter((c) => !c.shown).length;
  return `${chars.map((c) => (c.ch === ' ' ? ' ' : c.shown ? c.ch : '_')).join('')}, ${left} letters to find`;
}

function drawOver(g: Game): void {
  const found = solvedCount(g);
  const parts: HTMLElement[] = [el('h1', 'quiz-title', g.mode === 'today' ? "THAT'S THE LOT" : 'NO SIGNAL')];
  if (g.mode === 'today' && today) {
    parts.push(el('p', 'quiz-score', `You scored ${g.score}: ${found} of ${today.puzzles.length} found.`));
    const line = resultLine(today.day, found, today.puzzles.length, g.score);
    parts.push(el('p', 'result-line', line), copyButton(line), el('p', 'quiz-note', 'New puzzles at midnight.'));
  } else {
    parts.push(el('p', 'quiz-score', `You scored ${g.score}: ${found} found.`));
    const best = saveBest(g.score);
    parts.push(el('p', 'quiz-note', g.score >= best && g.score > 0 ? 'A new best!' : `Best score: ${best}.`));
    parts.push(button('PLAY AGAIN', () => void start('practice'), 'quiz-button go'));
  }
  parts.push(button('BACK TO NO SIGNAL', toMenu));
  root.replaceChildren(...parts);
}

function draw(): void {
  if (!game) drawMenu();
  else if (game.over || !game.round) drawOver(game);
  else drawPuzzle(game);
  root.querySelector<HTMLElement>('.quiz-button.go')?.focus({ preventScroll: true });
}

// ---------- playing ----------

function saveGo(g: Game): void {
  if (g.mode === 'today' && today) saveToday({ day: today.day, score: g.score, outcomes: g.outcomes });
}

async function start(mode: 'today' | 'practice'): Promise<void> {
  showingAnswers = false;
  if (mode === 'today') {
    if (!today || loadToday(today.day)) return;
    game = newGame('today', today.puzzles);
    const first = today.puzzles[0];
    // (saved as it starts, the first puzzle counted lost until it's played: one go a day, as Quickfire)
    if (first) saveToday({ day: today.day, score: 0, outcomes: [{ id: first.id, solved: false, points: 0 }] });
  } else {
    if (!pool.length) await loadPoolFile();
    const p = await practicePuzzle([]);
    game = newGame('practice', p ? [p] : []);
    if (p) addSeen(p.id);
  }
  draw();
}

function play(letter: string): void {
  if (!game || game.over) return;
  const before = game;
  game = guess(game, letter);
  if (game === before) return;
  // Today's go is saved from the first guess, with the puzzle in hand counted lost if it's left (one go a day)
  if (game.mode === 'today' && today) {
    const r = game.round!;
    const pending = finished(r) ? [] : [{ id: r.puzzle.id, solved: false, points: 0 }];
    saveToday({ day: today.day, score: game.score, outcomes: [...game.outcomes, ...pending] });
  }
  draw();
}

function doClue(): void {
  if (!game) return;
  game = clue(game);
  draw();
}

async function advance(): Promise<void> {
  if (!game?.round || !finished(game.round) || moving) return;
  moving = true;
  try {
    let more: Puzzle[] = [];
    if (game.mode === 'practice' && !lastOne(game)) {
      const p = await practicePuzzle(game.puzzles);
      if (p) {
        more = [p];
        addSeen(p.id);
      }
    }
    game = next(game, more);
    saveGo(game);
  } finally {
    moving = false;
  }
  draw();
}

function toMenu(): void {
  game = null;
  draw();
}

document.addEventListener('keydown', (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey || typingPage()) return;
  const target = e.target as HTMLElement;
  if (target.matches?.('input, textarea, select')) return;
  const playing = game && !game.over && game.round;
  if (playing && !finished(game!.round!)) {
    if (/^[a-z]$/i.test(e.key)) {
      e.preventDefault();
      play(e.key.toUpperCase());
    } else if (e.key === '?') {
      e.preventDefault();
      doClue();
    }
  } else if (playing && e.key === 'Enter') {
    e.preventDefault();
    void advance();
  }
  if (e.key === 'Escape' && game?.mode === 'practice') toMenu();
});

// ---------- start ----------

startClock();
headerMenu();
void (async () => {
  const [d, index] = await Promise.all([
    getJson<{ days: PuzzleDay[] }>('hangman_days.json'),
    getJson<{ files: string[] }>('hangman_pool.json'),
  ]);
  today = dayAt(d?.days ?? [], Date.now());
  poolFiles = index?.files ?? [];
  draw();
})();
