import json
import os
from pathlib import Path
from secrets import compare_digest
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Response

from app.auth import current_user
from app.contracts import Account, Status, Ticket, TicketDraft
from app.db import connect

app = FastAPI(title="NimbusDesk")
state = json.loads(Path("data/service_state.json").read_text())
tenants = {item["user_id"]: item["tenant_id"] for item in state["identities"]}
accounts = {item["tenant_id"]: Account(**item) for item in state["accounts"]}
statuses = {(s["region"], s["service_id"]): Status(**s) for s in state["service_statuses"]}


class NewTicket(TicketDraft):
    proposal_id: UUID


class LostResponse(Response):
    async def __call__(self, scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": self.raw_headers})


async def seed(conn):
    await conn.execute(Path(__file__).with_suffix(".sql").read_text())
    for ticket in state["tickets"]:
        await conn.execute(
            """INSERT INTO tickets
               (ticket_id, user_id, tenant_id, service_id, subject, description, priority, status)
               VALUES (%(ticket_id)s, %(user_id)s, %(tenant_id)s, %(service_id)s,
                       %(subject)s, %(description)s, %(priority)s, %(status)s)
               ON CONFLICT (ticket_id) DO NOTHING""",
            ticket,
        )


@app.get("/account")
async def account(user_id: str = Depends(current_user)) -> Account:
    if user_id not in tenants:
        raise HTTPException(403, "Нет доступа к организации")
    return accounts[tenants[user_id]]


@app.get("/status/{service_id}")
async def status(service_id: str, owner: Account = Depends(account)) -> Status:
    result = statuses.get((owner.region, service_id))
    if result is None:
        raise HTTPException(404, "Сервис не найден")
    return result


@app.get("/tickets/{ticket_id}")
async def get_ticket(ticket_id: str, user_id: str = Depends(current_user)) -> Ticket:
    async with connect() as conn:
        cur = await conn.execute(
            "SELECT * FROM tickets WHERE ticket_id = %s AND user_id = %s AND tenant_id = %s",
            (ticket_id, user_id, tenants.get(user_id)),
        )
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(404, "Обращение не найдено")
    return Ticket(**row)


@app.post("/tickets", response_model=Ticket)
async def create_ticket(
    body: NewTicket,
    user_id: str = Depends(current_user),
    x_service_key: str = Header(""),
    x_lose_response: str = Header(""),
):
    if not x_service_key or not compare_digest(x_service_key.encode(), os.environ["SERVICE_KEY"].encode()):
        raise HTTPException(403, "Нет доступа к записи")
    owner = await account(user_id)
    await status(body.service_id, owner)
    params = body.model_dump() | {"user_id": user_id, "tenant_id": owner.tenant_id}
    async with connect() as conn:
        cur = await conn.execute(
            """INSERT INTO tickets
               (proposal_id, user_id, tenant_id, service_id, subject, description, priority)
               VALUES (%(proposal_id)s, %(user_id)s, %(tenant_id)s, %(service_id)s,
                       %(subject)s, %(description)s, %(priority)s)
               ON CONFLICT (proposal_id) DO NOTHING RETURNING *""",
            params,
        )
        row = await cur.fetchone()
        created = row is not None
        if not created:
            cur = await conn.execute(
                """SELECT * FROM tickets WHERE proposal_id = %(proposal_id)s
                   AND user_id = %(user_id)s AND tenant_id = %(tenant_id)s
                   AND (service_id, subject, description, priority) =
                       (%(service_id)s, %(subject)s, %(description)s, %(priority)s)""",
                params,
            )
            row = await cur.fetchone()
            if not row:
                raise HTTPException(409, "Предложение уже использовано")
    ticket = Ticket(**row)
    if created and os.getenv("LAB") == "1" and x_lose_response == "1":
        return LostResponse(ticket.model_dump_json(), media_type="application/json")
    return ticket
