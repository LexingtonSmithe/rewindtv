// Rewind Video's VCR (rewind-video R3, R4): the rented tape, played at the viewer's own pace. The tape keeps its
// place; Eject takes it back to the shop, asking first to be kind and rewind it.
import '../styles/base.css';
import '../styles/tv.css';
import '../styles/vhs.css';
import { byId, headerMenu, startClock } from '../lib/dom';
import { panelView } from '../lib/panel';
import { type Rentals, collectOverdue, load, returnTape, save, setPosition } from '../lib/rental';
import { VHS_CHANNEL, VHS_PROFILE } from '../lib/reports';
import { type Piece, type Tape, fmtCounter } from '../lib/tape';
import { loadPreroll, loadWeeks } from '../lib/vhsData';
import { ReportButton } from '../tv/report';
import { PlayerSize } from '../tv/size';
import { Volume, levellingGain } from '../tv/volume';
import { type DeckState, Deck } from './deck';
import { DeckSounds } from './sounds';
import { BIG_JUMP, PIECE_LABEL, SMALL_JUMP } from './vcr';

const SAVE_EVERY = 5000;
const STATE_TEXT: Record<DeckState, string> = {
  stopped: 'STOP',
  playing: 'PLAY ▶',
  paused: 'PAUSE ❚❚',
  scanning: '',
  rewinding: '',
  ended: 'STOP',
  ejected: 'EJECT',
};

startClock();
headerMenu();

const volume = new Volume();
const report = new ReportButton();
const sounds = new DeckSounds();
const size = new PlayerSize();

// Standard, large and full screen, as on the TV: its size control wires up the buttons (Escape leaves full screen)
byId('volUp').addEventListener('click', () => volume.step(1));
byId('volDown').addEventListener('click', () => volume.step(-1));
sounds.level = volume.level;
sounds.muted = volume.muted;
let rentals: Rentals = load();

/** No tape in the VCR: nothing on the deck works. */
function empty(): void {
  byId('insert').hidden = true;
  byId('noTape').hidden = false;
  document.querySelectorAll<HTMLButtonElement>('#deckButtons button').forEach((b) => {
    b.disabled = true;
  });
  byId('returnHint').textContent = 'No tape out';
}

/** A tape out since before this week's shelves has been collected (open question 2): the shop tells the viewer. */
async function start(): Promise<void> {
  const tape: Tape | null = rentals.out;
  if (!tape) return empty();
  const weeks = await loadWeeks();
  const collected = weeks ? collectOverdue(rentals, weeks, Date.now()) : rentals;
  if (collected !== rentals) {
    save((rentals = collected));
    return location.replace('video.html');
  }
  void play(tape);
}

void start();

/** Keeps the tape's place in storage (R4.1). */
function keep(deck: Deck): void {
  rentals = setPosition(rentals, deck.position);
  save(rentals);
}

/** The box panel (R3.6): the film from its box, or what else is on the tape. */
function describe(t: Tape, piece: Piece): void {
  byId('pieceTag').textContent = PIECE_LABEL[piece.kind];
  const box = t.box;
  const film = piece.kind === 'film';
  const set = (id: string, text: string) => (byId(id).textContent = text);
  if (film && box?.info) {
    const v = panelView(box.info);
    set('nowTitle', v.show);
    set('nowSum', v.description);
    set('nowAired', v.aired);
    set('nowRating', v.rating && `Rated ${v.rating}`);
    set('nowTags', v.tags.join(' · '));
    set('nowEstimateNote', v.estimateNote);
    byId('nowEstimateNote').hidden = !v.estimateNote;
    byId<HTMLAnchorElement>('showLink').href = v.showLink || '#';
    byId('aboutShow').hidden = !v.showLink;
  } else {
    set('nowTitle', piece.text ?? box?.name ?? '');
    set('nowSum', piece.kind === 'card' ? '' : `On your tape of ${box?.name ?? 'the film'}.`);
    for (const id of ['nowAired', 'nowRating', 'nowTags', 'nowEstimateNote']) set(id, '');
    byId('nowEstimateNote').hidden = true;
    byId('aboutShow').hidden = true;
  }
  byId('nowKind').hidden = !film;
  set('nowEp', '');
  set('nowMeta', box ? `${box.name}${box.year ? ` (${box.year})` : ''}` : '');
  byId('aboutTape').hidden = !piece.id;
  if (piece.id) byId<HTMLAnchorElement>('tapeLink').href = `https://archive.org/details/${piece.id}`;
}

async function play(t: Tape): Promise<void> {
  const pool = await loadPreroll();
  const target = pool?.loudness_target ?? null;
  const deck = new Deck(t);
  const osd = byId('deckOsd');
  let osdTimer: number | undefined;

  deck.volumeFor = (piece) => volume.level * levellingGain(piece.lufs, target);
  deck.muted = volume.muted;
  volume.onChange = () => {
    deck.muted = volume.muted;
    deck.updateVolume();
    sounds.level = volume.level;
    sounds.muted = volume.muted;
  };
  deck.onPiece = (piece) => {
    describe(t, piece);
    report.update(
      piece.id && piece.file
        ? {
            id: piece.id,
            file: piece.file,
            profile: VHS_PROFILE,
            channel: VHS_CHANNEL,
            timestamp: () => Math.max(0, deck.position - piece.start),
          }
        : null,
    );
  };
  deck.onState = (state) => {
    const playing = state === 'playing';
    const ejected = state === 'ejected';
    byId('playSym').textContent = playing ? '❚❚' : '▶';
    byId('playWord').textContent = playing ? 'Pause' : 'Play';
    byId('playPause').setAttribute('aria-label', playing ? 'Pause' : 'Play');
    // Ejected: the tape is out, so nothing on the deck works but putting it back in; the shop will take it now
    for (const id of ['back5', 'back30', 'playPause', 'fwd30', 'fwd5', 'rewindAll'])
      byId<HTMLButtonElement>(id).disabled = ejected;
    byId('ejectSym').textContent = ejected ? '▲' : '⏏︎';
    byId('ejectWord').textContent = ejected ? 'Insert' : 'Eject';
    byId('eject').setAttribute('aria-label', ejected ? 'Put the tape back in' : 'Eject');
    byId<HTMLButtonElement>('returnBtn').disabled = !ejected;
    byId('returnHint').textContent = ejected
      ? deck.position > 0
        ? 'Not rewound: it keeps your place'
        : 'Rewound. Thank you!'
      : 'Eject the tape first';
    osd.textContent = state === 'ended' ? 'END OF TAPE' : STATE_TEXT[state];
    osd.classList.remove('hide');
    clearTimeout(osdTimer);
    // Paused or stopped stays up, as a VCR's display does; playing shows for a moment
    if (playing) osdTimer = window.setTimeout(() => osd.classList.add('hide'), 3000);
    if (state !== 'scanning' && state !== 'rewinding') keep(deck);
  };

  // Before Play: the panel shows where the tape was left
  describe(t, t.pieces.find((p) => t.position < p.start + p.length) ?? t.pieces[t.pieces.length - 1]!);
  byId('counter').textContent = fmtCounter(t.position);
  // The last renter didn't rewind it: the deck's display says so until it plays (a tape the viewer left isn't theirs to
  // blame, so only one from the shop like that)
  if (t.leftUnrewound && t.position > 0) osd.textContent = 'NOT REWOUND!';

  const insert = byId('insert');
  const begin = () => {
    if (insert.hidden) return false;
    insert.hidden = true;
    // The tape going in: the first time a new rental is played (owner, 12 Nov 2026), and never again for it
    const out = rentals.out;
    if (out && !out.inserted) {
      sounds.play('insert');
      rentals = { ...rentals, out: { ...out, inserted: true } };
      save(rentals);
    }
    deck.start();
    return true;
  };
  insert.addEventListener('click', begin);

  const press = (id: string, then: () => void) =>
    byId(id).addEventListener('click', () => {
      if (!begin()) then();
    });
  press('playPause', () => deck.toggle());
  press('back5', () => deck.jump(-BIG_JUMP));
  press('back30', () => deck.jump(-SMALL_JUMP));
  press('fwd30', () => deck.jump(SMALL_JUMP));
  press('fwd5', () => deck.jump(BIG_JUMP));
  byId('rewindAll').addEventListener('click', () => {
    insert.hidden = true;
    void rewind(deck);
  });
  byId('eject').addEventListener('click', () => {
    insert.hidden = true;
    if (deck.state === 'ejected') deck.insert();
    else eject(deck);
  });
  byId('returnBtn').addEventListener('click', () => {
    if (deck.state !== 'ejected') return;
    keep(deck);
    save((rentals = returnTape(rentals, deck.position <= 0)));
    location.href = 'video.html';
  });
  byId('muteBtn').addEventListener('click', () => volume.toggleMute());

  document.addEventListener('keydown', (e) => {
    const el = e.target as HTMLElement;
    if (byId<HTMLDialogElement>('beKind').open) return;
    if (e.key === 'Escape' && size.escape()) return;
    size.wake();
    if (el.matches?.('input, button, a') && [' ', 'Enter'].includes(e.key)) return; // (the control's own press)
    if (el.matches?.('input')) return;
    const k = e.key.toLowerCase();
    if (k === 'arrowup' || k === 'arrowdown') {
      e.preventDefault();
      return volume.nudge(k === 'arrowup' ? 0.05 : -0.05);
    }
    if (k === 'm') return volume.toggleMute();
    if (k === 'f') return size.set('fullscreen');
    if (k === 's') return size.toggleLarge();
    if (k === 'e') {
      insert.hidden = true;
      return deck.state === 'ejected' ? deck.insert() : eject(deck);
    }
    if (begin()) return;
    if (k === ' ') {
      e.preventDefault();
      deck.toggle();
    } else if (k === 'arrowleft' || k === 'arrowright') {
      e.preventDefault();
      deck.jump((k === 'arrowleft' ? -1 : 1) * (e.shiftKey ? BIG_JUMP : SMALL_JUMP));
    } else if (k === 'r') void rewind(deck);
  });

  setInterval(() => {
    byId('counter').textContent = fmtCounter(deck.counter);
  }, 250);
  setInterval(() => deck.state === 'playing' && keep(deck), SAVE_EVERY);
  addEventListener('pagehide', () => keep(deck));
}

/** Rewind to the start, with the whirr of the motor until the counter gets there. */
function rewind(deck: Deck): Promise<void> {
  if (deck.state === 'rewinding' || deck.state === 'ejected') return Promise.resolve();
  sounds.play('rewind');
  return deck.rewindAll().then(() => sounds.stop('rewind'));
}

/** The tape comes out, with the clunk of the eject. */
function ejectNow(deck: Deck): void {
  if (deck.state === 'ejected') return;
  sounds.play('eject');
  deck.eject();
}

/** Eject the tape (R4.2): asked first to be kind and rewind it, unless it is. Then Return takes it to the shop. */
function eject(deck: Deck): void {
  if (deck.busy) return;
  deck.pause();
  if (deck.position <= 0) return ejectNow(deck);
  const dialog = byId<HTMLDialogElement>('beKind');
  const close = () => dialog.close();
  byId('kindRewind').onclick = () => {
    close();
    void rewind(deck).then(() => ejectNow(deck));
  };
  byId('kindAsIs').onclick = () => {
    close();
    ejectNow(deck);
  };
  byId('kindCancel').onclick = close;
  dialog.showModal();
}
