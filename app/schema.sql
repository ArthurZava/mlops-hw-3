CREATE TABLE IF NOT EXISTS requests (
    request_id uuid PRIMARY KEY,
    user_id text NOT NULL,
    session text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    question text,
    answer text,
    config jsonb NOT NULL,
    status text NOT NULL DEFAULT 'running',
    ttft_ms float8,
    duration_ms float8,
    trace jsonb NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS proposals (
    proposal_id uuid PRIMARY KEY,
    user_id text NOT NULL,
    session text NOT NULL,
    draft jsonb NOT NULL,
    status text NOT NULL DEFAULT 'pending'
);
