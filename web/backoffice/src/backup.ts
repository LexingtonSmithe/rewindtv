// The backup notice (R4.3): requests live in the database, so the page says when it was last backed up, and how many
// saves have been made since.
import type { View } from './app';
import { el, fill, show } from './dom';
import { day } from './text';

export function backupLine(view: View): string {
  const b = view.backup;
  if (!b) return '';
  const how = 'python -I tools/catalogue.py backup';
  if (!b.folder_set) return `No backup folder set: set REWIND_BACKUP_DIR, then run ${how}.`;
  if (!b.latest) return `Never backed up: run ${how}.`;
  const since = b.saves_since ? ` · ${b.saves_since} ${b.saves_since === 1 ? 'save' : 'saves'} since: run ${how}` : '';
  return `Last backup ${day(b.latest.slice(0, 10))}${since}`;
}

export class BackupNotice {
  readonly root: HTMLElement = el('p', { class: 'backup', 'aria-live': 'polite' });

  update(view: View): void {
    const line = backupLine(view);
    show(this.root, !!line);
    fill(this.root, line);
    this.root.classList.toggle('warning', !view.backup?.latest || (view.backup?.saves_since ?? 0) > 0);
  }
}
