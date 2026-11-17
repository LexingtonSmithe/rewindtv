// The Quiz page (teletext-games R8.2): the back office's fifth page, reached from its header.
import * as api from '../api';
import { el, fill } from '../dom';
import { pageHeader } from '../header';
import '../style.css';
import { QuizPage } from './page';

const page = new QuizPage(api);
fill(document.getElementById('app')!, el('h1', {}, 'Quiz questions'), page.root);
document.body.prepend(pageHeader('quiz'));
void page.start();
