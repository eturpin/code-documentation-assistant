import json
import logging
import re
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langgraph.errors import GraphRecursionError
from pydantic import BaseModel
from sqlmodel import Session, delete, select
from starlette.concurrency import run_in_threadpool

from ..agent import build_agent
from ..config import settings
from ..db import Chat, Message, Repo, engine, get_session
from ..ingest import repo_dir
from ..llm import chat_model
from ..vectorstore import format_chunks, search

SEED_K = 6

router = APIRouter(prefix="/api/chats")
log = logging.getLogger("app.chat")

SEARCH_HEADER = re.compile(r"^=== (.+?):(\d+)-(\d+) ===$", re.MULTILINE)
READ_HEADER = re.compile(r"^(.+?) \(lines (\d+)-(\d+) of \d+\)")


class ChatIn(BaseModel):
    repo_id: int


class MessageIn(BaseModel):
    content: str


@router.post("")
def create_chat(body: ChatIn, session: Session = Depends(get_session)):
    if session.get(Repo, body.repo_id) is None:
        raise HTTPException(404, "Repository not found")
    chat = Chat(repo_id=body.repo_id)
    session.add(chat)
    session.commit()
    session.refresh(chat)
    return chat


@router.get("")
def list_chats(repo_id: int | None = None, session: Session = Depends(get_session)):
    query = select(Chat).order_by(Chat.created_at.desc())
    if repo_id is not None:
        query = query.where(Chat.repo_id == repo_id)
    return session.exec(query).all()


@router.get("/{chat_id}")
def get_chat(chat_id: int, session: Session = Depends(get_session)):
    chat = session.get(Chat, chat_id)
    if chat is None:
        raise HTTPException(404, "Chat not found")
    messages = session.exec(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.created_at)
    ).all()
    return {"chat": chat, "messages": messages}


@router.delete("/{chat_id}")
def delete_chat(chat_id: int, session: Session = Depends(get_session)):
    chat = session.get(Chat, chat_id)
    if chat is None:
        raise HTTPException(404, "Chat not found")
    session.exec(delete(Message).where(Message.chat_id == chat_id))
    session.delete(chat)
    session.commit()
    return {"ok": True}


def _refs_from_tool(name: str, args: dict, result: str) -> list[dict]:
    if name == "semantic_search":
        return [
            {"path": m[1], "start": int(m[2]), "end": int(m[3])}
            for m in SEARCH_HEADER.finditer(result)
        ]
    if name == "read_file" and (m := READ_HEADER.match(result)):
        return [{"path": m[1], "start": int(m[2]), "end": int(m[3])}]
    return []


def _with_urls(repo: Repo, refs: list[dict]) -> list[dict]:
    for ref in refs:
        if "github.com" in repo.url:
            ref["url"] = (
                f"{repo.url}/blob/{repo.head_sha}/{ref['path']}#L{ref['start']}-L{ref['end']}"
            )
    return refs


def _line(event: dict) -> str:
    return json.dumps(event) + "\n"


def _partial_summary(question: str, tool_events: list[dict]) -> str:
    """Best-effort wrap-up when a turn runs out of steps. A no-tools model call distills the
    evidence gathered so far into a partial answer + open threads, so it's saved as real
    content (not an empty turn) and a follow-up "continue" resumes with context."""
    activity = "\n".join(
        f"- {t['name']}({t['args'].get('query') or t['args'].get('path') or t['args'].get('pattern') or ''})"
        f" -> {t.get('result', '')[:400]}"
        for t in tool_events
    ) or "(no tools completed)"
    return chat_model().invoke(
        [
            {
                "role": "system",
                "content": "A code-documentation agent ran out of tool-call steps mid-task. "
                "Using only the evidence below, give the best partial answer you can, then a "
                "'— Still to investigate:' list of concrete next steps. Be concise.",
            },
            {"role": "user", "content": f"Question: {question}\n\nTools already run:\n{activity}"},
        ]
    ).text


@router.post("/{chat_id}/messages")
async def send_message(chat_id: int, body: MessageIn):
    with Session(engine, expire_on_commit=False) as session:
        chat = session.get(Chat, chat_id)
        if chat is None:
            raise HTTPException(404, "Chat not found")
        repo = session.get(Repo, chat.repo_id)
        if repo.status != "ready":
            raise HTTPException(409, f"Repository is not ready (status: {repo.status})")
        if not repo_dir(repo).exists():
            raise HTTPException(
                409, "Repository clone is missing on this server — use ↻ to re-ingest it"
            )
        history = [
            {"role": m.role, "content": m.content}
            for m in session.exec(
                select(Message).where(Message.chat_id == chat_id).order_by(Message.created_at)
            )
            if m.content  # skip turns that ended with no text (e.g. hit the step limit)
        ]
        if chat.title == "New chat":
            chat.title = body.content[:60]
            session.add(chat)
        session.add(Message(chat_id=chat_id, role="user", content=body.content))
        session.commit()

    agent = build_agent(repo)

    async def generate():
        thinking, tool_events, refs, seen = [], [], [], set()
        answer = ""
        usage = {"input_tokens": 0, "output_tokens": 0}
        start = time.monotonic()

        def add_refs(name, args, result):
            for ref in _refs_from_tool(name, args, result):
                key = (ref["path"], ref["start"], ref["end"])
                if key not in seen:
                    seen.add(key)
                    refs.append(ref)

        # Seed the agent with semantic-search hits so RAG always contributes. Emit the
        # tool_call up front so the UI shows it immediately during the embed (a few
        # hundred ms, longer on first use), then run the search and emit its result.
        seed_args = {"query": body.content}
        yield _line({"type": "tool_call", "name": "semantic_search", "args": seed_args})
        seed = await run_in_threadpool(search, repo.id, body.content, SEED_K)
        seed_text = format_chunks(seed) if seed else "No results."
        yield _line({"type": "tool_result", "name": "semantic_search", "result": seed_text[:1500]})
        tool_events.append(
            {"id": "seed", "name": "semantic_search", "args": seed_args, "result": seed_text[:1500]}
        )
        add_refs("semantic_search", seed_args, seed_text)
        question = body.content
        if seed:
            question = (
                f"{body.content}\n\n[Semantic search already found these excerpts for this "
                f"question — use them as starting points, then verify and expand with your "
                f"tools]\n{seed_text}"
            )
        messages = [*history, {"role": "user", "content": question}]

        try:
            async for mode, payload in agent.astream(
                {"messages": messages},
                stream_mode=["messages", "updates"],
                config={"recursion_limit": settings.agent_recursion_limit},
            ):
                if mode == "messages":
                    chunk, _ = payload
                    if not isinstance(chunk, AIMessageChunk):
                        continue
                    think = chunk.additional_kwargs.get("reasoning_content")
                    if think:
                        thinking.append(think)
                        yield _line({"type": "thinking", "text": think})
                    if chunk.text:
                        yield _line({"type": "token", "text": chunk.text})
                    continue
                for update in payload.values():
                    for msg in (update or {}).get("messages", []):
                        if isinstance(msg, AIMessage) and msg.usage_metadata:
                            usage["input_tokens"] += msg.usage_metadata["input_tokens"]
                            usage["output_tokens"] += msg.usage_metadata["output_tokens"]
                        if isinstance(msg, AIMessage) and msg.tool_calls:
                            for call in msg.tool_calls:
                                yield _line(
                                    {
                                        "type": "tool_call",
                                        "name": call["name"],
                                        "args": call["args"],
                                    }
                                )
                                tool_events.append(
                                    {"id": call["id"], "name": call["name"], "args": call["args"]}
                                )
                        elif isinstance(msg, AIMessage):
                            answer = msg.text
                        elif isinstance(msg, ToolMessage):
                            result = str(msg.content)
                            yield _line(
                                {"type": "tool_result", "name": msg.name, "result": result[:1500]}
                            )
                            call = next(
                                (t for t in tool_events if t.get("id") == msg.tool_call_id), {}
                            )
                            call["result"] = result[:1500]
                            add_refs(msg.name, call.get("args", {}), result)
        except GraphRecursionError:
            yield _line(
                {
                    "type": "error",
                    "message": "Hit the step limit — summarizing findings so you can continue.",
                }
            )
            answer = await run_in_threadpool(_partial_summary, body.content, tool_events)
            yield _line({"type": "token", "text": answer})
        except Exception as e:
            yield _line({"type": "error", "message": str(e)[:500]})

        _with_urls(repo, refs)
        if refs:
            yield _line({"type": "references", "items": refs})

        events = []
        if thinking:
            events.append({"type": "thinking", "text": "".join(thinking)})
        events.extend(
            {
                "type": "tool_call",
                "name": t["name"],
                "args": t["args"],
                "result": t.get("result", ""),
            }
            for t in tool_events
        )
        if refs:
            events.append({"type": "references", "items": refs})
        log.info(
            "chat=%s tool_calls=%s tokens_in=%s tokens_out=%s duration=%.1fs",
            chat_id,
            len(tool_events),
            usage["input_tokens"],
            usage["output_tokens"],
            time.monotonic() - start,
        )
        with Session(engine) as session:
            message = Message(chat_id=chat_id, role="assistant", content=answer, events=events)
            session.add(message)
            session.commit()
            session.refresh(message)
        yield _line({"type": "done", "message_id": message.id})

    return StreamingResponse(generate(), media_type="application/x-ndjson")
