"""The job boards are faked here, so these tests need no internet."""

import time
from datetime import datetime, timezone

import pytest

from pipeline import sources
from pipeline.sources import SourceError, collect

NOW = time.time()   # one moment for all sample jobs, so two copies of a job are really the same


def days_ago(days):
    return int(NOW - days * 24 * 60 * 60)


def himalayas_job(number, **changes):
    job = {"guid": f"https://himalayas.app/companies/acme/jobs/{number}", "title": "Data Analyst",
           "companyName": "Acme", "companyLogo": "", "employmentType": "Full Time",
           "minSalary": None, "maxSalary": None, "salaryPeriod": "annual", "currency": "USD",
           "seniority": ["Junior"], "locationRestrictions": ["Philippines"],
           "timezoneRestrictions": [8], "categories": ["Data Analyst"],
           "description": "<p>SQL and Python</p>", "pubDate": days_ago(0),
           "expiryDate": days_ago(-60), "applicationLink": "https://himalayas.app/x"}
    return {**job, **changes}


def remoteok_job(number, **changes):
    posted = datetime.fromtimestamp(days_ago(2), timezone.utc)
    job = {"id": str(number), "slug": "x", "epoch": days_ago(2), "date": posted.isoformat(),
           "company": "Acme", "position": "Data Engineer", "tags": ["python"], "location": "",
           "salary_min": 0, "salary_max": 0, "description": "x", "url": "https://remoteok.com/x"}
    return {**job, **changes}


def applicant_note(tag):
    """The note RemoteOK adds to every description, as seen in the first real run."""
    return (f"<br/><br/>Please mention the word **HELPED** and tag {tag} when applying to show "
            f"you read the job post completely (#{tag}). This is a beta feature to avoid spam "
            "applicants. Companies can search these words to find applicants that read this and "
            "see they're human.")


class FakeResponse:
    def __init__(self, body, status=200, headers=None):
        self.body, self.status_code, self.headers = body, status, headers or {}

    def json(self):
        if isinstance(self.body, Exception):
            raise self.body
        return self.body


class FakeSession:
    """Gives back the prepared responses, one per call."""

    def __init__(self, *responses, then=None):
        self.responses, self.then, self.calls = list(responses), then, []

    def get(self, url, params=None, timeout=None):
        self.calls.append(params)
        response = self.responses.pop(0) if self.responses else self.then
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr(sources.time, "sleep", slept.append)
    return slept


EMPTY_PAGE = FakeResponse({"jobs": []})


def test_same_job_found_by_two_searches_is_kept_once():
    page = FakeResponse({"jobs": [himalayas_job(1)]})
    postings, rejected = collect("himalayas", FakeSession(page, EMPTY_PAGE, page, then=EMPTY_PAGE))
    assert len(postings) == 1 and rejected == 0


def test_himalayas_reads_pages_until_it_reaches_older_posts(monkeypatch):
    monkeypatch.setattr(sources, "SEARCH_TERMS", ["data analyst"])
    session = FakeSession(
        FakeResponse({"jobs": [himalayas_job(1, pubDate=days_ago(30)),  # an old post pinned on top
                               himalayas_job(2)]}),
        FakeResponse({"jobs": [himalayas_job(3), himalayas_job(4, pubDate=days_ago(5))]}),
        then=FakeResponse({"jobs": [himalayas_job(5, pubDate=days_ago(6))]}))
    postings, _ = collect("himalayas", session)
    assert [call["page"] for call in session.calls] == [1, 2]
    assert len(postings) == 4


def test_himalayas_stops_at_the_page_limit_and_says_so(monkeypatch, capsys):
    monkeypatch.setattr(sources, "SEARCH_TERMS", ["data analyst"])
    session = FakeSession(then=FakeResponse({"jobs": [himalayas_job(1)]}))
    collect("himalayas", session)
    assert len(session.calls) == sources.MAX_PAGES_PER_TERM
    assert "'data analyst' has more new posts" in capsys.readouterr().out


def test_remoteok_applicant_note_is_removed_and_the_rest_is_kept():
    text = "<p>Build pipelines.</p>"
    downloads = []
    for tag in ("RNTcuMC4wLjE=", "RMjAuMC4wLjE="):  # a new tag on every download
        body = [remoteok_job(1, description=text + applicant_note(tag) + "<p>Apply by May.</p>"),
                remoteok_job(2, description="Please mention the word count of your essay."),
                remoteok_job(3, description=None)]
        postings, _ = collect("remoteok", FakeSession(FakeResponse(body)))
        downloads.append([p.payload["description"] for p in postings])
    assert downloads[0] == downloads[1] == [
        text + "<p>Apply by May.</p>", "Please mention the word count of your essay.", None]


def test_remoteok_legal_notice_is_not_a_job():
    body = [{"last_updated": 1, "legal": "terms"}, remoteok_job(7)]
    postings, rejected = collect("remoteok", FakeSession(FakeResponse(body)))
    assert [p.source_job_id for p in postings] == ["7"] and rejected == 0


def test_a_post_missing_its_title_is_rejected_not_saved():
    body = [remoteok_job(1), remoteok_job(2, position=""), remoteok_job(3, company=None)]
    postings, rejected = collect("remoteok", FakeSession(FakeResponse(body)))
    assert len(postings) == 1 and rejected == 2


@pytest.mark.parametrize("body, message", [
    ([{"legal": "terms"}], "0 jobs"),
    ([{"job_id": 1, "role": "Data Engineer"}], "changed its format"),
    ({"error": "x"}, "changed its format"),
])
def test_an_empty_or_changed_feed_stops_the_source(body, message):
    with pytest.raises(SourceError, match=message):
        collect("remoteok", FakeSession(FakeResponse(body)))


def test_a_busy_site_is_retried_and_its_wait_time_respected(waits):
    busy = FakeResponse({}, 429, {"Retry-After": "17"})
    collect("remoteok", FakeSession(busy, FakeResponse([remoteok_job(1)])))
    assert waits == [17]


def test_connection_problems_give_up_after_four_attempts():
    session = FakeSession(then=sources.requests.ConnectionError())
    with pytest.raises(SourceError, match="failed 4 times"):
        collect("remoteok", session)
    assert len(session.calls) == 4


def test_a_blocked_request_is_not_repeated():
    session = FakeSession(then=FakeResponse({}, 403))
    with pytest.raises(SourceError, match="HTTP 403"):
        collect("remoteok", session)
    assert len(session.calls) == 1
