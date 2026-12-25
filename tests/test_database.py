"""Saving raw posts. These need a database: see conftest.py."""

import pytest

from pipeline import load, run
from pipeline.sources import Posting, SourceError
from tests.conftest import URL
from tests.test_sources import (FakeResponse, FakeSession, applicant_note, himalayas_job,
                                remoteok_job)

NOTHING_YET = {"status": "success", "totals": (0, 0, 0, 0), "checks": []}


def save(db, *jobs):
    run_id = load.start_run(db, "himalayas")
    postings = [Posting("himalayas", job["guid"], job) for job in jobs]
    new_and_edited = load.save_postings(db, run_id, postings)
    db.commit()
    return new_and_edited


def count(db, table="raw.job_posting"):
    return db.execute(f"select count(*) from {table}").fetchone()[0]


def test_running_twice_adds_nothing(db):
    jobs = [himalayas_job(n) for n in range(50)]
    assert save(db, *jobs) == (50, 0)
    assert save(db, *jobs) == (0, 0)
    assert count(db) == 50
    assert db.execute("select bool_and(last_seen_at > first_seen_at) from raw.job_posting").fetchone()[0]


def test_an_edited_post_keeps_both_versions_and_is_not_counted_as_new(db):
    save(db, himalayas_job(1))
    assert save(db, himalayas_job(1, minSalary=40000), himalayas_job(2)) == (1, 1)
    assert count(db) == 3


def test_downloading_remoteok_again_does_not_look_like_an_edit(db):
    """Real bug: every run gets a new tag in the note, so all 100 posts looked edited."""
    results = []
    for tag in ("RNTcuMC4wLjE=", "RMjAuMC4wLjE="):
        body = [remoteok_job(n, description="SQL" + applicant_note(tag)) for n in range(100)]
        results.append(run.run_source(db, "remoteok", FakeSession(FakeResponse(body))))
    assert [(r["new"], r["edited"]) for r in results] == [(100, 0), (0, 0)]
    assert db.execute("select rows_new, rows_edited from ops.pipeline_run order by run_id"
                      ).fetchall() == [(100, 0), (0, 0)]


def test_the_report_warns_when_most_posts_look_edited(capsys):
    result = {"source": "remoteok", "status": "success", "fetched": 100, "rejected": 0, "new": 3}
    run.report([{**result, "edited": 50}], NOTHING_YET, NOTHING_YET)
    assert "Check remoteok" not in capsys.readouterr().out
    run.report([{**result, "edited": 97}], NOTHING_YET, NOTHING_YET)
    assert "Check remoteok" in capsys.readouterr().out


def test_a_new_logo_or_expiry_date_is_not_an_edit(db):
    save(db, himalayas_job(1))
    assert save(db, himalayas_job(1, companyLogo="new.png", expiryDate=1999999999)) == (0, 0)
    assert db.execute("select payload->>'expiryDate' from raw.job_posting").fetchone()[0] == "1999999999"


def test_odd_characters_are_stored(db):
    save(db, himalayas_job(1, title="Data\x00 Analyst ₱ 日本 'quote'"))
    assert db.execute("select payload->>'title' from raw.job_posting").fetchone()[0] \
        == "Data Analyst ₱ 日本 'quote'"


def test_an_older_database_is_upgraded_and_keeps_its_data(db):
    save(db, himalayas_job(1))
    db.execute("alter table ops.pipeline_run drop column rows_edited")  # as it was on day 1
    load.create_tables(db)
    assert save(db, himalayas_job(1)) == (0, 0) and count(db) == 1
    load.finish_run(db, 1, "success", 1, 0, 1, 0)
    assert db.execute("select rows_edited from ops.pipeline_run where run_id = 1").fetchone()[0] == 0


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
    log = db.execute("select source, status, rows_fetched, rows_rejected, rows_new, rows_edited, "
                     "error from ops.pipeline_run order by run_id").fetchall()
    assert log == [("himalayas", "failed", None, None, None, None, "himalayas returned 0 jobs"),
                   ("remoteok", "success", 1, 2, 1, 0, None),
                   ("cleaning", "success", 1, None, None, None, None),
                   ("warehouse", "success", 1, None, None, None, None)]
    assert "himalayas returned 0 jobs" in summary.read_text()
    assert "**1 clean jobs**, 1 of them in our target roles" in summary.read_text()
    assert "**Warehouse:** 1 jobs, 1 companies, 1 skills, 0 places." in summary.read_text()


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
