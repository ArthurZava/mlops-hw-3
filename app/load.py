import asyncio
import json
from pathlib import Path
from statistics import median
from uuid import uuid4

from app.client import chat
from app.config import config
from app.lab import reset, server


QUESTIONS = [
    "Какой максимальный размер файла на Team?",
    "Какой у нас сейчас тариф?",
    "Проверь, есть ли сбои загрузки файлов в нашем регионе.",
    "Сколько дней в корзине хранятся файлы на Starter?",
    "Сколько места в нашем хранилище уже занято?",
    "Работает ли сейчас вход в систему?",
    "На сколько дней можно дать публичную ссылку на Business?",
    "В каком регионе находится наша организация?",
    "Проверь текущий статус поиска.",
    "Кто может восстановить версию файла?",
]


async def measure(concurrency):
    slots = asyncio.Semaphore(concurrency)

    async def run(text):
        async with slots:
            session = uuid4().hex
            result = await chat("alice", session, text)
            return {"session": session, "text": text, **result}

    warmup = await run("Есть ли у NimbusDesk настольный клиент для Linux?")
    requests = await asyncio.gather(*(run(text) for text in QUESTIONS))
    first = [r["ttft_ms"] for r in requests if r["ttft_ms"] is not None]
    return {
        "concurrency": concurrency,
        "warmup": warmup,
        "requests": requests,
        "median_ttft_ms": median(first) if first else None,
        "median_duration_ms": median(r["duration_ms"] for r in requests),
        "error_rate": sum(r["status"] != "completed" for r in requests) / len(requests),
    }


async def main():
    await reset()
    path = Path("results/load.json")
    path.parent.mkdir(exist_ok=True)
    results = {"config": config, "user": "alice", "levels": []}
    for concurrency in (1, 4):
        level = await measure(concurrency)
        results["levels"].append(level)
        path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print({k: v for k, v in level.items() if k not in ("warmup", "requests")}, flush=True)


if __name__ == "__main__":
    with server():
        asyncio.run(main())
