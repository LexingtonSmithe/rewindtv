import { describe, expect, it } from 'vitest';
import { BIOS_END, BOOT_END, MEMORY_K, STARTING_END, biosLines, bootScreen, bootsOnLoad, memoryAt } from './boot';

describe('the PC boot (pc-tab R2.3)', () => {
  it('takes about three seconds, BIOS, then "Starting Windows 95...", then the splash', () => {
    expect(BOOT_END).toBeLessThanOrEqual(3500);
    expect(bootScreen(0).part).toBe('bios');
    expect(bootScreen(BIOS_END)).toEqual({ part: 'starting', text: 'Starting Windows 95...' });
    expect(bootScreen(STARTING_END).part).toBe('splash');
    expect(bootScreen(BOOT_END).part).toBe('done');
  });

  it('counts the memory up in 64K steps to 16384K, then says OK', () => {
    expect(memoryAt(0)).toBe(0);
    const mid = memoryAt(600);
    expect(mid % 64).toBe(0);
    expect(mid).toBeGreaterThan(0);
    expect(mid).toBeLessThan(MEMORY_K);
    expect(memoryAt(5000)).toBe(MEMORY_K);
    expect(biosLines(600).join('\n')).toContain(`Memory Testing : ${mid}K`);
    expect(biosLines(1200).join('\n')).toContain('Memory Testing : 16384K OK');
  });

  it('finds the drives once the memory is counted, with SETUP at the foot', () => {
    expect(biosLines(300).join('\n')).not.toContain('Detecting IDE drives');
    expect(biosLines(1600).join('\n')).toContain('Primary Master   : RWD-540A  540MB');
    const at = bootScreen(500);
    expect(at.part === 'bios' && at.foot).toBe('Press DEL to enter SETUP');
  });

  it('boots on the first visit in a tab, not again, and never with less motion', () => {
    expect(bootsOnLoad(false, false)).toBe(true);
    expect(bootsOnLoad(true, false)).toBe(false);
    expect(bootsOnLoad(false, true)).toBe(false);
  });
});
