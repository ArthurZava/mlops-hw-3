import asyncio
import json
import os
from time import perf_counter
from uuid import UUID, uuid4

import anyio
import httpx
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app import agent, model, retrieval
from app.auth import current_user
from app.config import config
from app.db import connect


app = FastAPI(title="Поддержка NimbusDesk")


class Message(BaseModel, extra="forbid"):
    session: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=2000)


class Fact(BaseModel):
    value: str = Field(min_length=1, max_length=500)


def event(name, data):
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def elapsed(start):
    return round(1000 * (perf_counter() - start), 2)


async def begin(conn, user, session, question=None):
    request_id = str(uuid4())
    await conn.execute(
        """INSERT INTO requests (request_id, user_id, session, question, config)
           VALUES (%s, %s, %s, %s, %s)""",
        (request_id, user, session, question, Jsonb(config)),
    )
    return request_id


async def finish(conn, request_id, status, start, trace, answer=None, ttft=None):
    await conn.execute(
        """UPDATE requests SET status=%s, duration_ms=%s, trace=%s, answer=%s, ttft_ms=%s
           WHERE request_id=%s""",
        (status, elapsed(start), Jsonb(trace), answer, ttft, request_id),
    )


async def stream(body, user, auth, start):
    async with connect() as conn:
        rid = await begin(conn, user, body.session, body.text)
        trace = {}
        status, text, ttft = "cancelled", "", None
        try:
            async with asyncio.timeout(config["timeout"]):
                yield event("start", {"request_id": rid})
                await conn.execute("SELECT pg_advisory_lock(hashtext(%s))", (user + ":" + body.session,))
                context = await agent.prepare(conn, user, body.session, body.text, auth, trace)
                trace["history_size"] = len(context["history"])
                async for chunk in model.answer(context):
                    if ttft is None and chunk.strip():
                        ttft = elapsed(start)
                    text += chunk
                    yield event("text", {"text": chunk})
                if ttft is None:
                    raise RuntimeError("Модель не вернула текст")
                proposal = trace["tools"].get("create_ticket")
                async with conn.transaction():
                    if proposal:
                        await agent.save_draft(conn, user, body.session, proposal)
                    await finish(conn, rid, "completed", start, trace, text, ttft)
                status = "completed"
                if proposal:
                    yield event("proposal", proposal)
        except (TimeoutError, httpx.HTTPError, psycopg.Error, ValueError, RuntimeError, KeyError, TypeError) as exc:
            status = "failed"
            trace["error"] = str(exc) if type(exc) in (ValueError, RuntimeError) else type(exc).__name__
        finally:
            if status != "completed":
                with anyio.CancelScope(shield=True):
                    async with connect() as writer:
                        await finish(writer, rid, status, start, trace, ttft=ttft)
        yield event("finish", {"status": status, "error": trace.get("error")})


@app.post("/chat")
async def chat(body: Message, user=Depends(current_user), authorization: str = Header()):
    return StreamingResponse(
        stream(body, user, authorization, perf_counter()), media_type="text/event-stream"
    )


@app.get("/requests/{request_id}")
async def request_info(request_id: UUID, user=Depends(current_user)):
    async with connect() as conn:
        cur = await conn.execute(
            "SELECT * FROM requests WHERE request_id=%s AND user_id=%s", (request_id, user)
        )
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Запрос не найден")
    return row


@app.put("/memory/{key}")
async def remember(key: str, fact: Fact, user=Depends(current_user)):
    async with connect() as conn:
        version = await retrieval.remember(conn, user, key, fact.value)
    return {"key": key, "version": version}


@app.delete("/memory/{key}")
async def forget(key: str, user=Depends(current_user), x_stale_index: str = Header("")):
    stale = os.getenv("LAB") == "1" and x_stale_index == "1"
    async with connect() as conn:
        deleted = await retrieval.forget(conn, user, key, stale_index=stale)
    return {"deleted": deleted}


@app.post("/confirm/{proposal_id}")
async def confirm(
    proposal_id: UUID, user=Depends(current_user),
    authorization: str = Header(), x_lose_response: str = Header(""),
):
    start = perf_counter()
    async with connect() as conn:
        cur = await conn.execute(
            """UPDATE proposals SET status='confirmed'
               WHERE proposal_id=%s AND user_id=%s AND status IN ('pending','confirmed')
               RETURNING session, draft""",
            (proposal_id, user),
        )
        proposal = await cur.fetchone()
        if not proposal:
            raise HTTPException(404, "Предложение недоступно или заменено")
        rid = await begin(conn, user, proposal["session"])
        trace = {}
        try:
            ticket = await agent.create_ticket(
                authorization, proposal_id, proposal["draft"], trace, x_lose_response == "1"
            )
        except (httpx.HTTPError, ValueError) as exc:
            trace["error"] = type(exc).__name__
            await finish(conn, rid, "failed", start, trace)
            raise HTTPException(502, {"request_id": rid, "error": trace["error"]}) from exc
        await finish(conn, rid, "completed", start, trace)
        return {"request_id": rid, "ticket": ticket}
