import os
from contextlib import asynccontextmanager

import psycopg
from psycopg.rows import dict_row


@asynccontextmanager
async def connect():
    conn = await psycopg.AsyncConnection.connect(
        os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row
    )
    try:
        yield conn
    finally:
        await conn.close()
