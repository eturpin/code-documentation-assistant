import { marked } from './vendor/marked.esm.js';
import DOMPurify from './vendor/purify.es.mjs';

export function renderMarkdown(text) {
  return DOMPurify.sanitize(marked.parse(text));
}

// Top-level markdown blocks; all but the last are stable as more text streams in.
export function lexBlocks(text) {
  return marked.lexer(text);
}
