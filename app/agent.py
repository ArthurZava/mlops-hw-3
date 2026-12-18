import os
import re
from uuid import uuid4

import httpx
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from app import model, retrieval
from app.config import config
from app.contracts import Account, Status, Ticket, TicketDraft
from app.limits import compare_limit


class Fragment(BaseModel):
    document_id: str
    version: int
    chunk_id: int
    title: str
    text: str
    score: float


class FilteredNote(BaseModel):
    document_id: str
    version: int
    reason: str


class SearchResult(BaseModel):
    sources: list[Fragment]
    filtered: list[FilteredNote]
    selected: list[str]


def domain_client(auth):
    return httpx.AsyncClient(
        base_url=os.environ["DOMAIN_URL"], headers={"Authorization": auth}, timeout=10
    )


async def read_api(client, path, schema):
    response = await client.get(path)
    if response.status_code == 404:
        return {"error": "Не найдено или нет доступа"}
    return schema.model_validate(response.raise_for_status().json()).model_dump()


async def prepare(conn, user, session, question, auth, trace):
    cur = await conn.execute(
        """SELECT question, answer FROM requests r
           WHERE user_id = %s AND session = %s AND status = 'completed'
             AND question IS NOT NULL
             AND NOT EXISTS (
                 SELECT FROM jsonb_array_elements(r.trace->'memory') AS m
                 WHERE NOT EXISTS (
                     SELECT FROM memory_facts f WHERE f.user_id = r.user_id
                     AND f.key = m->>'key' AND f.value = m->>'value'
                 )
             )
           ORDER BY started_at DESC LIMIT %s""",
        (user, session, config["history"]),
    )
    history = (await cur.fetchall())[::-1]
    plan = await model.plan(question, history)
    trace["plan"] = plan.model_dump()
    actions = plan.actions.copy()
    if "get_service_status" in actions and "get_account" not in actions:
        actions.insert(0, "get_account")
    if len(actions) > config["max_tools"] or len(actions) != len(set(actions)):
        raise ValueError("Превышен лимит действий или инструмент запрошен повторно")

    tools = trace["tools"] = {}
    memory = trace["memory"] = await retrieval.recall(conn, user, question)
    async with domain_client(auth) as client:
        for name in actions:
            if name == "search_knowledge":
                found = await retrieval.search(conn, question, config)
                sources = found["sources"]
                selected = await model.select(question, history, sources) if sources else []
                result = SearchResult(**found, selected=selected).model_dump()
            elif name == "get_account":
                result = await read_api(client, "/account", Account)
            elif name == "get_service_status":
                if not plan.service_id:
                    raise ValueError("Нужно уточнить сервис")
                result = await read_api(client, f"/status/{plan.service_id}", Status)
            elif name == "get_ticket":
                if not re.fullmatch(r"T[0-9]+", plan.ticket_id):
                    raise ValueError("Нужен номер обращения")
                result = await read_api(client, f"/tickets/{plan.ticket_id}", Ticket)
            elif name == "create_ticket":
                draft = TicketDraft(
                    service_id=plan.service_id, subject=plan.subject,
                    description=plan.description or question, priority=plan.priority,
                )
                result = {"proposal_id": str(uuid4()), **draft.model_dump()}
            else:
                raise ValueError("Неизвестный инструмент")
            tools[name] = result
    context = {"history": history, "memory": memory, "tools": tools, "question": question}
    if comparison := compare_limit(question, tools):
        context["comparison"] = trace["comparison"] = comparison
    return context


async def save_draft(conn, user, session, proposal):
    await conn.execute(
        """UPDATE proposals SET status = 'obsolete'
           WHERE user_id = %s AND session = %s AND status = 'pending'""",
        (user, session),
    )
    draft = {k: v for k, v in proposal.items() if k != "proposal_id"}
    await conn.execute(
        "INSERT INTO proposals (proposal_id, user_id, session, draft) VALUES (%s, %s, %s, %s)",
        (proposal["proposal_id"], user, session, Jsonb(draft)),
    )


async def create_ticket(auth, proposal_id, draft, trace, lose_response):
    headers = {"X-Service-Key": os.environ["SERVICE_KEY"]}
    if lose_response and os.getenv("LAB") == "1":
        headers["X-Lose-Response"] = "1"
    payload = {"proposal_id": str(proposal_id), **draft}
    trace["proposal_id"] = str(proposal_id)
    trace["attempts"] = []
    async with domain_client(auth) as client:
        for attempt in range(2):
            try:
                response = await client.post("/tickets", headers=headers, json=payload)
                ticket = Ticket.model_validate(response.raise_for_status().json()).model_dump()
                trace["attempts"].append({"status": response.status_code, "ticket_id": ticket["ticket_id"]})
                trace["tools"] = {"create_ticket": ticket}
                return ticket
            except httpx.TransportError as exc:
                trace["attempts"].append({"error": type(exc).__name__})
                if attempt:
                    raise
