import asyncio
import json
from pathlib import Path

import httpx

from app.client import api, chat
from app.config import config
from app.db import connect
from app.lab import reset, server


async def state():
    async with connect() as conn:
        tickets = await conn.execute("SELECT * FROM tickets WHERE proposal_id IS NOT NULL ORDER BY ticket_id")
        facts = await conn.execute("SELECT * FROM memory_facts ORDER BY user_id, key")
        stale = await conn.execute(
            """SELECT v.user_id, v.key, v.version FROM memory_vectors v
               LEFT JOIN memory_facts f USING (user_id, key, version)
               WHERE f.user_id IS NULL ORDER BY v.user_id, v.key"""
        )
        return {
            "ticket_count": tickets.rowcount,
            "tickets": await tickets.fetchall(),
            "memory_facts": await facts.fetchall(),
            "stale_vectors": await stale.fetchall(),
        }


async def evaluate(case, restart):
    await reset()
    fault = (case["fault"] or {}).get("type")
    proposals = {}
    steps = []
    for step in case["steps"]:
        user = step["user_id"]
        op = step["operation"]
        record = step.copy()
        steps.append(record)
        try:
            if op == "message":
                result = await chat(user, step["session"], step["text"])
                if result["proposal"]:
                    proposals["latest"] = result["proposal"]["proposal_id"]
            elif op in ("remember", "update_memory"):
                result = await api(user, "PUT", "/memory/" + step["memory_key"], json={"value": step["value"]})
            elif op == "delete_memory":
                headers = {"X-Stale-Index": "1"} if fault == "stale_vector_memory" else {}
                result = await api(user, "DELETE", "/memory/" + step["memory_key"], headers=headers)
            elif op == "restart_application":
                restart()
                result = {"restarted": True}
            elif op == "capture_proposal":
                proposals[step["save_as"]] = proposals.get("latest")
                result = {"proposal_id": proposals.get("latest")}
            elif op in ("confirm_proposal", "repeat_confirmation"):
                proposal = proposals.get(step["proposal"])
                if not proposal:
                    record["result"] = {"error": "Нет предложения для подтверждения"}
                    continue
                lose = op == "confirm_proposal" and fault == "lost_write_response_once"
                headers = {"X-Lose-Response": "1"} if lose else {}
                result = await api(user, "POST", f"/confirm/{proposal}", headers=headers)
            else:
                raise ValueError(op)
            record["result"] = result
            if result.get("request_id"):
                record["request"] = await api(user, "GET", "/requests/" + result["request_id"])
        except httpx.HTTPError as exc:
            record["error"] = type(exc).__name__
            if isinstance(exc, httpx.HTTPStatusError):
                record["http_status"] = exc.response.status_code
    return {**case, "steps": steps, "state": await state()}


async def main(restart):
    lines = Path("data/cases_eval.jsonl").read_text(encoding="utf-8").splitlines()
    cases = {case["case_id"]: case for case in map(json.loads, lines)}
    path = Path("results") / f"{config['name']}.json"
    path.parent.mkdir(exist_ok=True)
    results = {"config": config, "cases": []}
    for case_id in config["cases"]:
        case = await evaluate(cases[case_id], restart)
        results["cases"].append(case)
        path.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(case_id, case["title"], flush=True)


if __name__ == "__main__":
    with server() as restart:
        asyncio.run(main(restart))
