import { api, el, showError, watchIngest } from './common.js';

const boot = JSON.parse(document.getElementById('bootstrap').textContent);
const form = document.querySelector('.url-form');
const status = document.querySelector('.status');

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  form.querySelector('button').disabled = true;
  try {
    const repo = await api('/repos', {
      method: 'POST',
      body: JSON.stringify({ url: form.querySelector('input').value }),
    });
    if (repo.status === 'ready') {
      location.href = `/chat/${repo.id}`;
      return;
    }
    watchIngest(repo.id, status, () => { location.href = `/chat/${repo.id}`; });
  } catch (err) {
    showError(status, err.message);
    form.querySelector('button').disabled = false;
  }
});

let progressSubs = [];

async function refreshRepoList() {
  renderRepoList(await api('/repos'));
}

function renderRepoList(repos) {
  progressSubs.forEach((s) => s.close());
  progressSubs = [];
  const list = document.querySelector('.repo-list');
  if (!repos.length) {
    list.replaceChildren();
    return;
  }
  list.replaceChildren(el('<h2>Ingested repositories</h2>'));
  for (const repo of repos) {
    const item = el(`
      <div class="repo-item">
        <a class="name" target="_blank"></a>
        <span class="meta"></span>
        <span class="actions">
          <a class="button open">Chat</a>
          <button class="refresh" title="Pull latest commits and re-index changes">↻</button>
          <button class="delete" title="Remove repository and chats">✕</button>
        </span>
      </div>
    `);
    const name = item.querySelector('.name');
    name.textContent = repo.name;
    name.href = repo.url;
    const meta = item.querySelector('.meta');
    meta.textContent = repo.status === 'ready'
      ? `${repo.file_count} files · ${repo.chunk_count} chunks`
      : repo.status;
    if (repo.status === 'error') meta.classList.add('error');

    const open = item.querySelector('.open');
    if (repo.status === 'ready') {
      open.href = `/chat/${repo.id}`;
    } else {
      open.classList.add('disabled');
      if (repo.status !== 'error') progressSubs.push(watchIngest(repo.id, meta, refreshRepoList));
    }

    item.querySelector('.refresh').addEventListener('click', async () => {
      try {
        await api(`/repos/${repo.id}/refresh`, { method: 'POST' });
        watchIngest(repo.id, meta, refreshRepoList);
      } catch (err) {
        showError(meta, err.message);
      }
    });
    item.querySelector('.delete').addEventListener('click', async () => {
      if (!confirm(`Remove ${repo.name} and all its chats?`)) return;
      await api(`/repos/${repo.id}`, { method: 'DELETE' });
      refreshRepoList();
    });
    list.append(item);
  }
}

renderRepoList(boot.repos);
