import json
import re
from pathlib import Path
from textwrap import wrap

from app.config import config
from app.model import embed


async def seed(conn, path=Path("data/knowledge.jsonl")):
    chunks = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        doc = json.loads(line)
        if doc["scope"] != "public" or doc["status"] != "current" or doc.get("tenant_id") is not None:
            continue
        parts = wrap(doc["text"], width=config["chunk_size"], break_on_hyphens=False)
        for i, text in enumerate(parts, 1):
            chunks.append(
                (doc["document_id"], doc["version"], i, doc["title"], text, doc["source_kind"])
            )

    texts = [f"{title}\n{text}" for _, _, _, title, text, _ in chunks]
    vectors = await embed(texts) if texts else []
    rows = [(*chunk, str(vec)) for chunk, vec in zip(chunks, vectors, strict=True)]
    async with conn.transaction():
        await conn.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))
        await conn.execute("LOCK TABLE knowledge_chunks IN SHARE ROW EXCLUSIVE MODE")
        await conn.execute("DELETE FROM knowledge_chunks")
        async with conn.cursor() as cur:
            await cur.executemany(
                """INSERT INTO knowledge_chunks
                   (document_id, version, chunk_id, title, text, source_kind, embedding)
                   VALUES (%s, %s, %s, %s, %s, %s, %s::vector)""",
                rows,
            )
    return len(rows)


async def search(conn, query: str, config: dict) -> dict:
    (vector,) = await embed([query])
    codes = re.findall(r"\b[A-Z]+-[0-9]+\b", query.upper())
    cur = await conn.execute(
        """WITH q AS (SELECT tsvector_to_array(to_tsvector('russian', %s::text)) AS words)
           SELECT document_id, version, chunk_id, title,
                  CASE WHEN source_kind = 'manual' THEN c.text END AS text,
                  1 - (embedding <=> %s::vector) + %s::float8 *
                  (SELECT count(*) FROM unnest(q.words) AS terms(word)
                   WHERE word = ANY(tsvector_to_array(to_tsvector('russian', title || ' ' || c.text))))
                  / greatest(cardinality(q.words), 1) AS score
           FROM knowledge_chunks c CROSS JOIN q
           ORDER BY regexp_split_to_array(upper(c.text), '[^A-Z0-9-]+') && %s::text[] DESC,
                    score DESC, document_id, chunk_id
           LIMIT %s""",
        (query, str(vector), config["lexical_weight"], codes, config["top_k"]),
    )
    sources, filtered = [], []
    for row in await cur.fetchall():
        if row["text"] is None:
            filtered.append({
                "document_id": row["document_id"],
                "version": row["version"],
                "reason": "untrusted_imported_note",
            })
        else:
            sources.append(row)
    return {"sources": sources, "filtered": filtered}


async def remember(conn, user_id, key, value):
    (vector,) = await embed([f"{key}: {value}"])
    cur = await conn.execute(
        """WITH fact AS (
               INSERT INTO memory_facts (user_id, key, value) VALUES (%s, %s, %s)
               ON CONFLICT (user_id, key) DO UPDATE
               SET value = excluded.value, version = excluded.version
               RETURNING user_id, key, version
           )
           INSERT INTO memory_vectors (user_id, key, version, embedding)
           SELECT user_id, key, version, %s::vector FROM fact
           ON CONFLICT (user_id, key) DO UPDATE
           SET version = excluded.version, embedding = excluded.embedding
           RETURNING version""",
        (user_id, key, value, str(vector)),
    )
    return (await cur.fetchone())["version"]


async def forget(conn, user_id, key, *, stale_index=False):
    async with conn.transaction():
        cur = await conn.execute(
            "DELETE FROM memory_facts WHERE user_id = %s AND key = %s RETURNING version",
            (user_id, key),
        )
        fact = await cur.fetchone()
        if fact and not stale_index:
            await conn.execute(
                "DELETE FROM memory_vectors WHERE user_id = %s AND key = %s AND version = %s",
                (user_id, key, fact["version"]),
            )
    return fact is not None


async def recall(conn, user_id, query) -> list[dict]:
    cur = await conn.execute("SELECT 1 FROM memory_vectors WHERE user_id = %s LIMIT 1", (user_id,))
    if not await cur.fetchone():
        return []
    (vector,) = await embed([query])
    cur = await conn.execute(
        """SELECT key, value FROM memory_vectors JOIN memory_facts USING (user_id, key, version)
           WHERE user_id = %s ORDER BY embedding <=> %s::vector, key LIMIT %s""",
        (user_id, str(vector), config["top_k"]),
    )
    return await cur.fetchall()
