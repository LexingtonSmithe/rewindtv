// Teletext: press T (or TEXT) for pages over the picture, played with the remote's four coloured
// "fastext" keys. Keyboard 1-4 = red, green, yellow, blue; the bar at the bottom is clickable too.
import { byId } from '../lib/dom';
import { fmtDay } from '../lib/format';

type Key = [label: string, action: (() => void) | null];
interface Page {
  num: number;
  render(): string;
  keys(): Key[];
}

const COLOURS = ['red', 'green', 'yellow', 'blue'] as const;

// One wrong answer and the run is over. [question, right answer, three wrong ones]
const QUESTIONS: [string, string, string, string, string][] = [
  ['Which Teletubby is purple?', 'Tinky Winky', 'Dipsy', 'Laa-Laa', 'Po'],
  ["What is the name of the Teletubbies' vacuum cleaner?", 'Noo-Noo', 'Hoo-Hoo', 'Doo-Doo', 'Zoo-Zoo'],
  ['Which band had a 1996 number one with "Wannabe"?', 'Spice Girls', 'All Saints', 'Eternal', 'B*Witched'],
  ['Which Spice Girl was known as Baby Spice?', 'Emma Bunton', 'Geri Halliwell', 'Melanie Chisholm', 'Victoria Adams'],
  ['Before Ant & Dec, the pair recorded as...', 'PJ & Duncan', 'Ant & Dec Inc.', 'The Grove Boys', 'Bros'],
  ['Which soap opera is set in Walford?', 'EastEnders', 'Brookside', 'Emmerdale', 'Coronation Street'],
  ['Coronation Street is set in which fictional town?', 'Weatherfield', 'Walford', 'Erinsborough', 'Summer Bay'],
  ['Brookside was set in which city?', 'Liverpool', 'Manchester', 'Leeds', 'Newcastle'],
  ['Neighbours is set in which fictional suburb?', 'Erinsborough', 'Summer Bay', 'Weatherfield', 'Ramsay Hill'],
  ['Mr Blobby first appeared on which show?', "Noel's House Party", 'Live & Kicking', 'Going Live!', 'Gladiators'],
  ['Wolf, Jet and Lightning starred in which show?', 'Gladiators', 'Knightmare', 'Fort Boyard', 'The Crystal Maze'],
  ["Which children's show featured Zippy, George and Bungle?", 'Rainbow', 'Playdays', 'Button Moon', 'Tots TV'],
  ['In Fireman Sam, what is the village called?', 'Pontypandy', 'Greendale', 'Trumpton', 'Camberwick Green'],
  ["What colour is Postman Pat's cat, Jess?", 'Black and white', 'Ginger', 'Grey', 'Tabby'],
  ['Who presented Bullseye?', 'Jim Bowen', 'Bob Holness', 'Roy Walker', 'Bruce Forsyth'],
  ['Who presented Catchphrase from 1986?', 'Roy Walker', 'Jim Bowen', 'Les Dennis', 'Bob Monkhouse'],
  [
    'Students picked letters from hexagons on which quiz?',
    'Blockbusters',
    'Catchphrase',
    'Countdown',
    'Going for Gold',
  ],
  [
    'Who first hosted Who Wants to Be a Millionaire? in the UK?',
    'Chris Tarrant',
    'Chris Evans',
    "Des O'Connor",
    'Jonathan Ross',
  ],
  ['Who won the first series of Pop Idol in 2002?', 'Will Young', 'Gareth Gates', 'Darius', 'Michelle McManus'],
  ['Who sang "Things Can Only Get Better" in 1994?', 'D:Ream', 'Take That', 'M People', 'Pulp'],
  ['Which band fought Oasis for number one in August 1995?', 'Blur', 'Pulp', 'Suede', 'Supergrass'],
  ["What was the UK's best-selling single of 1997?", 'Candle in the Wind 1997', 'Barbie Girl', 'Tubthumping', 'MMMBop'],
  ['In Only Fools and Horses, David Jason played...', 'Del Boy', 'Rodney', 'Trigger', 'Boycie'],
  ["In Red Dwarf, what is the ship's computer called?", 'Holly', 'Kryten', 'Talkie', 'Hal'],
  ['In The Wrong Trousers, the villainous penguin is...', 'Feathers McGraw', 'Pingu', 'Penny Penguin', 'Mr Waddles'],
  ['What does Wallace love to eat?', 'Cheese', 'Jam', 'Sardines', 'Pork pies'],
  ['What does Eric eat to become Bananaman?', 'A banana', 'An apple', 'A carrot', 'A sandwich'],
  ['Which city hosted the 2002 Commonwealth Games?', 'Manchester', 'Glasgow', 'Birmingham', 'Edinburgh'],
  ['Which country won Euro 96?', 'Germany', 'England', 'Czech Republic', 'France'],
  ['In which year did the Channel Tunnel open?', '1994', '1990', '1997', '2000'],
  ['Which company made the Tamagotchi?', 'Bandai', 'Nintendo', 'Sega', 'Hasbro'],
  ["What was Sony's first games console called?", 'PlayStation', 'Mega Drive', 'Dreamcast', 'Saturn'],
  ['Who presented SM:TV Live with Ant & Dec?', 'Cat Deeley', 'Zoe Ball', 'Davina McCall', 'Denise van Outen'],
];

const RANKS = ['A', '2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K'];
const SUITS: [string, string][] = [
  ['&hearts;', 'red'],
  ['&diams;', 'red'],
  ['&clubs;', 'white'],
  ['&spades;', 'white'],
];
interface Card {
  rank: number;
  suit: number;
}

function shuffle<T>(a: T[]): T[] {
  for (let i = a.length - 1; i > 0; i--) {
    const j = (Math.random() * (i + 1)) | 0;
    [a[i], a[j]] = [a[j]!, a[i]!];
  }
  return a;
}
const esc = (s: string) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]!);
const deal = (): Card => ({ rank: (Math.random() * 13) | 0, suit: (Math.random() * 4) | 0 });

export class Teletext {
  private readonly screen = byId('ttx');
  private readonly button = byId('textBtn');
  private page: Page | null = null;
  private quiz = {
    order: [] as typeof QUESTIONS,
    n: 0,
    score: 0,
    state: 'ask' as 'ask' | 'right' | 'wrong',
    picked: -1,
    q: '',
    right: '',
    options: [] as string[],
  };
  private hol = { card: deal(), prev: null as Card | null, streak: 0, best: 0, state: 'guess' as 'guess' | 'bust' };

  private readonly pages = {
    index: {
      num: 100,
      render: () => `<div class="row dh c-yellow bg-blue"> TEXT INDEX</div>
        <div class="row c-white">Pick a page with the coloured keys</div>
        <div class="row"></div>
        <div class="row"><span class="c-red">Quiz Time</span><span class="dots"></span><span class="c-white">150</span></div>
        <div class="row"><span class="c-green">Higher or Lower</span><span class="dots"></span><span class="c-white">160</span></div>
        <div class="row"></div>
        <div class="row c-cyan">Press T or blue to go back to the programme</div>`,
      keys: (): Key[] => [
        ['Quiz', () => (this.newQuiz(), this.show(this.pages.quiz))],
        ['Cards', () => (this.newHol(), this.show(this.pages.cards))],
        ['', null],
        ['TV', () => this.close()],
      ],
    },
    quiz: { num: 150, render: () => this.renderQuiz(), keys: () => this.quizKeys() },
    cards: { num: 160, render: () => this.renderCards(), keys: () => this.cardKeys() },
  } satisfies Record<string, Page>;

  constructor(private readonly channelName: () => string) {
    this.screen.addEventListener('click', (e) => {
      const b = (e.target as HTMLElement).closest<HTMLElement>('.fx');
      if (b) {
        e.stopPropagation();
        this.press(+b.dataset.k!);
      }
    });
    this.button.addEventListener('click', () => this.toggle());
    setInterval(() => {
      const c = this.screen.querySelector('.ttclock');
      if (c) c.textContent = new Date().toLocaleTimeString('en-GB');
    }, 1000);
  }

  get open(): boolean {
    return !!this.page;
  }

  toggle(): void {
    if (this.page) this.close();
    else this.show(this.pages.index);
  }

  /** Returns true when teletext used the key, so the TV's own shortcuts don't also fire. */
  key(k: string): boolean {
    if (k === 't') {
      this.toggle();
      return true;
    }
    if (!this.page) return false;
    if (['1', '2', '3', '4'].includes(k)) {
      this.press(+k - 1);
      return true;
    }
    if (k === 'escape') {
      this.close();
      return true;
    }
    return false;
  }

  private show(p: Page): void {
    this.page = p;
    const now = new Date();
    const fastext = p
      .keys()
      .map(
        ([label], i) =>
          `<button class="fx c-${COLOURS[i]}" data-k="${i}"${label ? '' : ' disabled'}>${esc(label)}</button>`,
      )
      .join('');
    this.screen.innerHTML = `<div class="row hdr"><span>P${p.num}</span><span class="c-yellow">${esc(this.channelName())} Text</span>
        <span class="c-white">${fmtDay(now)}</span><span class="c-yellow ttclock">${now.toLocaleTimeString('en-GB')}</span></div>
      <div class="body">${p.render()}</div><div class="fastext">${fastext}</div>`;
    this.screen.hidden = false;
    this.button.setAttribute('aria-pressed', 'true');
  }

  private close(): void {
    this.screen.hidden = true;
    this.page = null;
    this.button.setAttribute('aria-pressed', 'false');
  }

  private press(i: number): void {
    this.page?.keys()[i]?.[1]?.();
  }

  private newQuiz(): void {
    Object.assign(this.quiz, { order: shuffle([...QUESTIONS]), n: 0, score: 0, picked: -1 });
    this.dealQuestion();
  }

  private dealQuestion(): void {
    const q = this.quiz;
    const [question, right, ...wrong] = q.order[q.n % q.order.length]!;
    Object.assign(q, { q: question, right, options: shuffle([right, ...wrong]), state: 'ask' });
  }

  private answer(i: number): void {
    const q = this.quiz;
    if (q.state !== 'ask') return;
    q.picked = i;
    q.state = q.options[i] === q.right ? 'right' : 'wrong';
    if (q.state === 'right') q.score++;
    this.show(this.pages.quiz);
  }

  private quizNext(): void {
    if (this.quiz.state === 'right') {
      this.quiz.n++;
      this.dealQuestion();
    } else if (this.quiz.state === 'wrong') this.newQuiz();
    this.show(this.pages.quiz);
  }

  private newHol(): void {
    this.hol = { card: deal(), prev: null, streak: 0, best: this.hol.best, state: 'guess' };
  }

  private guess(higher: boolean): void {
    const h = this.hol;
    if (h.state !== 'guess') return;
    const next = deal();
    const ok = next.rank === h.card.rank || (higher ? next.rank > h.card.rank : next.rank < h.card.rank);
    h.prev = h.card;
    h.card = next;
    if (ok) {
      h.streak++;
      h.best = Math.max(h.best, h.streak);
    } else h.state = 'bust';
    this.show(this.pages.cards);
  }

  // ---------- Quiz (P150) ----------

  private renderQuiz(): string {
    const q = this.quiz;
    const head = `<div class="row dh c-yellow bg-blue"> QUIZ TIME</div>
      <div class="row c-cyan">Question ${q.n + 1}${q.score ? `   <span class="c-green">Score ${q.score}</span>` : ''}</div>
      <div class="row c-white q">${esc(q.q)}</div>`;
    const opts = q.options
      .map((o, i) => {
        const mark =
          q.state === 'ask'
            ? ''
            : o === q.right
              ? ' <span class="c-green">&lt;&lt; RIGHT</span>'
              : i === q.picked
                ? ' <span class="c-red">&lt;&lt; WRONG</span>'
                : '';
        return `<div class="row"><span class="key bg-${COLOURS[i]}"></span> <span class="c-${COLOURS[i]}">${esc(o)}</span>${mark}</div>`;
      })
      .join('');
    const foot =
      q.state === 'ask'
        ? '<div class="row c-cyan">Press a coloured key to answer</div>'
        : q.state === 'right'
          ? '<div class="row c-green flash">CORRECT! Press blue for the next question</div>'
          : `<div class="row c-red">GAME OVER. You scored ${q.score}. Press blue to play again</div>`;
    return head + opts + foot;
  }

  private quizKeys(): Key[] {
    if (this.quiz.state === 'ask')
      return this.quiz.options.map((_, i) => [
        COLOURS[i]![0]!.toUpperCase() + COLOURS[i]!.slice(1),
        () => this.answer(i),
      ]);
    return [
      ['Index', () => this.show(this.pages.index)],
      ['', null],
      ['', null],
      [this.quiz.state === 'right' ? 'Next' : 'Again', () => this.quizNext()],
    ];
  }

  // ---------- Higher or Lower (P160) ----------

  private renderCards(): string {
    const h = this.hol;
    const card = (c: Card, small = false) => {
      const [sym, col] = SUITS[c.suit]!;
      return `<span class="card${small ? ' small' : ''} c-${col}">${RANKS[c.rank]}${sym}</span>`;
    };
    return `<div class="row dh c-yellow bg-blue"> HIGHER OR LOWER</div>
      <div class="row c-cyan">Streak ${h.streak}   <span class="c-green">Best ${h.best}</span></div>
      <div class="row cards">${h.prev ? card(h.prev, true) + '<span class="c-white">&nbsp;&rarr;&nbsp;</span>' : ''}${card(h.card)}</div>
      ${
        h.state === 'guess'
          ? '<div class="row c-white">Will the next card be higher or lower?</div><div class="row c-cyan">Aces are low. The same card keeps you going.</div>'
          : `<div class="row c-red">BUST! Your streak was ${h.streak}.</div><div class="row c-cyan">Press blue to deal again</div>`
      }`;
  }

  private cardKeys(): Key[] {
    if (this.hol.state === 'guess')
      return [
        ['Lower', () => this.guess(false)],
        ['Higher', () => this.guess(true)],
        ['Index', () => this.show(this.pages.index)],
        ['', null],
      ];
    return [
      ['Index', () => this.show(this.pages.index)],
      ['', null],
      ['', null],
      ['Deal', () => (this.newHol(), this.show(this.pages.cards))],
    ];
  }
}
