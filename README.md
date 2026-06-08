# Code Docs
Point it at a Git repository and ask how the code works.

## Demo

[▶️ Watch the demo](docs/demo.webm) (~3:10) — click to play/download on GitHub.

## Screenshots

Point it at any GitHub repository:

![Code Docs landing — ingest a repository by URL](docs/img/landing.png)

Then ask. Answers are grounded in the actual code, with `file:line` citations and the model's reasoning shown inline:

![Chat answer with inline citations and a code walkthrough](docs/img/chat.png)

Behind every answer is a live agentic search — semantic search, `grep`, and file reads — each step inspectable:

![The agent's tool-call trace](docs/img/agent.png)

## Quick setup instructions

**Prerequisites:** [Docker](https://docs.docker.com/get-docker/) · [uv](https://docs.astral.sh/uv/getting-started/installation/) · an LLM provider; an OpenAI-compatible API key (e.g. [OpenRouter](https://openrouter.ai), no GPU) or local [Ollama](https://ollama.com).

> Migrations run automatically on first launch. Embeddings are truncated to 1536 dims (HNSW-indexed), so any embedding model with a native dimension >= 1536 works.

### 1. Configure a provider — copy `.env.example` to `.env`, pick one:

**Cloud (no GPU):**
```ini
LLM_MODEL=openai:deepseek/deepseek-v4-flash
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=sk-or-v1-...
EMBEDDING_MODEL=openai:openai/text-embedding-3-small
```

**Local (Ollama):** `ollama pull qwen3-embedding && ollama pull <chat-model>`, then:
```ini
LLM_MODEL=ollama:<chat-model>          # e.g. qwen3
EMBEDDING_MODEL=ollama:qwen3-embedding
```
Embeddings reuse `LLM_BASE_URL`/`LLM_API_KEY`; set `EMBEDDING_BASE_URL`/`EMBEDDING_API_KEY` to split them.

### 2. Run it

```bash
git clone <repo-url> code-docs-assistant && cd code-docs-assistant
cp .env.example .env && $EDITOR .env   # paste your provider config from step 1
docker compose up -d                   # app + Postgres+pgvector -> http://localhost:8000
```

Open <http://localhost:8000> and paste a GitHub URL. *(Local dev instead of the app container: `docker compose up -d db && uv sync && uv run uvicorn app.main:app`.)*

### Tests

```bash
uv run playwright install chromium   # once for the frontend (browser) tests
uv run pytest                        # backend + frontend; no Postgres/Ollama needed
```

## Architecture

![Architecture diagram](docs/architecture.svg)

**Frontend**
- HTML/CSS/vanilla-JS, no build step. I used this project as an opportunity to learn about modern web standards (Web Components, Server-Sent Events, streaming `fetch`) and see what I could do without frameworks like React.

**FastAPI container**
- LangGraph-based agent. Calls LLM chat + embedding APIs (or local models).
  - **Hybrid search.** Embedding index + full-text search, fused with Reciprocal Rank Fusion (RRF).
  - **Agentic retrieval.** Agent has tools (`grep`, `read_file`, `list_files`, `semantic_search`) for targeted exploration.
- Clones repos locally, for ingestion and for agentic retrieval.
- Streaming responses for an app-like feel. NDJSON for chat, SSE for ingest progress.

**Postgres + pgvector**
- Stores repo metadata, file chunks, chunk embeddings (HNSW-indexed), embedding metadata (path, line numbers, ...), and chat/message history.

**LLM/embedding models**
- Configurable to local Ollama or any OpenAI API-compatible cloud provider with no code changes. Tested locally with Qwen 3.6 27B + Qwen3-Embedding 8B (worked surprisingly well), and DeepSeek-V4-Flash via OpenRouter.

## Required to make production-ready
It's pretty much ready to deploy for personal use (if not exposed to the public). Could just clone to a VPS and do a docker compose up. However, no, it currently won't scale (and there's no auth/spam protection/DDoS protection).

FastAPI server
- Would want to dedup the repo-clones somehow. I.e. if there are a lot of users that are likely to clone the same repos. Store it in object storage/S3, which would take a little refactoring.
- The server itself is pretty compute-light; all the hard work is offloaded to the model APIs and DB. It should handle a lot of concurrent users.
- If storage is offloaded, the server becomes stateless, so could replicate and load-balance the container (ECS/Fargate/ALB/Route 53/etc).

Postgres
- RDS would be a fairly simple switch.
- May want to think about using a purpose-built vector DB and keeping the other data in Postgres.

LLM APIs are already built for scale (this project should be able to use any OpenAI-compatible API); may run into rate-limiting issues unless you pay up.

Protections needed
- rate-limiting and blocking of malicious users
- DDoS protection (Cloudflare)
- Authentication/Authorization

## RAG/LLM approach/decisions
LangChain/LangGraph
- Great ecosystem that simplifies implementation of agents.

LLM Models
- I designed and tested this around a local LLM served with Ollama because I didn't want to pay for tokens.
- The cheap/free models I used actually performed surprisingly well. Sonnet, Opus, GPT, Gemini, etc would likely be "better," but much more expensive.
- I chose a fairly large embedding model (8B parameters), a smaller one might do.

Agentic search
- Just embeddings aren't enough for the agent to really be able to grok the codebase. They depend on the user's prompt to match whatever the embedding model thinks is related, which isn't always the case. Hybrid search helps some.
- None of the "tools" the agent has access to can write, for safety.

Embeddings/Chunking
- Chose a simple-ish language-aware chunking (using LangChain's RecursiveCharacterTextSplitter)
- Using ASTs would probably be a better choice (would make it more efficient to update embeddings at least), but I didn't want to implement something like Cursor does with tree-sitter and Merkle-trees and all that.
- There's also a purpose-built `claude-context` MCP that would be perfect for this, but I felt it would be "cheating" to use it.

Orchestration
- Didn't really do any orchestration (i.e. didn't launch sub-agents), as I felt it would add complexity for little benefit.
- Sub-agent *could've* helped keeping context somewhat low (e.g. have a sub-agent do exploration then return a summary of its findings to the parent agent's context)
  - To avoid context explosion I throw the tool call results away (i.e. the next prompt won't see the results; I only summarize if the agent hits its step-limit), which isn't ideal.
- Sub-agents would've also helped speed things up with parallelization (not applicable to my local models, as I can only run one at a time)
- Could've picked smaller/cheaper or larger/more expensive models for different sub-agents.

Guardrails
- The agent can't "write" to the filesystem and only has access to a specific set of tools
- There's not really any guardrails on the agents output currently
- Could've implemented a classifier or "critic" LLM to decrease the chance the agent outputs "harmful" text.

Quality
- Works pretty well even with small local models

Observability
- Messages, tool calls, etc are saved in the DB
- Can also view and inspect toolcalls in the web UI

## Other decisions
FastAPI
- Chose because I'm familiar with it, and it was the right choice (allows streaming responses; LangChain/LangGraph are primarily Python libraries; the AI/ML ecosystem on Python is nice).

Postgres
- Needed to store more than just vectors and I didn't want to use two separate DBs, so chose Postgres.
- I needed to truncate the vectors produced by qwen3-embedding because PGVector doesn't support indexes on more than 2000 dimensions, but these embeddings are designed to be truncated and still be useful.

Vanilla-JS
- Just for fun and learning. If this was an actual app, and efficiency wasn't too much of a concern, I'd probably just use React, which I'm all-too-familiar with. Nevertheless, works well, and wasn't too complicated.
  - I'm not doing a build either, so nothing is minified. I guess there are some trade-offs.

## Engineering standards
There are tests for both the frontend (using Playwright) and backend (pytest). I tried to keep most stuff testable/good encapsulation/good modularity. Code coverage could be improved; purposely didn't write a lot of tests to avoid bloating the project.

## AI dev tools
Used Claude Code extensively. It's good for one-off prototypes like this. Used the normal plan -> correct plan loop, then execute plan, test, fix/modify, ...

## What would I do differently
Would've tried bringing in a purpose-built solution (e.g. `claude-context`). I'm actually pretty happy with the result as-is though (for personal use, if I don't have to scale it). I would've implemented sub-agents too.

Styling could be improved. Kept it pretty simple.
