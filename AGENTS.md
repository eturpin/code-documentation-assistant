# Code Docs Assistant — agent guide

Web app that ingests a GitHub repo and answers questions about it via an agentic RAG chat.

## Stack
- FastAPI + SQLModel + Postgres/pgvector (one DB: app tables, vectors, everything). LangChain 1.x / LangGraph agent. Ollama models by default, switchable via `.env`.
- Frontend: buildless vanilla-JS ES modules in `web/`, served by FastAPI. No node toolchain.
- Tooling: `uv` (run things with `uv run …`), `ruff check && ruff format` before committing.

## Layout
- `app/config.py` — all settings (pydantic-settings, `.env` overridable)
- `app/db.py` — SQLModel tables: Repo, Chat, Message
- `app/gitops.py` — git subprocess wrappers (clone, pull, ls-files, diff)
- `app/chunking.py` — language-aware splitting, line-number metadata
- `app/ingest.py` — pipeline: clone → chunk → embed; full + incremental (`refresh`)
- `app/vectorstore.py` — PGVector per repo (`repo-{id}` collection)
- `app/tools.py` — the agent's read-only tools; ALL repo access goes through `safe_path`
- `app/agent.py` — system prompt + `create_agent`
- `app/routes/` — repos (ingest + SSE progress), chats (NDJSON streaming)

## Dev loop
- `docker compose up -d db`, then `uv run uvicorn app.main:app --reload --reload-dir app`
  (`--reload-dir` matters: watching cwd means clones landing in `data/` restart the
  server mid-ingest, killing background ingestion)
- `uv run pytest` — keep the suite small; test real logic, not framework plumbing

## Conventions (do not drift)
- Minimal comments — code should read without them; comment only the non-obvious
- Few tests, high value (chunking, incremental-diff logic, tool safety)
- No new dependencies without strong justification
- Agent tools stay read-only and path-confined; never expose a shell
- Keep modules flat and small; don't add abstraction layers speculatively
- `external_docs_do_not_commit/` and `data/` are never committed
