// The Title values page (title-values R4.2): a second page of the back office, reached from the add page's header
// and its held titles. `?key=` opens a title; opening another puts its key in the address.
import * as api from '../api';
import { el, fill } from '../dom';
import '../style.css';
import { ValuesApp } from './app';
import { ValuesPage } from './page';

const app = new ValuesApp(api);
const page = new ValuesPage(app);
fill(
  document.getElementById('app')!,
  el(
    'nav',
    { class: 'pages' },
    el('a', { href: './index.html' }, 'Add a title'),
    ' · ',
    el('strong', {}, 'Title values'),
  ),
  el('h1', {}, 'Back office: title values'),
  page.root,
);
let shownKey: string | null = null;
app.subscribe((view) => {
  page.update(view);
  const key = view.state?.answer.title.key ?? null;
  if (key && key !== shownKey) {
    shownKey = key;
    history.replaceState(null, '', `?${new URLSearchParams({ key }).toString()}`);
  }
});
void app.start(new URLSearchParams(location.search).get('key'));
