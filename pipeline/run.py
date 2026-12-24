"""Run the pipeline.

    python -m pipeline.run --dry-run   try the job boards, save nothing
    python -m pipeline.run             collect and save to DATABASE_URL
"""

import argparse
import os
import sys

import psycopg

from pipeline import load
from pipeline.sources import SOURCES, SourceError, collect, new_session


def dry_run():
    ok = True
    session = new_session()
    for source in SOURCES:
        try:
            postings, rejected = collect(source, session)
        except SourceError as error:
            print(f"{source}: FAILED - {error}")
            ok = False
            continue
        print(f"{source}: {len(postings)} jobs, {rejected} rejected")
        for posting in postings[:3]:
            job = posting.payload
            print("   -", job.get("title") or job.get("position"))
    return ok


def connect():
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        sys.exit("DATABASE_URL is missing. Add it as a GitHub secret (see README, step 3).")
    try:
        return psycopg.connect(url, connect_timeout=20)
    except psycopg.Error as error:
        # Logs of a public repo are public, so give a hint instead of the full message.
        text = str(error).lower()
        if "password" in text:
            hint = "The password looks wrong."
        elif "tenant" in text:
            hint = "Supabase does not know this project. Copy the connection string again."
        elif "resolve" in text or "unreachable" in text or "translate" in text:
            hint = "Use the 'Session pooler' connection string, not 'Direct connection'."
        else:
            hint = "Check the connection string, and that the Supabase project is not paused."
        sys.exit(f"Could not connect to the database. {hint}")


def run_source(connection, source, session):
    run_id = load.start_run(connection, source)
    try:
        postings, rejected = collect(source, session)
        new, edited = load.save_postings(connection, run_id, postings)
    except (SourceError, psycopg.Error) as error:
        connection.rollback()
        message = str(error)[:500]
        load.finish_run(connection, run_id, "failed", error=message)
        return {"source": source, "status": "failed", "error": message}
    load.finish_run(connection, run_id, "success", len(postings), rejected, new, edited)
    return {"source": source, "status": "success", "fetched": len(postings),
            "rejected": rejected, "new": new, "edited": edited}


def report(results):
    lines = ["| Source | Status | Collected | Rejected | New | Edited |", "|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['source']} | {r['status']} | {r.get('fetched', '-')} "
                     f"| {r.get('rejected', '-')} | {r.get('new', '-')} | {r.get('edited', '-')} |")
    for r in results:
        if r["status"] == "failed":
            lines += ["", f"**{r['source']} failed:** {r['error']}"]
        elif r["edited"] > r["fetched"] / 2:
            lines += ["", f"**Check {r['source']}:** most of its posts look edited. "
                          "Something in them may change on every download."]
    text = "\n".join(lines)
    print(text)
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as file:
            file.write("## Today's run\n\n" + text + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="save nothing")
    if parser.parse_args().dry_run:
        return 0 if dry_run() else 1

    with connect() as connection:
        load.create_tables(connection)
        session = new_session()
        # One job board failing must not stop the other one.
        results = [run_source(connection, source, session) for source in SOURCES]
    report(results)
    return 0 if all(r["status"] == "success" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
