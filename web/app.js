import './components/chat-message.js';

const app = document.getElementById('app');

async function api(path, opts = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? res.statusText);
  }
  return res.json();
}

function el(html) {
  const t = document.createElement('template');
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

function makeMessage(role) {
  const msg = document.createElement('chat-message');
  msg.setAttribute('role', role);
  return msg;
}

async function* ndjson(res) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    const lines = buf.split('\n');
    buf = lines.pop();
    for (const line of lines) if (line.trim()) yield JSON.parse(line);
  }
}

// --- routing ---

async function route() {
  const m = location.hash.match(/^#repo\/(\d+)(?:\/chat\/(\d+))?/);
  if (!m) return landingView();
  try {
    const repo = await api(`/repos/${m[1]}`);
    await chatView(repo, m[2] ? Number(m[2]) : null);
  } catch {
    location.hash = '';
  }
}

window.addEventListener('hashchange', route);

// --- landing ---

async function landingView() {
  app.replaceChildren(el(`
    <div class="landing">
      <h1>📚 Code Docs Assistant</h1>
      <p>Paste a GitHub repository URL and chat with its codebase.</p>
      <form class="url-form">
        <input type="url" placeholder="https://github.com/owner/repo" required>
        <button>Ingest</button>
      </form>
      <div class="status"></div>
      <div class="repo-list"></div>
    </div>
  `));

  const form = app.querySelector('form');
  const status = app.querySelector('.status');
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    form.querySelector('button').disabled = true;
    try {
      const repo = await api('/repos', {
        method: 'POST',
        body: JSON.stringify({ url: form.querySelector('input').value }),
      });
      if (repo.status === 'ready') {
        location.hash = `#repo/${repo.id}`;
        return;
      }
      watchIngest(repo.id, status, () => { location.hash = `#repo/${repo.id}`; });
    } catch (err) {
      showError(status, err.message);
      form.querySelector('button').disabled = false;
    }
  });

  renderRepoList();
}

function showError(node, message) {
  node.textContent = message;
  node.classList.add('error');
}

function watchIngest(repoId, status, onReady) {
  status.classList.remove('error');
  const events = new EventSource(`/api/repos/${repoId}/events`);
  events.addEventListener('status', (e) => {
    const data = JSON.parse(e.data);
    status.textContent = data.progress || data.status;
    if (data.status === 'ready') {
      events.close();
      onReady();
    } else if (data.status === 'error') {
      events.close();
      showError(status, `Ingestion failed: ${data.error}`);
      const button = app.querySelector('form button');
      if (button) button.disabled = false;
    }
  });
  events.onerror = () => { events.close(); showError(status, 'Lost connection to server'); };
}

async function renderRepoList() {
  const repos = await api('/repos');
  const list = app.querySelector('.repo-list');
  if (!repos.length) {
    list.replaceChildren();
    return;
  }
  list.replaceChildren(el('<h2>Ingested repositories</h2>'));
  for (const repo of repos) {
    const item = el(`
      <div class="repo-item">
        <a class="name"></a>
        <span class="meta"></span>
        <span class="actions">
          <button class="open" ${repo.status !== 'ready' ? 'disabled' : ''}>Chat</button>
          <button class="refresh" title="Pull latest commits and re-index changes">↻</button>
          <button class="delete" title="Remove repository and chats">✕</button>
        </span>
      </div>
    `);
    const name = item.querySelector('.name');
    name.textContent = repo.name;
    name.href = repo.url;
    name.target = '_blank';
    const meta = item.querySelector('.meta');
    meta.textContent = repo.status === 'ready'
      ? `${repo.file_count} files · ${repo.chunk_count} chunks`
      : repo.status;
    if (repo.status === 'error') meta.classList.add('error');

    item.querySelector('.open').addEventListener('click', () => {
      location.hash = `#repo/${repo.id}`;
    });
    item.querySelector('.refresh').addEventListener('click', async () => {
      try {
        await api(`/repos/${repo.id}/refresh`, { method: 'POST' });
        watchIngest(repo.id, meta, renderRepoList);
      } catch (err) {
        showError(meta, err.message);
      }
    });
    item.querySelector('.delete').addEventListener('click', async () => {
      if (!confirm(`Remove ${repo.name} and all its chats?`)) return;
      await api(`/repos/${repo.id}`, { method: 'DELETE' });
      renderRepoList();
    });
    list.append(item);
  }
}

// --- chat ---

async function chatView(repo, chatId) {
  app.replaceChildren(el(`
    <div class="chat">
      <header>
        <button class="back" title="Back to repositories">←</button>
        <h1></h1>
        <span class="meta"></span>
      </header>
      <aside>
        <button class="new-chat">+ New chat</button>
        <div class="chat-list"></div>
      </aside>
      <div class="messages"></div>
      <form class="composer">
        <input placeholder="Ask about this codebase…" autocomplete="off" required>
        <button>Send</button>
      </form>
    </div>
  `));

  app.querySelector('h1').textContent = repo.name;
  app.querySelector('header .meta').textContent =
    `${repo.chunk_count} chunks @ ${repo.head_sha.slice(0, 7)}`;
  app.querySelector('.back').addEventListener('click', () => { location.hash = ''; });
  app.querySelector('.new-chat').addEventListener('click', () => {
    location.hash = `#repo/${repo.id}`;
  });

  const messages = app.querySelector('.messages');
  const form = app.querySelector('.composer');
  const input = form.querySelector('input');

  await renderChatList(repo, chatId);
  if (chatId) await replayChat(chatId, messages);

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const content = input.value;
    input.value = '';
    form.querySelector('button').disabled = true;
    if (!chatId) {
      const chat = await api('/chats', {
        method: 'POST',
        body: JSON.stringify({ repo_id: repo.id }),
      });
      chatId = chat.id;
      history.replaceState(null, '', `#repo/${repo.id}/chat/${chatId}`);
    }
    const userMsg = makeMessage('user');
    messages.append(userMsg);
    userMsg.text = content;
    messages.scrollTop = messages.scrollHeight;
    await streamResponse(chatId, content, messages);
    renderChatList(repo, chatId);
    form.querySelector('button').disabled = false;
    input.focus();
  });
  input.focus();
}

async function renderChatList(repo, activeId) {
  const chats = await api(`/chats?repo_id=${repo.id}`);
  const list = app.querySelector('.chat-list');
  if (!list) return;
  list.replaceChildren();
  for (const chat of chats) {
    const item = el(`
      <div class="chat-item ${chat.id === activeId ? 'active' : ''}">
        <a></a><button title="Delete chat">✕</button>
      </div>
    `);
    const link = item.querySelector('a');
    link.textContent = chat.title;
    link.href = `#repo/${repo.id}/chat/${chat.id}`;
    item.querySelector('button').addEventListener('click', async () => {
      await api(`/chats/${chat.id}`, { method: 'DELETE' });
      if (chat.id === activeId) location.hash = `#repo/${repo.id}`;
      else renderChatList(repo, activeId);
    });
    list.append(item);
  }
}

async function replayChat(chatId, messages) {
  const { messages: stored } = await api(`/chats/${chatId}`);
  for (const m of stored) {
    const msg = makeMessage(m.role);
    messages.append(msg);
    for (const event of m.events ?? []) msg.applyEvent(event);
    msg.text = m.content;
  }
  messages.scrollTop = messages.scrollHeight;
}

async function streamResponse(chatId, content, messages) {
  const bubble = makeMessage('assistant');
  messages.append(bubble);

  try {
    const res = await fetch(`/api/chats/${chatId}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    });
    if (!res.ok) throw new Error((await res.json()).detail ?? res.statusText);

    for await (const event of ndjson(res)) {
      bubble.applyEvent(event);
      messages.scrollTop = messages.scrollHeight;
    }
  } catch (err) {
    bubble.applyEvent({ type: 'error', message: err.message });
  }
  bubble.finalize();
}

route();
