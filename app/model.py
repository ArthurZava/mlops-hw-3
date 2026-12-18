import json
import os
import re
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel

from app.config import config


url = os.environ["OLLAMA_URL"].rstrip("/")
planner = Path("app/plan.txt").read_text()
selector = Path("app/select.txt").read_text()
instruction = Path("app/answer.txt").read_text()
citation = re.compile(r"\[\s*(?:\d+|document_id\b[^\]]*|[\w.-]+:\s*v\d+)\s*\]", re.I)


class Plan(BaseModel, extra="forbid"):
    actions: list[Literal["search_knowledge", "get_account", "get_service_status", "get_ticket", "create_ticket"]]
    service_id: Literal["", "upload", "search", "auth"]
    ticket_id: str
    subject: str
    description: str = ""
    priority: Literal["P2", "P3"] = "P2"


class Selection(BaseModel, extra="forbid"):
    subject: str
    documents: list[str]


async def embed(texts):
    async with httpx.AsyncClient(timeout=config["timeout"]) as client:
        response = await client.post(
            url + "/api/embed", json={"model": config["embedding"], "input": texts}
        )
        return response.raise_for_status().json()["embeddings"]


def payload(system, data):
    return {
        "model": config["model"],
        "think": False,
        "options": {"temperature": config["temperature"], "num_predict": config["max_tokens"], "num_ctx": 4096},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ],
    }


async def structured(prompt, data, schema):
    body = payload(prompt, data)
    body.update(format=schema.model_json_schema(), stream=False)
    async with httpx.AsyncClient(timeout=config["timeout"]) as client:
        response = await client.post(url + "/api/chat", json=body)
        return schema.model_validate_json(response.raise_for_status().json()["message"]["content"])


async def plan(question, history):
    return await structured(planner, {"history": history, "question": question}, Plan)


async def select(question, history, sources):
    catalog = {}
    for source in sources:
        topic = re.split(r"[:.!?]", source["text"], 1)[0]
        catalog[source["document_id"]] = f"{source['title']} — {topic}"
    data = {"history": history, "question": question, "catalog": catalog}
    choice = await structured(selector, data, Selection)
    if catalog.keys().isdisjoint(choice.documents):
        for source in sources:
            catalog[source["document_id"]] = source["title"] + "\n" + source["text"]
        choice = await structured(selector, data, Selection)
    return [key for key in catalog if key in choice.documents]


async def generate(context):
    async with httpx.AsyncClient(timeout=config["timeout"]) as client:
        async with client.stream("POST", url + "/api/chat", json=payload(instruction, context)) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                item = json.loads(line)
                if "error" in item:
                    raise RuntimeError("Ошибка генерации")
                if text := item["message"]["content"]:
                    yield text
                if item["done"]:
                    if item.get("done_reason") == "length":
                        raise RuntimeError("Достигнут лимит ответа")
                    return
    raise RuntimeError("Поток модели прерван")


async def answer(context):
    tools = context["tools"].copy()
    search = tools.pop("search_knowledge", {})
    rules = []
    for source in search.get("sources", []):
        if source["document_id"] not in search["selected"]:
            continue
        rules.append({"title": source["title"], "text": source["text"]})
        reference = f"[{source['document_id']}:v{source['version']}]"
        yield f"{source['title']} {reference}\n«{source['text']}»\n\n"

    if comparison := context.get("comparison"):
        yield comparison
        compound = re.search(r"\?\s*\S|\b(?:и|также)\b", context["question"], re.I)
        if not compound and len(rules) == 1 and tools.keys() <= {"get_account"}:
            return
        yield "\n\n"

    data = dict(context, tools=tools, rules=rules, filtered=bool(search.get("filtered")))
    pending = ""
    async for chunk in generate(data):
        pending += chunk
        cut = pending.rfind("[")
        if cut <= pending.rfind("]"):
            cut = len(pending)
        text, pending = pending[:cut], pending[cut:]
        if text := citation.sub("", text):
            yield text
    if pending:
        yield pending
