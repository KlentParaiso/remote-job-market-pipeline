-- Layer 1: RAW
-- Safe to run every day: "if not exists" means nothing is rebuilt or lost.

create schema if not exists ops;   -- the pipeline's own diary
create schema if not exists raw;   -- job posts, as the job boards sent them (minus RemoteOK's note)

-- One row per job board, per run. Answers "did it work today?"
create table if not exists ops.pipeline_run (
    run_id        bigint generated always as identity primary key,
    source        text        not null,   -- the job board, 'cleaning' or 'warehouse'
    started_at    timestamptz not null default now(),
    finished_at   timestamptz,
    status        text        not null default 'running'
                  check (status in ('running', 'success', 'failed')),
    rows_fetched  integer,    -- usable posts received today
    rows_rejected integer,    -- posts missing a field we depend on
    rows_new      integer,    -- posts we did not have yet
    error         text
);

-- One row per VERSION of a job post.
-- Same post again tomorrow  -> no new row, only last_seen_at moves.
-- The company edits the post -> new row, and the old version stays.
create table if not exists raw.job_posting (
    source        text        not null,
    source_job_id text        not null,
    payload_hash  text        not null,   -- fingerprint of the content
    payload       jsonb       not null,   -- the full post
    first_seen_at timestamptz not null default now(),
    last_seen_at  timestamptz not null default now(),
    first_run_id  bigint      not null references ops.pipeline_run (run_id),
    last_run_id   bigint      not null references ops.pipeline_run (run_id),
    primary key (source, source_job_id, payload_hash)
);

create index if not exists job_posting_last_seen_idx on raw.job_posting (last_seen_at);
