// The Title values page (title-values R4.2): a second page of the back office, reached from the add page's header
// and its held titles. `?key=` opens a title; opening another puts its key in the address.
import * as api from '../api';
import { el, fill } from '../dom';
import { pageHeader } from '../header';
import '../style.css';
import { ValuesApp } from './app';
import { ValuesPage } from './page';

const app = new ValuesApp(api);
const page = new ValuesPage(app);
fill(document.getElementById('app')!, el('h1', {}, 'Title values'), page.root);
document.body.prepend(pageHeader('values'));
let shownKey: string | null = null;
app.subscribe((view) => {
  page.update(view);
  const key = view.state?.answer.title.key ?? null;
  if (key !== shownKey) {
    shownKey = key;
    history.replaceState(null, '', key ? `?${new URLSearchParams({ key }).toString()}` : location.pathname);
  }
});
void app.start(new URLSearchParams(location.search).get('key'));
