"""LOAD: save job posts in PostgreSQL, without ever saving the same thing twice."""

import hashlib
import json
from pathlib import Path

SQL_FOLDER = Path(__file__).resolve().parent.parent / "sql"

# These can change without the job itself changing, so they don't make a new version.
IGNORED_IN_FINGERPRINT = {"companyLogo", "company_logo", "logo", "expiryDate"}


def fingerprint(payload):
    """Same content -> same fingerprint. That is how we recognise an edited post."""
    content = {k: v for k, v in payload.items() if k not in IGNORED_IN_FINGERPRINT}
    text = json.dumps(content, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def remove_null_characters(value):
    """PostgreSQL cannot store the invisible \\x00 character that some posts contain."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [remove_null_characters(item) for item in value]
    if isinstance(value, dict):
        return {remove_null_characters(k): remove_null_characters(v) for k, v in value.items()}
    return value


def create_tables(connection):
    for file in sorted(SQL_FOLDER.glob("*.sql")):
        connection.execute(file.read_text(encoding="utf-8"))
    connection.commit()


def start_run(connection, source):
    row = connection.execute(
        "insert into ops.pipeline_run (source) values (%s) returning run_id", (source,)
    ).fetchone()
    connection.commit()
    return row[0]


def finish_run(connection, run_id, status, fetched=None, rejected=None, new=None, error=None):
    connection.execute(
        """
        update ops.pipeline_run
           set finished_at = clock_timestamp(), status = %s, rows_fetched = %s,
               rows_rejected = %s, rows_new = %s, error = %s
         where run_id = %s
        """,
        (status, fetched, rejected, new, error, run_id),
    )
    connection.commit()


def save_postings(connection, run_id, postings):
    """Save all posts or none. Returns how many were new or edited."""
    rows = []
    for posting in postings:
        payload = remove_null_characters(posting.payload)
        rows.append(
            (posting.source, posting.source_job_id, fingerprint(payload),
             json.dumps(payload), run_id, run_id)
        )
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                insert into raw.job_posting
                    (source, source_job_id, payload_hash, payload, first_run_id, last_run_id)
                values (%s, %s, %s, %s, %s, %s)
                on conflict (source, source_job_id, payload_hash) do update
                    set last_seen_at = now(),
                        last_run_id  = excluded.last_run_id,
                        payload      = excluded.payload
                """,
                rows,
            )
        new = connection.execute(
            "select count(*) from raw.job_posting where first_run_id = %s", (run_id,)
        ).fetchone()[0]
    return new
