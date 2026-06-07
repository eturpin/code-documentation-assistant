// Turns `path/to/file.ext:start-end` mentions in rendered answers into links to the
// repo at the ingested commit. Validated against the repo's real file list so prose
// like "Python 3.11" never becomes a bogus link.

export const refConfig = { repoUrl: '', headSha: '', files: new Set() };

const REF = /([\w.\-/]+\.[A-Za-z][\w]*)(?::(\d+)(?:-(\d+))?)?/g;

function githubUrl(path, start, end) {
  let url = `${refConfig.repoUrl}/blob/${refConfig.headSha}/${path}`;
  if (start) url += `#L${start}${end ? `-L${end}` : ''}`;
  return url;
}

export function linkifyRefs(root) {
  if (!refConfig.repoUrl || !refConfig.files.size) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) {
    // skip existing links and fenced code blocks (the latter get syntax-highlighted)
    if (!walker.currentNode.parentElement.closest('a, pre')) nodes.push(walker.currentNode);
  }
  nodes.forEach(replaceInNode);
}

function replaceInNode(node) {
  const text = node.nodeValue;
  const frag = document.createDocumentFragment();
  let last = 0;
  for (const m of text.matchAll(REF)) {
    const [full, path, start, end] = m;
    if (!refConfig.files.has(path)) continue;
    if (m.index > last) frag.append(text.slice(last, m.index));
    const link = document.createElement('a');
    link.href = githubUrl(path, start, end);
    link.target = '_blank';
    link.className = 'ref-link';
    link.textContent = full;
    frag.append(link);
    last = m.index + full.length;
  }
  if (last === 0) return;
  if (last < text.length) frag.append(text.slice(last));
  node.replaceWith(frag);
}
