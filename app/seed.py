import asyncio
from pathlib import Path

from app import domain, retrieval
from app.db import connect


async def main():
    async with connect() as conn:
        await conn.execute(Path("app/schema.sql").read_text())
        await domain.seed(conn)
        print("Фрагментов в индексе:", await retrieval.seed(conn))


if __name__ == "__main__":
    asyncio.run(main())
