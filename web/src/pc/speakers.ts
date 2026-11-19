// The speakers beside the monitor: the right one's volume knob (a slider: drag it up or round, scroll it, or use the
// arrow keys) and its mute button, kept in localStorage (sound.ts). M mutes from the desktop.
import { byId } from '../lib/dom';
import { browserStore } from '../lib/storage';
import { type Sound, STEP, angleOf, clampVolume, dragTurn, keyTurn, readSound, saveSound, soundText } from './sound';

/** Wires the speakers up; `changed` hears every change (and the setting at the start). Returns the setting now. */
export function speakers(changed: (sound: Sound) => void): () => Sound {
  const store = browserStore();
  const knob = byId('volumeKnob');
  const mute = byId('muteButton');
  const box = byId('speakerRight');
  let sound = readSound(store);

  const show = () => {
    knob.style.setProperty('--turn', `${angleOf(sound.volume)}deg`);
    knob.setAttribute('aria-valuenow', String(sound.volume));
    knob.setAttribute('aria-valuetext', soundText(sound));
    knob.title = `Volume ${sound.volume}%`;
    mute.setAttribute('aria-pressed', String(sound.muted));
    box.classList.toggle('muted', sound.muted);
  };
  const set = (next: Partial<Sound>) => {
    const now = { ...sound, ...next };
    if (now.volume === sound.volume && now.muted === sound.muted) return;
    sound = now;
    show();
    saveSound(store, sound);
    changed(sound);
  };

  knob.addEventListener('keydown', (e) => {
    const to = keyTurn(sound.volume, e.key);
    if (to === null) return;
    e.preventDefault();
    set({ volume: to });
  });
  knob.addEventListener(
    'wheel',
    (e) => {
      e.preventDefault();
      set({ volume: clampVolume(sound.volume + (e.deltaY < 0 ? STEP : -STEP)) });
    },
    { passive: false },
  );
  // a drag (mouse, pen or finger): up or right turns it up
  let from: { x: number; y: number; volume: number } | undefined;
  knob.addEventListener('pointerdown', (e) => {
    from = { x: e.clientX, y: e.clientY, volume: sound.volume };
    knob.setPointerCapture(e.pointerId);
    knob.focus();
    e.preventDefault();
  });
  knob.addEventListener('pointermove', (e) => {
    if (from) set({ volume: dragTurn(from.volume, e.clientX - from.x, e.clientY - from.y) });
  });
  const letGo = () => (from = undefined);
  knob.addEventListener('pointerup', letGo);
  knob.addEventListener('pointercancel', letGo);

  mute.addEventListener('click', () => set({ muted: !sound.muted }));

  show();
  changed(sound);
  return () => sound;
}
