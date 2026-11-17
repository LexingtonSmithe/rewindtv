// Quickfire (P501, teletext-games R2-R4, design 6): today's quiz and practice, drawn from what `quiz` writes to
// public/games/. The rules are in game.ts; this draws them and takes the keys and clicks.
import '../../styles/base.css';
import '../../styles/games.css';
import { el, headerMenu, startClock } from '../../lib/dom';
import { typingPage } from '../../lib/teletext';
import {
  type Day,
  type Game,
  type Question,
  answer,
  current,
  dayAt,
  newGame,
  next,
  nextPractice,
  resultLine,
  reveal,
  ukDate,
  worth,
} from './game';
import { addSeen, loadBest, loadSeen, loadToday, saveBest, saveToday } from './store';

const KEYS = ['red', 'green', 'yellow', 'blue'] as const;
const LETTERS = ['A', 'B', 'C', 'D'] as const;

const root = document.getElementById('quiz')!;
let days: Day[] = [];
let today: Day | null = null;
let poolFiles: string[] = [];
let poolAt = -1;
let pool: Question[] = [];
let game: Game | null = null;
let showingAnswers = false;
let moving = false; // (an advance waiting for a pool file: a second key mustn't advance twice)

async function getJson<T>(file: string): Promise<T | null> {
  try {
    const r = await fetch(`games/${file}`, { cache: 'no-cache' });
    return r.ok ? ((await r.json()) as T) : null;
  } catch {
    return null;
  }
}

// ---------- practice's questions, a pool file at a time ----------

async function loadPoolFile(): Promise<boolean> {
  if (!poolFiles.length) return false;
  poolAt = poolAt < 0 ? Math.floor(Math.random() * poolFiles.length) : (poolAt + 1) % poolFiles.length;
  const file = poolFiles[poolAt];
  const qs = file ? await getJson<Question[]>(file) : null;
  if (!qs?.length) return false;
  pool = qs;
  return true;
}

async function practiceQuestion(asked: Question[]): Promise<Question | null> {
  for (let tries = 0; tries <= poolFiles.length; tries++) {
    const q = nextPractice(pool, loadSeen(), asked);
    if (q) return q;
    if (!(await loadPoolFile())) break;
  }
  // Everything seen lately: anything not asked in this game will do
  return nextPractice(pool, [], asked);
}

// ---------- drawing ----------

function button(text: string, onClick: () => void, className = 'quiz-button'): HTMLButtonElement {
  const b = el('button', className, text);
  b.type = 'button';
  b.addEventListener('click', onClick);
  return b;
}

function lives(n: number): HTMLElement {
  const box = el('span', 'lives');
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', `${n} ${n === 1 ? 'life' : 'lives'} left`);
  for (let i = 0; i < 3; i++) box.append(el('span', i < n ? 'life' : 'life lost'));
  return box;
}

function copyButton(line: string): HTMLButtonElement {
  const b = button('COPY RESULT', () => {
    const done = () => (b.textContent = 'COPIED');
    navigator.clipboard?.writeText(line).then(done, () => (b.textContent = 'SELECT AND COPY ABOVE'));
  });
  return b;
}

function drawMenu(): void {
  const parts: HTMLElement[] = [el('h1', 'quiz-title', 'QUICKFIRE')];
  const todayBox = el('div', 'quiz-card');
  if (!today) {
    todayBox.append(el('h2', '', "TODAY'S QUIZ"), el('p', '', 'No quiz today. Try some practice.'));
  } else {
    const go = loadToday(today.day);
    todayBox.append(el('h2', '', `TODAY'S QUIZ · ${ukDate(today.day)}`));
    if (go) {
      const asked = go.picks.length;
      const line = resultLine(today.day, go.right, asked, go.lives);
      todayBox.append(
        el('p', 'quiz-score', `You scored ${go.score}: ${go.right} right of ${asked}.`),
        el('p', 'result-line', line),
        copyButton(line),
        button(showingAnswers ? 'HIDE YOUR ANSWERS' : 'YOUR ANSWERS', () => {
          showingAnswers = !showingAnswers;
          draw();
        }),
        el('p', 'quiz-note', 'New quiz at midnight.'),
      );
      if (showingAnswers) todayBox.append(answersList(today.questions, go.picks));
    } else {
      todayBox.append(
        el('p', '', `Ten questions, three lives. One go a day.`),
        button('PLAY TODAY’S QUIZ', () => void start('today'), 'quiz-button go'),
      );
    }
  }
  const practiceBox = el('div', 'quiz-card');
  const best = loadBest();
  practiceBox.append(
    el('h2', '', 'PRACTICE'),
    el(
      'p',
      '',
      best ? `Questions until your lives run out. Best score: ${best}.` : 'Questions until your lives run out.',
    ),
  );
  if (poolFiles.length) practiceBox.append(button('PRACTISE', () => void start('practice')));
  else practiceBox.append(el('p', 'quiz-note', 'No practice questions yet.'));
  parts.push(
    todayBox,
    practiceBox,
    el('p', 'quiz-keys', 'Answer with the colour keys, A to D, or a tap. R reveals a hint.'),
  );
  root.replaceChildren(...parts);
}

function answersList(questions: Question[], picks: number[]): HTMLElement {
  const list = el('ol', 'quiz-answers');
  questions.slice(0, picks.length).forEach((q, i) => {
    const pick = picks[i] ?? -1;
    const ok = pick === q.right;
    const li = el('li', ok ? 'right' : 'wrong');
    li.append(el('span', 'a-q', q.text), el('span', 'a-mine', `${ok ? '✓' : '✗'} ${q.answers[pick] ?? '-'}`));
    if (!ok) li.append(el('span', 'a-right', `It was ${q.answers[q.right] ?? ''}`));
    list.append(li);
  });
  return list;
}

function drawQuestion(g: Game): void {
  const q = current(g);
  if (!q) return;
  const status = el('div', 'quiz-status');
  const count = g.mode === 'today' ? `Q${g.at + 1}/${g.questions.length}` : `Q${g.at + 1}`;
  status.append(el('span', 'q-count', count), lives(g.lives), el('span', 'q-score', `SCORE ${g.score}`));

  const answered = g.picked !== null;
  const answers = el('div', 'quiz-options');
  q.answers.forEach((text, i) => {
    const b = button('', () => pick(i), `option key-${KEYS[i]}`);
    b.append(el('span', 'letter', LETTERS[i]), el('span', 'option-text', text));
    b.setAttribute('aria-label', `${LETTERS[i]}: ${text}`);
    if (answered) {
      b.disabled = true;
      if (i === q.right) b.classList.add('right');
      else if (i === g.picked) b.classList.add('wrong');
    }
    answers.append(b);
  });

  const parts: HTMLElement[] = [status, el('h2', 'q-text', q.text)];
  if (g.revealed && q.hint) parts.push(el('p', 'hint', `HINT: ${q.hint}`));
  parts.push(answers);
  if (!answered) {
    const foot = el('div', 'quiz-foot');
    if (q.hint && !g.revealed) foot.append(button('REVEAL', doReveal, 'quiz-button reveal'));
    foot.append(el('span', 'q-worth', `For ${worth(g)} points`));
    parts.push(foot);
  } else {
    const ok = g.picked === q.right;
    const said = el('div', `verdict ${ok ? 'right' : 'wrong'}`);
    said.append(
      el('p', 'verdict-line', ok ? 'RIGHT!' : `WRONG. It was ${LETTERS[q.right]}: ${q.answers[q.right] ?? ''}`),
    );
    if (q.explanation) said.append(el('p', 'explanation', q.explanation));
    if (q.link) {
      const a = el('a', 'title-link', 'More in the catalogue');
      a.href = q.link;
      said.append(a);
    }
    const last = g.lives <= 0 || (g.mode === 'today' && g.at + 1 >= g.questions.length);
    said.append(button(last ? 'YOUR SCORE ▶' : 'NEXT ▶', () => void advance(), 'quiz-button go'));
    parts.push(said);
  }
  root.replaceChildren(...parts);
}

function drawOver(g: Game): void {
  const parts: HTMLElement[] = [el('h1', 'quiz-title', g.lives <= 0 ? 'GAME OVER' : "THAT'S THE LOT")];
  const asked = g.picks.length;
  parts.push(el('p', 'quiz-score', `You scored ${g.score}: ${g.right} right of ${asked}.`));
  if (g.mode === 'today' && today) {
    const line = resultLine(today.day, g.right, asked, g.lives);
    parts.push(el('p', 'result-line', line), copyButton(line), el('p', 'quiz-note', 'New quiz at midnight.'));
  } else {
    const best = saveBest(g.score);
    parts.push(el('p', 'quiz-note', g.score >= best && g.score > 0 ? 'A new best!' : `Best score: ${best}.`));
    parts.push(button('PLAY AGAIN', () => void start('practice'), 'quiz-button go'));
  }
  parts.push(button('BACK TO QUICKFIRE', toMenu));
  root.replaceChildren(...parts);
}

function draw(): void {
  if (!game) drawMenu();
  else if (game.over) drawOver(game);
  else drawQuestion(game);
  // The main button takes the keyboard (Enter); while a question is asked the keys answer it, so nothing is focused
  // there that Enter would pick by mistake
  root.querySelector<HTMLElement>('.quiz-button.go')?.focus({ preventScroll: true });
}

// ---------- playing ----------

async function start(mode: 'today' | 'practice'): Promise<void> {
  showingAnswers = false;
  if (mode === 'today') {
    if (!today || loadToday(today.day)) return;
    game = newGame('today', today.questions);
    saveToday({ day: today.day, score: 0, lives: game.lives, right: 0, picks: [] });
  } else {
    if (!pool.length) await loadPoolFile();
    const q = await practiceQuestion([]);
    game = newGame('practice', q ? [q] : []);
    if (q) addSeen(q.id);
  }
  draw();
}

function pick(i: number): void {
  if (!game || game.over) return;
  const before = game;
  game = answer(game, i);
  if (game === before) return;
  if (game.mode === 'today' && today)
    saveToday({ day: today.day, score: game.score, lives: game.lives, right: game.right, picks: game.picks });
  draw();
}

function doReveal(): void {
  if (!game) return;
  game = reveal(game);
  draw();
}

async function advance(): Promise<void> {
  if (!game || game.picked === null || moving) return;
  moving = true;
  try {
    let more: Question[] = [];
    if (game.mode === 'practice' && game.lives > 0) {
      const q = await practiceQuestion(game.questions);
      if (q) {
        more = [q];
        addSeen(q.id);
      }
    }
    game = next(game, more);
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
  const key = e.key.toLowerCase();
  const letter = LETTERS.findIndex((l) => l.toLowerCase() === key);
  if (game && !game.over && game.picked === null) {
    if (letter >= 0) {
      e.preventDefault();
      pick(letter);
    } else if (key === 'r') {
      e.preventDefault();
      doReveal();
    }
  } else if (game && !game.over && game.picked !== null && (key === 'enter' || letter >= 0)) {
    e.preventDefault();
    void advance();
  }
  if (key === 'escape' && game?.mode === 'practice') toMenu();
});

// ---------- start ----------

startClock();
headerMenu();
void (async () => {
  const [d, index] = await Promise.all([
    getJson<{ days: Day[] }>('quiz_days.json'),
    getJson<{ files: string[] }>('quiz_pool.json'),
  ]);
  days = d?.days ?? [];
  today = dayAt(days, Date.now());
  poolFiles = index?.files ?? [];
  draw();
})();
