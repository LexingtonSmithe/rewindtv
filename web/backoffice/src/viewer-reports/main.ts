// The Reports page: the fourth page of the back office, reached from its header.
import * as api from '../api';
import { el, fill } from '../dom';
import { pageHeader } from '../header';
import '../style.css';
import { ReportsPage } from './page';

const page = new ReportsPage(api);
fill(document.getElementById('app')!, el('h1', {}, 'Viewers’ reports'), page.root);
document.body.prepend(pageHeader('reports'));
void page.start();
