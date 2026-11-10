// The Excluded page (upload-excludes R4.2): the third page of the back office, reached from its header.
import * as api from '../api';
import { el, fill } from '../dom';
import { pageHeader } from '../header';
import '../style.css';
import { ExcludedPage } from './page';

const page = new ExcludedPage(api);
fill(document.getElementById('app')!, el('h1', {}, 'Excluded uploads'), page.root);
document.body.prepend(pageHeader('excluded'));
void page.start();
