// The TV page: five channels playing from the Internet Archive, in step with the clock.
import '../styles/base.css';
import '../styles/tv.css';
import { byId, headerMenu, settings, startClock } from '../lib/dom';
import { CHANNELS, type ChannelNumber, type Schedule, isChannel, loadSchedule, nowSec } from '../lib/schedule';
import { allStars, followed, keyOf, pruneStars, starOnNow } from '../lib/stars';
import { MiniGuide } from './miniGuide';
import { Captions, NowPanel } from './now';
import { Player } from './player';
import { Screen } from './screen';
import { PlayerSize } from './size';
import { Teletext } from './teletext';
import { Volume } from './volume';

const screen = new Screen();
const player = new Player(screen);
const volume = new Volume();
const size = new PlayerSize();
const nowPanel = new NowPanel();
const captions = new Captions(screen);
const schedules = new Map<number, Schedule>();

// The full guide links here with ?ch=N; otherwise the channel watched last time.
const asked = Number(new URLSearchParams(location.search).get('ch'));
const remembered = settings.load('channel', 3);
let channel: ChannelNumber = isChannel(asked) ? asked : isChannel(remembered) ? remembered : 3;
let switching = 0;

const guide = new MiniGuide(schedules, () => channel);
const teletext = new Teletext(() => `Channel ${channel}`);

// ---------- wiring ----------

const osdText = () => (volume.muted ? `${channel}  MUTE` : String(channel));
screen.onTuning = () => screen.flashOsd(osdText());

player.volumeFor = (slot) => volume.volumeFor(slot.lufs, player.schedule?.loudnessTarget ?? null);
player.muted = volume.muted;
player.onSlot = (at) => {
  captions.slotStarted(at);
  nowPanel.update(at);
  guide.render();
};

volume.onChange = (showBar) => {
  player.muted = volume.muted;
  player.updateVolume();
  screen.setHiss(volume.muted ? 0 : volume.level);
  if (showBar && player.tunedIn) screen.flashOsd(osdText(), true);
};
screen.setHiss(volume.muted ? 0 : volume.level);

size.onResize = () => guide.render();
guide.onWatch = (n) => {
  tuneIn();
  setChannel(n);
};

function tuneIn(): void {
  if (player.tunedIn) return;
  player.tunedIn = true;
  byId('tunein').classList.add('hidden');
  screen.powerOn();
  player.tune();
}

// ---------- channels ----------
// Each channel has its own schedule, all on the same clock, so switching lands mid-programme.

function setChannel(n: ChannelNumber): void {
  const seq = ++switching;
  channel = n;
  settings.save('channel', n);
  if (player.tunedIn) {
    player.setSchedule(null); // straight to snow while the schedule loads, like a real set retuning
    screen.zap();
    screen.flashOsd(osdText());
  }
  void loadSchedule(n).then((schedule) => {
    if (seq !== switching) return; // already switched again
    schedules.set(n, schedule);
    document.querySelectorAll('[data-chan]').forEach((e) => (e.textContent = schedule.name));
    nowPanel.reset();
    guide.pick(null);
    player.setSchedule(schedule);
    if (!player.tunedIn) {
      nowPanel.update(schedule.locate(nowSec()));
      guide.render();
    }
  });
}

function stepChannel(by: 1 | -1): void {
  const i = CHANNELS.indexOf(channel);
  setChannel(CHANNELS[(i + by + CHANNELS.length) % CHANNELS.length]!);
}

// ---------- stars ----------
// As a starred programme starts, change to its channel. When stars overlap, stay with the one that started first
// until it ends. The viewer can change away at any time; the TV won't pull them back to the same star.

function followStars(): void {
  const now = nowSec();
  pruneStars(now);
  const star = starOnNow(allStars(), now);
  const key = star ? keyOf(star) : null;
  if (key === followed.get()) return;
  followed.set(key);
  if (!star || !isChannel(star.channel)) return;
  if (star.channel !== channel) setChannel(star.channel);
  screen.caption(`★ ${star.title}`);
}

// ---------- controls and keys ----------

byId('tunein').addEventListener('click', tuneIn);
byId('muteBtn').addEventListener('click', () => (player.tunedIn ? volume.toggleMute() : tuneIn()));
byId('volUp').addEventListener('click', () => (player.tunedIn ? volume.step(1) : tuneIn()));
byId('volDown').addEventListener('click', () => (player.tunedIn ? volume.step(-1) : tuneIn()));
byId('chUp').addEventListener('click', () => (tuneIn(), stepChannel(1)));
byId('chDown').addEventListener('click', () => (tuneIn(), stepChannel(-1)));
// The header's Teletext > Games opens the teletext pages over the picture, here or (from another page) on arrival.
document.querySelector('[data-games]')?.addEventListener('click', (e) => {
  e.preventDefault();
  document.querySelector<HTMLDetailsElement>('details.menu')?.removeAttribute('open');
  if (!teletext.open) teletext.toggle();
});
if (new URLSearchParams(location.search).has('text')) teletext.toggle();

document.addEventListener('keydown', (e) => {
  const target = e.target as HTMLElement;
  if (target.matches?.('input, button') && [' ', 'Enter'].includes(e.key)) return;
  if (e.key === 'Escape' && size.escape()) return;
  if (!player.tunedIn) return tuneIn();
  const k = e.key.toLowerCase();
  size.wake();
  if (teletext.key(k)) return e.preventDefault(); // teletext has the number keys while it's up
  if (target.matches?.('input')) return;
  if (k === 'arrowup' || k === 'arrowdown') {
    e.preventDefault();
    volume.nudge(k === 'arrowup' ? 0.05 : -0.05);
  } else if (k === 'm') volume.toggleMute();
  else if (k === 'f') size.set('fullscreen');
  else if (k === 's') size.toggleLarge();
  else if (k === 'r') player.tune();
  else if (isChannel(Number(k))) setChannel(Number(k) as ChannelNumber);
  else if (k === 'pageup' || k === '+' || k === '=') {
    e.preventDefault();
    stepChannel(1);
  } else if (k === 'pagedown' || k === '-') {
    e.preventDefault();
    stepChannel(-1);
  }
});

// ---------- start ----------

startClock();
headerMenu();
setInterval(() => {
  followStars();
  if (!player.current) return;
  nowPanel.update(player.current); // moves on to the next chapter as it starts
  captions.tick(player.current);
}, 1000);
setChannel(channel);
// Every channel's schedule, for the guide (and so switching is instant).
for (const n of CHANNELS)
  void loadSchedule(n).then((s) => {
    schedules.set(n, s);
    guide.render();
  });
