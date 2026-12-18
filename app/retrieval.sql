CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    document_id text NOT NULL,
    version integer NOT NULL,
    chunk_id integer NOT NULL,
    title text NOT NULL,
    text text NOT NULL,
    source_kind text NOT NULL,
    embedding vector NOT NULL,
    PRIMARY KEY (document_id, version, chunk_id)
);

CREATE TABLE IF NOT EXISTS memory_facts (
    user_id text NOT NULL,
    key text NOT NULL,
    value text NOT NULL,
    version bigserial NOT NULL,
    PRIMARY KEY (user_id, key)
);

CREATE TABLE IF NOT EXISTS memory_vectors (
    user_id text NOT NULL,
    key text NOT NULL,
    version bigint NOT NULL,
    embedding vector NOT NULL,
    PRIMARY KEY (user_id, key)
);
