export async function api(path, opts = {}) {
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

export function el(html) {
  const t = document.createElement('template');
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

export async function* ndjson(res) {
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

export function watchIngest(repoId, status, onReady) {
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
    }
  });
  events.onerror = () => { events.close(); showError(status, 'Lost connection to server'); };
}

export function showError(node, message) {
  node.textContent = message;
  node.classList.add('error');
}
