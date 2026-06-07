import { lexBlocks, renderMarkdown } from '../markdown.js';
import { linkifyRefs } from '../refs.js';

// Loaded on demand (it's 156K and only needed once a code block exists), so it never
// blocks the initial render of a page's messages.
let hljsLoader;
function loadHljs() {
  return (hljsLoader ??= import('../vendor/highlight.esm.js').then((m) => m.default));
}

function el(html) {
  const t = document.createElement('template');
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

function toolLabel(name, args) {
  const summary = Object.entries(args ?? {})
    .map(([k, v]) => `${k}: ${JSON.stringify(v)}`)
    .join(', ');
  return `${name}(${summary})`;
}

export class ChatMessage extends HTMLElement {
  #answer = document.createElement('div');
  #active = document.createElement('div'); // the only block that re-renders while streaming
  #thinking = null;
  #tools = null; // outer disclosure grouping all tool calls
  #toolList = null;
  #toolCount = 0;
  #pendingTools = [];
  #pending = null; // "typing" indicator shown until the first event arrives
  #raw = '';
  #settled = 0; // count of finalized blocks whose DOM is now stable
  #lastRender = 0;

  connectedCallback() {
    const role = this.getAttribute('role') ?? 'assistant';
    this.classList.add('msg', role);
    this.#answer.className = 'answer';
    this.#active.className = 'active';
    this.#answer.append(this.#active);
    this.append(this.#answer);
    if (role === 'assistant') {
      this.#pending = el('<div class="pending"><span></span><span></span><span></span></div>');
      this.insertBefore(this.#pending, this.#answer);
    }
  }

  #clearPending() {
    this.#pending?.remove();
    this.#pending = null;
  }

  #resetAnswer() {
    this.#raw = '';
    this.#settled = 0;
    this.#active.innerHTML = '';
    this.#answer.replaceChildren(this.#active);
  }

  set text(value) {
    if (this.getAttribute('role') === 'user') {
      this.#answer.textContent = value;
    } else {
      this.#raw = value;
      this.#render();
      this.finalize();
    }
  }

  applyEvent(event) {
    this.#clearPending();
    switch (event.type) {
      case 'thinking': {
        if (!this.#thinking) {
          this.#thinking = el('<details><summary>Thinking…</summary><pre></pre></details>');
          this.insertBefore(this.#thinking, this.#answer);
        }
        this.#thinking.querySelector('pre').textContent += event.text;
        break;
      }
      case 'token': {
        this.#raw += event.text;
        if (performance.now() - this.#lastRender > 150) this.#render();
        break;
      }
      case 'tool_call': {
        // Any answer text streamed before a tool round was interstitial planning ("I'll
        // explore the codebase…"); drop it so the final answer renders clean and matches
        // what the server stores/replays.
        this.#resetAnswer();
        if (!this.#tools) {
          this.#tools = el('<details class="tools"><summary></summary><div class="tool-list"></div></details>');
          this.#toolList = this.#tools.querySelector('.tool-list');
          this.insertBefore(this.#tools, this.#answer);
        }
        this.#toolCount++;
        const item = el('<details class="tool"><summary></summary><pre></pre></details>');
        item.querySelector('summary').textContent = toolLabel(event.name, event.args);
        this.#toolList.append(item);
        if (event.result) item.querySelector('pre').textContent = event.result;
        else this.#pendingTools.push(item);
        // While streaming, the group header tracks the call in flight; finalize() sums it up.
        this.#tools.querySelector('summary').textContent = `🔧 ${toolLabel(event.name, event.args)}`;
        break;
      }
      case 'tool_result': {
        const item = this.#pendingTools.shift();
        if (item) item.querySelector('pre').textContent = event.result;
        break;
      }
      case 'references': {
        const n = event.items.length;
        const group = el('<details class="refs-group"><summary></summary><div class="refs"></div></details>');
        group.querySelector('summary').textContent = `${n} reference${n === 1 ? '' : 's'}`;
        const refs = group.querySelector('.refs');
        for (const r of event.items) {
          const link = el('<a target="_blank"></a>');
          link.textContent = `${r.path}:${r.start}-${r.end}`;
          if (r.url) link.href = r.url;
          refs.append(link);
        }
        this.append(group);
        break;
      }
      case 'error': {
        const warning = el('<div class="error"></div>');
        warning.textContent = `⚠ ${event.message}`;
        this.append(warning);
        break;
      }
    }
  }

  finalize() {
    this.#clearPending();
    this.#render();
    this.#highlight(this.#active); // settled blocks were highlighted as they settled
    if (this.#tools) {
      this.#tools.querySelector('summary').textContent =
        `🔧 ${this.#toolCount} tool call${this.#toolCount === 1 ? '' : 's'}`;
    }
    this.classList.add('done');
  }

  // Re-render only the trailing (volatile) block; settle completed blocks once so their
  // DOM stays stable — no flicker, and they highlight as soon as they're done.
  #render() {
    this.#lastRender = performance.now();
    const tokens = lexBlocks(this.#raw);
    while (this.#settled < tokens.length - 1) {
      const token = tokens[this.#settled++];
      if (token.type === 'space') continue;
      const block = document.createElement('div');
      block.innerHTML = renderMarkdown(token.raw);
      linkifyRefs(block);
      this.#highlight(block);
      this.#answer.insertBefore(block, this.#active);
    }
    const last = tokens.at(-1);
    this.#active.innerHTML = last ? renderMarkdown(last.raw) : '';
    linkifyRefs(this.#active);
  }

  async #highlight(scope) {
    const blocks = scope.querySelectorAll('pre code');
    if (!blocks.length) return;
    const hljs = await loadHljs();
    blocks.forEach((block) => hljs.highlightElement(block));
  }
}

customElements.define('chat-message', ChatMessage);
