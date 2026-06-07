import { marked } from './vendor/marked.esm.js';
import DOMPurify from './vendor/purify.es.mjs';

export function renderMarkdown(text) {
  return DOMPurify.sanitize(marked.parse(text));
}
