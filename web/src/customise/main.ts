// Customise (P400): the set's sounds, the CRT effects' strength, the seasonal touches and the theme, saved as they
// change (lib/customise.ts). The theme and the season show at once; the sounds and CRT take effect on the TV.
import '../styles/base.css';
import '../styles/customise.css';
import { type Customise, DEFAULTS, THEMES, applyCustomise, loadCustomise, saveCustomise } from '../lib/customise';
import { byId, el, headerMenu, prefersLessMotion, startClock } from '../lib/dom';
import { dressForSeason } from '../lib/season';

let now: Customise = loadCustomise();

const sounds = byId<HTMLInputElement>('sounds');
const soundVolume = byId<HTMLInputElement>('soundVolume');
const crt = byId<HTMLInputElement>('crt');
const seasonal = byId<HTMLInputElement>('seasonal');
const themes = byId('themes');

const radios = THEMES.map((t, i) => {
  const label = el('label', 'theme');
  const radio = el('input');
  radio.type = 'radio';
  radio.name = 'theme';
  radio.value = t.id;
  radio.addEventListener('change', () => radio.checked && update({ theme: t.id }));
  const swatch = el('span', 'swatch');
  swatch.setAttribute('aria-hidden', 'true');
  for (const colour of t.swatch) {
    const band = el('i');
    band.style.background = colour;
    swatch.append(band);
  }
  label.append(swatch, radio, ` Theme ${i + 1}`);
  themes.append(label);
  return radio;
});

/** Shows the settings as they are, and the slider's fill (the TV's volume bar's look). */
function show(): void {
  sounds.checked = now.sounds;
  soundVolume.value = String(now.soundVolume);
  soundVolume.disabled = !now.sounds;
  byId('soundPct').textContent = now.sounds ? `${now.soundVolume}%` : 'Off';
  crt.value = String(now.crt);
  byId('crtPct').textContent = `${now.crt}%`;
  for (const input of [soundVolume, crt]) input.style.setProperty('--fill', `${input.value}%`);
  seasonal.checked = now.seasonal;
  for (const r of radios) r.checked = r.value === now.theme;
}

function update(change: Partial<Customise>): void {
  now = { ...now, ...change };
  saveCustomise(now);
  applyCustomise(now);
  dressForSeason(prefersLessMotion());
  show();
}

sounds.addEventListener('change', () => update({ sounds: sounds.checked }));
soundVolume.addEventListener('input', () => update({ soundVolume: Number(soundVolume.value) }));
crt.addEventListener('input', () => update({ crt: Number(crt.value) }));
seasonal.addEventListener('change', () => update({ seasonal: seasonal.checked }));
byId('reset').addEventListener('click', () => update({ ...DEFAULTS }));

show();
headerMenu();
startClock();
