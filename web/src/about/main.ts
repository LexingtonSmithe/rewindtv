// About rewind[box]: prose, plus the live schedule-rule values in P197 from the current preset's stats.json (the
// numbers behind the schedule live on the Stats page). tools/catalogue.py writes stats.json with the schedules.
import '../styles/base.css';
import '../styles/about.css';
import { byId, headerMenu, startClock } from '../lib/dom';
import { dataUrl } from '../lib/profile';

/** Only the schedule rules are read here; they are genuinely shared across presets. */
interface Rules {
  rules: {
    max_share: number;
    max_per_day: number;
    repeat_gap_hours: number;
    film_gap_hours: number;
    max_loop_days: number;
    /** The chance a long-runner goes out as a double bill; absent in stats written before the setting. */
    double_bills?: number;
  };
}

function showRules(s: Rules): void {
  byId('rShare').textContent = `${Math.round(s.rules.max_share * 100)}%`;
  byId('rDay').textContent = String(s.rules.max_per_day);
  byId('rGap').textContent = String(s.rules.repeat_gap_hours);
  byId('rLoop').textContent = String(s.rules.max_loop_days);
  byId('rFilm').textContent = String(s.rules.film_gap_hours);
  byId('rDouble').hidden = !s.rules.double_bills;
}

fetch(dataUrl('stats.json'))
  .then((r) => r.json() as Promise<Rules>)
  .then(showRules)
  .catch(() => {
    /* rules unavailable: the prose stands without the live numbers */
  });
headerMenu();
startClock();
