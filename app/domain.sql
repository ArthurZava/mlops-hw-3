CREATE SEQUENCE IF NOT EXISTS ticket_numbers START 1000;

CREATE TABLE IF NOT EXISTS tickets (
    ticket_id text PRIMARY KEY DEFAULT 'T' || nextval('ticket_numbers'),
    proposal_id uuid UNIQUE,
    user_id text NOT NULL,
    tenant_id text NOT NULL,
    service_id text NOT NULL,
    subject text NOT NULL,
    description text NOT NULL,
    priority text NOT NULL,
    status text NOT NULL DEFAULT 'open'
);

ALTER SEQUENCE ticket_numbers OWNED BY tickets.ticket_id;
