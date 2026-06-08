# Decision log

Terse facts for the README (written in the owner's voice, not here). One bullet block per decision: what, alternatives, why.

## Database: Postgres + pgvector
- Alternatives: Chroma (embedded, simplest), Qdrant (specialized, extra container), sqlite-vec (zero infra, immature LangChain integration)
- Chose pgvector: ONE database for app state + vectors + (future) full-text hybrid search; rich metadata filtering via SQL/JSONB; LangChain `PGVector` + SQLModel both abstract it, so swapping later is cheap
- Production path: same code against RDS / Cloud SQL / Neon / Supabase
- ANN index: embeddings are Matryoshka-truncated to **1536 dims** (qwen3-embedding-8B is MRL-trained, so a prefix is a valid embedding) so pgvector can build an **HNSW** index (`vector_cosine_ops`) — its index cap is 2000 dims for `vector`. Real approximate-nearest-neighbor that scales; the planner uses exact scan only for tiny tables where it's cheaper (correct either way). `embedding_dim` is configurable; cloud models (OpenAI/Gemini) request the reduced dim natively

## LLM / embeddings: local Ollama, switchable
- qwen3.6-27b-128k (chat, tool-calling + reasoning verified) and qwen3-embedding via Ollama
- `init_chat_model`/`init_embeddings` with provider-prefixed model strings (`ollama:…`) → cloud switch is a one-line `.env` change (e.g. `anthropic:claude-…`)
- Why local-first: free iteration, privacy, demonstrates it works without API keys

## Chunking: language-aware recursive splitting, line-number metadata
- Alternatives: fixed-size (loses structure), AST/tree-sitter (best boundaries, heavy complexity, per-language maintenance)
- Chose `RecursiveCharacterTextSplitter.from_language()` — splits on class/function boundaries for ~20 languages, markdown-aware for docs; ~80% of AST's value at ~5% of the complexity
- Every chunk carries path, language, start_line, end_line → enables GitHub deep links (`#L10-L42`) and path-filtered retrieval
- chunk_size 1500 / overlap 150 (chars): roughly a function-or-two per chunk

## Hybrid retrieval (implemented)
- `semantic_search` fuses two rankings in one SQL query: pgvector cosine distance + Postgres full-text (`ts_rank` over a generated `tsvector`), combined with Reciprocal Rank Fusion (RRF, k=60)
- Why: identifier-heavy queries (`hmac.compare_digest`, `BadSignature`) score poorly on embeddings alone; lexical match covers them. Verified: for `hmac.compare_digest`, RRF promotes the actual call site to #1 over pure vector
- RRF over score-weighting: no per-method score normalization needed (cosine distance and ts_rank aren't comparable scales); rank-only fusion is robust and parameter-light
- One DB makes this a single CTE query, not a second search system to run/sync

## Owning the chunk table (vs LangChain PGVector wrapper)
- Started on `langchain_postgres.PGVector` (fast to stand up) but already needed raw SQL around it (delete-by-path, counts) — the abstraction leaked
- For hybrid search you must write a custom fusion query regardless (PGVector's similarity_search can't do RRF+FTS), so PGVector was only providing table creation + inserts — both trivial to own
- Now: a `Chunk` SQLModel table we own — `repo_id` FK with `ON DELETE CASCADE` (deleting a repo cleans its chunks automatically), `Vector(4096)` column, and a Postgres **generated** `tsvector` column (stays in sync with no trigger). One coherent data model, zero raw SQL, full referential integrity
- Still use LangChain for embeddings, splitting, and the agent — only the vector-store wrapper was dropped
- Trade-off: lost LangChain's swap-vector-DB interface; mitigated by our own thin `vectorstore` module (`add_chunks`/`search`/`delete_paths`) as the single swap point

## Static-asset caching: dev vs prod
- Buildless ES modules import each other; if the browser heuristically caches some and not others, you get stale-module breakage. In dev (`DEV=true`) the app sends `Cache-Control: no-store` so edits always load; in prod (default) StaticFiles' ETag/Last-Modified caching applies normally
- Productionizing properly would use content-hashed asset filenames (cache-forever + bust on change) — documented future work, overkill for a buildless take-home

## Migrations: Alembic
- Replaced `SQLModel.metadata.create_all` with Alembic (one baseline migration); app runs `alembic upgrade head` on startup so dev and container self-migrate
- Baseline is hand-finished from autogenerate: adds `CREATE EXTENSION vector`, the generated `tsvector` column, and its GIN index (things autogenerate doesn't infer)
- Why now: owning the schema (FK cascade, generated column, GIN index) is exactly what migrations are for; create_all can't express schema evolution

## Retrieval: seeded retrieve-then-agent (RAG + agentic, complementary)
- Every turn auto-runs hybrid `semantic_search` on the question and injects the top-6 hits as starting points (shown in the UI as a `semantic_search` call), THEN the agent verifies/expands with `grep`, `read_file`, `list_files` and can re-query `semantic_search`
- Why both, for real: embeddings give *recall on intent* — they map a fuzzy question to code by meaning, finding entry points when the user's words aren't in the source (verified: "how does it prevent tampering?" — the word "tamper" isn't in the code — RAG found `signer.py`, then read_file expanded it). Agentic tools give *precision*: exact call sites (grep), full surrounding context and verification (read_file), structure (list_files). Each covers the other's blind spot
- Pure-agentic alone underused embeddings (small models grep first); seeding guarantees RAG always contributes and is visible, and cuts agent loop iterations (faster, less context) by starting from good leads
- Single agent, no sub-agents: seeding reduces exploration, so sub-agents aren't needed. Sub-agent explorers (parallel, context-isolated) and a critic/grader are documented future work for very large repos

## Agent loop: LangChain 1.x `create_agent` (LangGraph underneath)
- Alternatives: hand-rolled ReAct loop (more control, more code), LlamaIndex
- Prebuilt loop + custom tools = small surface area; recursion_limit caps runaway loops (a real failure mode of local models); tool outputs hard-truncated (8k chars) for context discipline

## Context management
- Tool outputs truncated server-side; read_file capped at 400 lines; grep capped at 20 matches/file
- Chat history replayed as plain user/assistant text (tool noise from prior turns dropped) — keeps context small across turns
- System prompt instructs: verify with read_file before claiming, stop when evidence is sufficient
- **Auto-detected context window**: Ollama (`/api/show` effective num_ctx) and OpenRouter (`/v1/models` context_length) expose it via API; otherwise a config override or safe default. OpenAI has no such API — out of scope here (would need a static table). `CONTEXT_TOKENS` overrides and also sets Ollama's num_ctx
- **Summarization inside the agent loop** (`SummarizationMiddleware`): triggers at `window × 0.7` tokens *before each model call*, so it bounds both long conversations AND tool-output buildup within a single turn (the latter is the real overflow risk — pre-turn compaction alone wouldn't catch it). Keyed to the detected window, so it self-tunes per model: never fires on a 128K local model, engages automatically on a small API model
- **Cross-turn memory is text-only** (deliberate): prior turns are replayed to the model as their answer *text*, not their raw tool results — tool results persist in the DB for UI replay but aren't re-fed into context (that would bloat the window and summarization would just compress it back). The agent re-reads as needed; conclusions live in the answer text. *Future work:* a LangGraph checkpointer (thread per chat) for true resume-with-full-state, accepting the unbounded context growth that implies — only worth it if the product needs session-resume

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

## Visual design: "Editorial" theme
- Light, warm-paper palette with a serif display face (Fraunces) over monospace body (JetBrains Mono), single terracotta accent — chosen from four light, code-flavored mockups to avoid the generic dark-mode + emoji "AI app" look
- "Code" expressed through real choices, not decoration: monospace for file refs/chrome, an editor-gutter accent bar on active items, a syntax-tinted light code block (custom highlight.js token colors in `style.css`), `Code Docs.` wordmark with the accent on the period (no emoji)
- CSS is a single readable `style.css`: palette variables at top, then base → landing → chat → messages → code, no framework. Fonts via Google Fonts with system serif/mono fallbacks (degrades cleanly offline)

## Frontend: buildless vanilla JS
- ES modules served as static files; no bundler, no node, no framework
- Streaming UI: collapsible thinking block; tool calls collapse into one group whose header shows the live call while streaming and "N tool calls" when done (drill in for the list, again for a call's args/result); references collapse to a "N references" line — keeps long agent runs compact. Reference chips + inline links deep-link to GitHub at the ingested commit SHA (links stay valid after force-pushes)
- Inline reference links: the model already writes `path:line` in its prose, so we linkify those in-place (client-side, after markdown render) against the repo's real file list — exact-line GitHub links right where they're mentioned, no extra LLM pass. The file-list check prevents false positives (e.g. "Python 3.11" never becomes a link)
- Sticky auto-scroll: only snaps to bottom when already near it, so you can scroll up to read while the agent streams
- Multi-line composer: auto-growing textarea, Enter sends / Shift+Enter newlines
- Native-feeling navigation: `html` is dark from first paint (no white flash) and cross-document View Transitions (`@view-transition { navigation: auto }`) cross-fade between pages — one CSS rule, no JS, degrades silently where unsupported; respects prefers-reduced-motion
- Inlined initial state (no load flash): page routes (`routes/pages.py`) gather the repo/chats/messages/files and inline them as a `<script type="application/json">` blob; the client renders synchronously on first paint with zero initial fetches. Avoids the empty-shell→AJAX→pop-in flash and gives the view transition a complete page to snapshot. Stops short of full server-side markdown rendering (would duplicate the highlight/linkify pipeline in Python) — the heavy rendering stays client-side, only the data is shipped early
- Fast hydration so content paints with the shell (not after): the 156K highlighter is lazy-loaded (dynamic `import()`, only when a code block exists) instead of blocking the module graph; the rest of the graph is `modulepreload`ed so it downloads in parallel. Result: JS-rendered content is present by `domcontentloaded` rather than lagging behind the static buttons
- Named view-transition chrome: header/sidebar/composer carry `view-transition-name`s so chat→chat keeps them visually stable (morph) and only the message area transitions, instead of cross-fading identical chrome
- Syntax highlighting: highlight.js **common** bundle (156K / ~35 langs) over the full build (936K) — deliberate bloat control. linkifier skips `<pre>` so highlighting and ref-links don't clobber each other
- Block-incremental streaming render: markdown can't be naively appended (the trailing block restructures as tokens arrive: `*foo` → `*foo*`), but only the *last* top-level block is ever volatile. Use marked's own lexer for block boundaries, re-render only the trailing block each tick, and settle completed blocks once (stable DOM). Result: finished code blocks aren't recreated 6×/s (kills scrollbar flicker at the source) and highlight the moment they settle — instead of re-`innerHTML`-ing the whole answer per token

## Engineering standards followed / skipped
- Followed: lockfile (uv), ruff lint+format, typed settings, Alembic migrations, HNSW vector index, small focused tests, containerized
- Frontend tested without a Node toolchain: Playwright driven from Python under the same `pytest` runner — loads the real ES-module components in a headless browser and feeds them the events the server streams (tool grouping, references collapse, interstitial-text handling, ref-link validation). No mocks, no jsdom, no second test framework; the whole suite needs neither Postgres nor Ollama, so it's CI-ready as-is
- Skipped deliberately: CI pipeline (solo take-home), auth (single-user demo), HNSW index (4096-dim > pgvector's 2000-dim index cap; brute-force scan is fine at repo scale)
