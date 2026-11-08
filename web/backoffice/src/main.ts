// The back office's page (back-office design 4): the "add by link" steps come with task 10. For now it says the
// server answered, by asking it for the choice lists.
const app = document.getElementById('app');

async function start(): Promise<void> {
  const answer = await fetch('/api/lookups');
  const note = document.createElement('p');
  note.textContent = answer.ok ? 'Ready.' : `The back office isn't answering (${answer.status}).`;
  app?.append(note);
}

void start();
