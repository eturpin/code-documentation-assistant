# Decision log

Terse facts for the README (written in the owner's voice, not here). One bullet block per decision: what, alternatives, why.

## Database: Postgres + pgvector
- Alternatives: Chroma (embedded, simplest), Qdrant (specialized, extra container), sqlite-vec (zero infra, immature LangChain integration)
- Chose pgvector: ONE database for app state + vectors + (future) full-text hybrid search; rich metadata filtering via SQL/JSONB; LangChain `PGVector` + SQLModel both abstract it, so swapping later is cheap
- Production path: same code against RDS / Cloud SQL / Neon / Supabase
- Known limit: no HNSW index created (qwen3-embedding = 4096 dims > pgvector's 2000-dim index cap); brute-force scan is fine at repo scale; at production scale, truncate matryoshka embeddings to ≤2000 dims and add HNSW

## LLM / embeddings: local Ollama, switchable
- qwen3.6-27b-128k (chat, tool-calling + reasoning verified) and qwen3-embedding via Ollama
- `init_chat_model`/`init_embeddings` with provider-prefixed model strings (`ollama:…`) → cloud switch is a one-line `.env` change (e.g. `anthropic:claude-…`)
- Why local-first: free iteration, privacy, demonstrates it works without API keys

## Chunking: language-aware recursive splitting, line-number metadata
- Alternatives: fixed-size (loses structure), AST/tree-sitter (best boundaries, heavy complexity, per-language maintenance)
- Chose `RecursiveCharacterTextSplitter.from_language()` — splits on class/function boundaries for ~20 languages, markdown-aware for docs; ~80% of AST's value at ~5% of the complexity
- Every chunk carries path, language, start_line, end_line → enables GitHub deep links (`#L10-L42`) and path-filtered retrieval
- chunk_size 1500 / overlap 150 (chars): roughly a function-or-two per chunk

## Planned: hybrid retrieval (committed, not yet built)
- Combine pgvector cosine distance with Postgres full-text rank (tsvector + RRF or weighted sum) in one SQL query
- Why: identifier-heavy queries (`get_signature`, `HMACAlgorithm`) score poorly on embeddings alone; BM25-style lexical match covers them; one-DB choice makes this a single query, not a second system

## Retrieval: agentic RAG, not single-shot RAG
- The agent decides how to look things up: `semantic_search` (vector, with path-prefix narrowing + k broadening), `grep` (ripgrep, exact identifiers), `read_file` (line-ranged), `list_files`
- Why: code questions often need exact-match + structure traversal, which pure embedding search does poorly; the verify-with-read_file step grounds answers and kills hallucinated line numbers
- Sub-agent explorers and a critic/grader considered → documented future work (over-engineering risk for take-home scope)

## Agent loop: LangChain 1.x `create_agent` (LangGraph underneath)
- Alternatives: hand-rolled ReAct loop (more control, more code), LlamaIndex
- Prebuilt loop + custom tools = small surface area; recursion_limit caps runaway loops (a real failure mode of local models); tool outputs hard-truncated (8k chars) for context discipline

## Context management
- Tool outputs truncated server-side; read_file capped at 400 lines; grep capped at 20 matches/file
- Chat history replayed as plain user/assistant text (tool noise from prior turns dropped) — keeps context small across turns
- System prompt instructs: verify with read_file before claiming, stop when evidence is sufficient

## Guardrails / safety
- Agent tools are read-only; no shell access (grep is a wrapped `rg` with fixed args, not `sh -c`)
- `safe_path()` resolves and confines every file access to the clone root (symlink/.. escape blocked)
- Only `https://` clone URLs; `GIT_TERMINAL_PROMPT=0` (no credential prompts); git ops have timeouts
- Repo content treated as untrusted: system prompt forbids following instructions found in files (prompt-injection defense); scope limited to repo questions
- Secrets via env only; DB creds never in code

## Ingestion: SSE progress, DB-backed
- POST returns repo row; background task ingests; client subscribes to SSE
- SSE generator polls the repo row (status/progress columns) — simple, restart-safe, multi-client; production swap: Postgres LISTEN/NOTIFY or Redis pub/sub
- Chat streaming: NDJSON over a POST fetch stream (EventSource only supports GET); event types: thinking / token / tool_call / tool_result / references / done / error

## Incremental re-ingest (no Merkle trees)
- Store HEAD SHA at ingest; on refresh: `git pull --ff-only` + `git diff --name-status old new`
- Delete chunks for changed/deleted paths (SQL on JSONB metadata), re-embed only changed/added files
- Git already is the content-addressed change tracker — ~30 lines total

## Files indexed
- `git ls-files` (tracked files only — .gitignore respected for free), skip lockfiles/minified/maps, skip >1 MB, skip non-UTF-8 (binary)

## Frontend: buildless vanilla JS
- ES modules served as static files; no bundler, no node, no framework
- Streaming UI: collapsible thinking + tool-call blocks, reference chips deep-linking to GitHub at the ingested commit SHA (links stay valid after force-pushes)

## Engineering standards followed / skipped
- Followed: lockfile (uv), ruff lint+format, typed settings, small focused tests, containerized
- Skipped deliberately: CI pipeline (solo take-home), migrations/Alembic (create_all is fine pre-prod), auth (single-user demo), HNSW index (scale doesn't warrant)
