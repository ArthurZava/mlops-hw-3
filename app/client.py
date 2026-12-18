import argparse
import asyncio
import json
import os
from time import perf_counter
from urllib.parse import quote

import httpx


def client(user):
    token = os.environ[f"TOKEN_{user.upper()}"]
    return httpx.AsyncClient(
        base_url=os.getenv("AGENT_URL", "http://127.0.0.1:8000"),
        headers={"Authorization": f"Bearer {token}"},
        timeout=190,
    )


async def api(user, method, path, **kwargs) -> dict:
    async with client(user) as http:
        response = await http.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json()


async def chat(user, session, text, *, on_text=None) -> dict:
    result = dict(request_id=None, answer="", proposal=None, status="failed", ttft_ms=None)
    async with client(user) as http:
        start = perf_counter()
        try:
            async with http.stream("POST", "/chat", json={"session": session, "text": text}) as response:
                response.raise_for_status()
                event = ""
                async for line in response.aiter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data = json.loads(line[5:])
                        if event == "start":
                            result["request_id"] = data["request_id"]
                        elif event == "text":
                            chunk = data["text"]
                            if result["ttft_ms"] is None and chunk.strip():
                                result["ttft_ms"] = round((perf_counter() - start) * 1000, 2)
                            result["answer"] += chunk
                            if on_text:
                                on_text(chunk)
                        elif event == "proposal":
                            result["proposal"] = data
                        elif event == "finish":
                            result["status"] = data["status"]
                            if data.get("error"):
                                result["error"] = data["error"]
                            break
                else:
                    result["error"] = "Поток прервался до события finish"
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            result["error"] = str(exc) or type(exc).__name__
        result["duration_ms"] = round((perf_counter() - start) * 1000, 2)
    return result


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", default="alice")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, fields in {
        "chat": ("session", "text"),
        "remember": ("key", "value"),
        "forget": ("key",),
        "confirm": ("proposal_id",),
        "trace": ("request_id",),
    }.items():
        command = commands.add_parser(name)
        for field in fields:
            command.add_argument(field)
    args = parser.parse_args()
    if args.command == "chat":
        result = await chat(args.user, args.session, args.text, on_text=lambda s: print(s, end="", flush=True))
        print()
        del result["answer"]
    elif args.command == "remember":
        result = await api(args.user, "PUT", "/memory/" + quote(args.key, safe=""), json={"value": args.value})
    elif args.command == "forget":
        result = await api(args.user, "DELETE", "/memory/" + quote(args.key, safe=""))
    elif args.command == "confirm":
        result = await api(args.user, "POST", "/confirm/" + quote(args.proposal_id, safe=""))
    else:
        result = await api(args.user, "GET", "/requests/" + quote(args.request_id, safe=""))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command == "chat" and result["status"] != "completed":
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
