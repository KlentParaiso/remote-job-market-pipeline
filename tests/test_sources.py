"""The job boards are faked here, so these tests need no internet."""

import pytest

from pipeline import sources
from pipeline.sources import SourceError, collect


def himalayas_job(number, **changes):
    job = {"guid": f"https://himalayas.app/companies/acme/jobs/{number}", "title": "Data Analyst",
           "companyName": "Acme", "companyLogo": "", "employmentType": "Full Time",
           "minSalary": None, "maxSalary": None, "salaryPeriod": "annual", "currency": "USD",
           "seniority": ["Junior"], "locationRestrictions": ["Philippines"],
           "timezoneRestrictions": [8], "categories": ["Data Analyst"],
           "description": "<p>SQL and Python</p>", "pubDate": 1798000000,
           "expiryDate": 1800000000, "applicationLink": "https://himalayas.app/x"}
    return {**job, **changes}


def remoteok_job(number, **changes):
    job = {"id": str(number), "slug": "x", "epoch": 1798000000, "date": "2026-12-23T00:00:00+00:00",
           "company": "Acme", "position": "Data Engineer", "tags": ["python"], "location": "",
           "salary_min": 0, "salary_max": 0, "description": "x", "url": "https://remoteok.com/x"}
    return {**job, **changes}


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


def test_himalayas_stops_at_the_page_limit():
    session = FakeSession(then=FakeResponse({"jobs": [himalayas_job(1)]}))
    collect("himalayas", session)
    assert len(session.calls) == len(sources.SEARCH_TERMS) * sources.MAX_PAGES_PER_TERM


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
