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

// --- landing ---

async function landingView() {
  app.replaceChildren(el(`
    <div class="landing">
      <h1>Code Docs Assistant</h1>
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
      if (repo.status === 'ready') return openChat(repo);
      watchIngest(repo, status);
    } catch (err) {
      status.textContent = err.message;
      status.classList.add('error');
      form.querySelector('button').disabled = false;
    }
  });

  renderRepoList();
}

function watchIngest(repo, status) {
  status.classList.remove('error');
  const events = new EventSource(`/api/repos/${repo.id}/events`);
  events.addEventListener('status', (e) => {
    const data = JSON.parse(e.data);
    status.textContent = data.progress || data.status;
    if (data.status === 'ready') {
      events.close();
      openChat(repo);
    } else if (data.status === 'error') {
      events.close();
      status.textContent = `Ingestion failed: ${data.error}`;
      status.classList.add('error');
      app.querySelector('form button').disabled = false;
    }
  });
}

async function renderRepoList() {
  const repos = await api('/repos');
  if (!repos.length) return;
  const list = app.querySelector('.repo-list');
  list.replaceChildren(el('<h2>Ingested repositories</h2>'));
  for (const repo of repos) {
    const item = el(`
      <div class="repo-item">
        <span>${repo.name}</span>
        <span class="meta">${repo.status} · ${repo.chunk_count} chunks</span>
        <button ${repo.status !== 'ready' ? 'disabled' : ''}>Chat</button>
      </div>
    `);
    item.querySelector('button').addEventListener('click', () => openChat(repo));
    list.append(item);
  }
}

// --- chat ---

async function openChat(repo) {
  const chat = await api('/chats', { method: 'POST', body: JSON.stringify({ repo_id: repo.id }) });
  chatView(repo, chat);
}

function chatView(repo, chat) {
  app.replaceChildren(el(`
    <div class="chat">
      <header>
        <button class="back">←</button>
        <h1>${repo.name}</h1>
      </header>
      <div class="messages"></div>
      <form class="composer">
        <input placeholder="Ask about this codebase…" autocomplete="off" required>
        <button>Send</button>
      </form>
    </div>
  `));

  app.querySelector('.back').addEventListener('click', landingView);
  const messages = app.querySelector('.messages');
  const form = app.querySelector('.composer');
  const input = form.querySelector('input');

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const content = input.value;
    input.value = '';
    form.querySelector('button').disabled = true;
    const userMsg = el(`<div class="msg user"></div>`);
    userMsg.textContent = content;
    messages.append(userMsg);
    await streamResponse(chat.id, content, messages);
    form.querySelector('button').disabled = false;
    input.focus();
  });
  input.focus();
}

async function streamResponse(chatId, content, messages) {
  const bubble = el(`<div class="msg assistant"></div>`);
  messages.append(bubble);
  const answer = document.createElement('span');
  let thinking = null;
  bubble.append(answer);

  try {
    const res = await fetch(`/api/chats/${chatId}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    });
    if (!res.ok) throw new Error((await res.json()).detail ?? res.statusText);

    for await (const event of ndjson(res)) {
      if (event.type === 'thinking') {
        if (!thinking) {
          thinking = el(`<details><summary>Thinking…</summary><pre></pre></details>`);
          bubble.insertBefore(thinking, answer);
        }
        thinking.querySelector('pre').textContent += event.text;
      } else if (event.type === 'token') {
        answer.textContent += event.text;
      } else if (event.type === 'tool_call') {
        bubble.insertBefore(
          el(`<details><summary>🔧 ${event.name}(${JSON.stringify(event.args)})</summary><pre></pre></details>`),
          answer,
        );
      } else if (event.type === 'tool_result') {
        const last = [...bubble.querySelectorAll('details')].at(-1);
        if (last) last.querySelector('pre').textContent = event.result;
      } else if (event.type === 'references') {
        const refs = el('<div class="refs"></div>');
        for (const r of event.items) {
          const label = `${r.path}:${r.start}-${r.end}`;
          refs.append(r.url
            ? el(`<a href="${r.url}" target="_blank">${label}</a>`)
            : el(`<a>${label}</a>`));
        }
        bubble.append(refs);
      } else if (event.type === 'error') {
        answer.textContent += `\n⚠ ${event.message}`;
      }
      messages.scrollTop = messages.scrollHeight;
    }
  } catch (err) {
    answer.textContent += `\n⚠ ${err.message}`;
  }
}

landingView();
