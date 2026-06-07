import './components/chat-message.js';
import { api, el, ndjson } from './common.js';

const match = location.pathname.match(/^\/chat\/(\d+)(?:\/(\d+))?$/);
const repoId = Number(match[1]);
let chatId = match[2] ? Number(match[2]) : null;

let repo;
try {
  repo = await api(`/repos/${repoId}`);
} catch {
  location.href = '/';
  throw new Error('repo not found');
}

document.title = `${repo.name} — Code Docs Assistant`;
document.querySelector('h1').textContent = repo.name;
document.querySelector('header .meta').textContent =
  `${repo.chunk_count} chunks @ ${repo.head_sha.slice(0, 7)}`;
document.querySelector('.new-chat').href = `/chat/${repo.id}`;

const messages = document.querySelector('.messages');
const form = document.querySelector('.composer');
const input = form.querySelector('input');

function makeMessage(role) {
  const msg = document.createElement('chat-message');
  msg.setAttribute('role', role);
  return msg;
}

async function renderChatList() {
  const chats = await api(`/chats?repo_id=${repo.id}`);
  const list = document.querySelector('.chat-list');
  list.replaceChildren();
  for (const chat of chats) {
    const item = el(`
      <div class="chat-item ${chat.id === chatId ? 'active' : ''}">
        <a></a><button title="Delete chat">✕</button>
      </div>
    `);
    const link = item.querySelector('a');
    link.textContent = chat.title;
    link.href = `/chat/${repo.id}/${chat.id}`;
    item.querySelector('button').addEventListener('click', async () => {
      await api(`/chats/${chat.id}`, { method: 'DELETE' });
      if (chat.id === chatId) location.href = `/chat/${repo.id}`;
      else renderChatList();
    });
    list.append(item);
  }
}

async function replayChat() {
  const { messages: stored } = await api(`/chats/${chatId}`);
  for (const m of stored) {
    const msg = makeMessage(m.role);
    messages.append(msg);
    for (const event of m.events ?? []) msg.applyEvent(event);
    msg.text = m.content;
  }
  messages.scrollTop = messages.scrollHeight;
}

async function streamResponse(content) {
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
    history.replaceState(null, '', `/chat/${repo.id}/${chatId}`);
  }
  const userMsg = makeMessage('user');
  messages.append(userMsg);
  userMsg.text = content;
  messages.scrollTop = messages.scrollHeight;
  await streamResponse(content);
  renderChatList();
  form.querySelector('button').disabled = false;
  input.focus();
});

renderChatList();
if (chatId) replayChat();
input.focus();
