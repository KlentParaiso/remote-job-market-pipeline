"""These run on a real PostgreSQL. Set TEST_DATABASE_URL to an EMPTY test database."""

import os

import psycopg
import pytest

from pipeline import load, run
from pipeline.sources import Posting, SourceError
from tests.test_sources import himalayas_job, remoteok_job

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
def db():
    with psycopg.connect(URL) as connection:
        connection.execute("drop schema if exists raw cascade; drop schema if exists ops cascade")
        load.create_tables(connection)
        yield connection


def save(db, *jobs):
    run_id = load.start_run(db, "himalayas")
    postings = [Posting("himalayas", job["guid"], job) for job in jobs]
    new = load.save_postings(db, run_id, postings)
    db.commit()
    return new


def count(db, table="raw.job_posting"):
    return db.execute(f"select count(*) from {table}").fetchone()[0]


def test_running_twice_adds_nothing(db):
    jobs = [himalayas_job(n) for n in range(50)]
    assert save(db, *jobs) == 50
    assert save(db, *jobs) == 0
    assert count(db) == 50
    assert db.execute("select bool_and(last_seen_at > first_seen_at) from raw.job_posting").fetchone()[0]


def test_an_edited_post_keeps_both_versions(db):
    save(db, himalayas_job(1))
    assert save(db, himalayas_job(1, minSalary=40000)) == 1
    assert count(db) == 2


def test_a_new_logo_or_expiry_date_is_not_an_edit(db):
    save(db, himalayas_job(1))
    assert save(db, himalayas_job(1, companyLogo="new.png", expiryDate=1900000000)) == 0
    assert db.execute("select payload->>'expiryDate' from raw.job_posting").fetchone()[0] == "1900000000"


def test_odd_characters_are_stored(db):
    save(db, himalayas_job(1, title="Data\x00 Analyst ₱ 日本 'quote'"))
    assert db.execute("select payload->>'title' from raw.job_posting").fetchone()[0] \
        == "Data Analyst ₱ 日本 'quote'"


def test_creating_tables_again_keeps_the_data(db):
    save(db, himalayas_job(1))
    load.create_tables(db)
    assert count(db) == 1


def test_one_source_failing_does_not_stop_the_other(db, monkeypatch, tmp_path, capsys):
    def fake_collect(source, session):
        if source == "himalayas":
            raise SourceError("himalayas returned 0 jobs")
        return [Posting("remoteok", "1", remoteok_job(1))], 2

    summary = tmp_path / "summary.md"
    monkeypatch.setattr(run, "collect", fake_collect)
    monkeypatch.setattr("sys.argv", ["run"])
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert run.main() == 1  # so GitHub marks the run as failed
    log = db.execute("select source, status, rows_fetched, rows_rejected, rows_new, error "
                     "from ops.pipeline_run order by run_id").fetchall()
    assert log == [("himalayas", "failed", None, None, None, "himalayas returned 0 jobs"),
                   ("remoteok", "success", 1, 2, 1, None)]
    assert "himalayas returned 0 jobs" in summary.read_text()


def test_a_database_error_saves_nothing_and_is_logged(db, monkeypatch):
    bad = [Posting("remoteok", "1", remoteok_job(1)), Posting("remoteok", None, remoteok_job(2))]
    monkeypatch.setattr(run, "collect", lambda source, session: (bad, 0))
    assert run.run_source(db, "remoteok", None)["status"] == "failed"
    assert count(db) == 0
    assert db.execute("select status from ops.pipeline_run").fetchone()[0] == "failed"


def test_wrong_password_gives_a_hint_without_the_address(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:secret@db.nowhere.invalid:5432/x")
    with pytest.raises(SystemExit) as stopped:
        run.connect()
    assert "Session pooler" in str(stopped.value) and "secret" not in str(stopped.value)
