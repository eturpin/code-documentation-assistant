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

// Subscribe to a repo's ingest progress, writing a compact "phase 64/110 · ~2m" line
// into statusEl. ETA is estimated from the rate of successive updates. Returns the
// EventSource so callers can close it.
export function watchIngest(repoId, statusEl, onReady) {
  statusEl.classList.remove('error');
  const events = new EventSource(`/api/repos/${repoId}/events`);
  let lastDone = null;
  let lastTime = 0;
  let rate = 0; // chunks/sec, smoothed

  function format(data) {
    const m = (data.progress || '').match(/(\d+)\s*\/\s*(\d+)/);
    if (!m) return data.progress || data.status;
    const [done, total] = [Number(m[1]), Number(m[2])];
    const now = performance.now();
    if (lastDone !== null && done > lastDone && now > lastTime) {
      const inst = (done - lastDone) / ((now - lastTime) / 1000);
      rate = rate ? rate * 0.6 + inst * 0.4 : inst;
    }
    lastDone = done;
    lastTime = now;
    const eta = rate > 0 && total > done ? ` · ~${fmtDuration((total - done) / rate)}` : '';
    return `${data.progress}${eta}`;
  }

  events.addEventListener('status', (e) => {
    const data = JSON.parse(e.data);
    if (data.status === 'ready') {
      events.close();
      onReady();
    } else if (data.status === 'error') {
      events.close();
      showError(statusEl, `Ingestion failed: ${data.error}`);
    } else {
      statusEl.textContent = format(data);
    }
  });
  events.onerror = () => { events.close(); showError(statusEl, 'Lost connection to server'); };
  return events;
}

function fmtDuration(seconds) {
  const s = Math.ceil(seconds);
  return s < 60 ? `${s}s` : `${Math.round(s / 60)}m`;
}

export function showError(node, message) {
  node.textContent = message;
  node.classList.add('error');
}
