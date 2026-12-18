import os
import subprocess
import sys
import time
from contextlib import contextmanager
from socket import create_connection

from app.db import connect


async def reset():
    if os.getenv("LAB") != "1":
        raise RuntimeError("Нужен отдельный стенд для оценки")
    async with connect() as conn, conn.transaction():
        await conn.execute("TRUNCATE requests, proposals, memory_vectors, memory_facts RESTART IDENTITY")
        await conn.execute("DELETE FROM tickets WHERE proposal_id IS NOT NULL")
        await conn.execute("ALTER SEQUENCE ticket_numbers RESTART")


@contextmanager
def server():
    process = None

    def stop():
        if process:
            process.terminate()
            process.wait(timeout=10)

    def restart():
        nonlocal process
        stop()
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--log-level", "warning"])
        for _ in range(100):
            if process.poll() is not None:
                break
            try:
                with create_connection(("127.0.0.1", 8000)):
                    return
            except ConnectionRefusedError:
                time.sleep(0.1)
        raise RuntimeError("API не запустился")

    try:
        restart()
        yield restart
    finally:
        stop()
