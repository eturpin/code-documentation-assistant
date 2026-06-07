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

export class ChatMessage extends HTMLElement {
  #answer = document.createElement('div');
  #active = document.createElement('div'); // the only block that re-renders while streaming
  #thinking = null;
  #pendingTools = [];
  #raw = '';
  #settled = 0; // count of finalized blocks whose DOM is now stable
  #lastRender = 0;

  connectedCallback() {
    this.classList.add('msg', this.getAttribute('role') ?? 'assistant');
    this.#active.className = 'active';
    this.#answer.append(this.#active);
    this.append(this.#answer);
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
        const args = Object.entries(event.args ?? {})
          .map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(', ');
        const block = el('<details><summary></summary><pre></pre></details>');
        block.querySelector('summary').textContent = `🔧 ${event.name}(${args})`;
        this.insertBefore(block, this.#answer);
        if (event.result) block.querySelector('pre').textContent = event.result;
        else this.#pendingTools.push(block);
        break;
      }
      case 'tool_result': {
        const block = this.#pendingTools.shift();
        if (block) block.querySelector('pre').textContent = event.result;
        break;
      }
      case 'references': {
        const refs = el('<div class="refs"></div>');
        for (const r of event.items) {
          const link = el('<a target="_blank"></a>');
          link.textContent = `${r.path}:${r.start}-${r.end}`;
          if (r.url) link.href = r.url;
          refs.append(link);
        }
        this.append(refs);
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
    this.#render();
    this.#highlight(this.#active); // settled blocks were highlighted as they settled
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
