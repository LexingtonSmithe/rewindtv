// The PC's boot (pc-tab R2.3, owner: "a very quick MicroStar BIOS screen that quickly loads Win95"): about three
// seconds from power on to the desktop. A BIOS screen, its memory count racing up and the drives found, then
// "Starting Windows 95...", then a splash, then the desktop. Everything here is pure: what shows at a given moment.
// The board and BIOS are our own names, in the style of the time, not a real maker's.

/** When each part ends, in milliseconds from power on. */
export const BIOS_END = 1700;
export const STARTING_END = 2200;
export const BOOT_END = 3200;

/** The memory count: from 0 to 16384K between these times. */
const COUNT_FROM = 250;
const COUNT_TO = 950;
export const MEMORY_K = 16384;

/** What's on screen at a moment of the boot. */
export type BootScreen =
  | { part: 'bios'; lines: string[]; foot: string }
  | { part: 'starting'; text: string }
  | { part: 'splash' }
  | { part: 'done' };

/** The memory count at a moment: in steps of 64K, as a BIOS counts. */
export function memoryAt(ms: number): number {
  if (ms <= COUNT_FROM) return 0;
  if (ms >= COUNT_TO) return MEMORY_K;
  const k = (MEMORY_K * (ms - COUNT_FROM)) / (COUNT_TO - COUNT_FROM);
  return Math.floor(k / 64) * 64;
}

/** The BIOS screen's lines at a moment, each appearing in its turn. */
export function biosLines(ms: number): string[] {
  const lines: [number, string][] = [
    [0, 'Rewind Systems 486 PCI Mainboard  Ver 1.2'],
    [0, 'RewindBIOS (C) 1994 Rewind Systems, Inc.'],
    [0, ''],
    [100, 'Main Processor : 486DX2-66'],
    [COUNT_FROM, `Memory Testing : ${memoryAt(ms)}K${ms >= COUNT_TO ? ' OK' : ''}`],
    [COUNT_TO + 50, ''],
    [COUNT_TO + 100, 'Detecting IDE drives...'],
    [COUNT_TO + 350, '  Primary Master   : RWD-540A  540MB'],
    [COUNT_TO + 450, '  Primary Slave    : None'],
    [COUNT_TO + 500, '  Secondary Master : CD-ROM 4X'],
    [COUNT_TO + 550, '  Secondary Slave  : None'],
  ];
  return lines.filter(([at]) => ms >= at).map(([, text]) => text);
}

/** The screen at a moment of the boot. */
export function bootScreen(ms: number): BootScreen {
  if (ms < BIOS_END) return { part: 'bios', lines: biosLines(ms), foot: 'Press DEL to enter SETUP' };
  if (ms < STARTING_END) return { part: 'starting', text: 'Starting Windows 95...' };
  if (ms < BOOT_END) return { part: 'splash' };
  return { part: 'done' };
}

/** Whether the PC boots as the page opens: the first visit in a tab, unless less motion is asked for. Power on
 * always boots (unless less motion). */
export function bootsOnLoad(bootedThisTab: boolean, lessMotion: boolean): boolean {
  return !bootedThisTab && !lessMotion;
}
