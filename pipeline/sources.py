"""EXTRACT: ask each job board for its newest posts."""

import re
import time
from dataclasses import dataclass

import requests

USER_AGENT = "remote-job-market-pipeline (portfolio project; github.com/KlentParaiso)"

# The roles we follow. This decides what the data can tell us:
# results describe THESE roles, not the whole remote job market.
SEARCH_TERMS = [
    "data analyst",
    "data engineer",
    "analytics engineer",
    "business intelligence",
    "machine learning engineer",
    "ai engineer",
    "automation specialist",
    "ecommerce operations",
]
DAYS_BACK = 2               # read the last 2 days, so a late or missed run is covered
MAX_PAGES_PER_TERM = 10     # 20 posts a page
SECONDS_BETWEEN_CALLS = 2   # be polite: these APIs are free
MAX_ATTEMPTS = 4

# RemoteOK ends every description with a note for applicants:
#   "Please mention the word **HELPED** and tag ABC123== when applying to show ..."
# The tag holds the IP address of the computer that downloaded the post. It changes on
# every run, so every post looked edited every day. It says nothing about the job.
APPLICANT_NOTE = re.compile(
    r"(?:<br\s*/?>\s*)*Please mention the word \*\*[^*]+\*\* and tag \S+ when applying"
    r".*?see they.re human\.?",
    re.DOTALL,
)


class SourceError(Exception):
    """The job board could not give us usable data."""


@dataclass(frozen=True)
class Posting:
    source: str
    source_job_id: str
    payload: dict


def get_json(session, url, params=None):
    """Download JSON. Wait and retry when the site is busy; give up on real errors."""
    problem = "no response"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        wait = 5 * 2 ** (attempt - 1)  # 5, 10, 20 seconds
        try:
            response = session.get(url, params=params, timeout=30)
        except requests.RequestException as error:
            problem = type(error).__name__
        else:
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError:
                    raise SourceError(f"{url} did not return JSON") from None
            problem = f"HTTP {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                raise SourceError(f"{url} answered {problem}")
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wait = min(int(retry_after), 120)
        if attempt < MAX_ATTEMPTS:
            time.sleep(wait)
    raise SourceError(f"{url} failed {MAX_ATTEMPTS} times ({problem})")


def is_last_page(jobs, oldest_wanted):
    """True when a page is empty, or when it already reaches posts older than we want."""
    dates = [job["pubDate"] for job in jobs
             if isinstance(job, dict) and isinstance(job.get("pubDate"), (int, float))]
    return not dates or dates[-1] < oldest_wanted


def fetch_himalayas(session):
    """Search each role, newest first, DAYS_BACK days back. https://himalayas.app/api"""
    oldest_wanted = time.time() - DAYS_BACK * 24 * 60 * 60
    jobs = []
    for term in SEARCH_TERMS:
        for page in range(1, MAX_PAGES_PER_TERM + 1):
            data = get_json(
                session,
                "https://himalayas.app/jobs/api/search",
                {"q": term, "sort": "recent", "page": page},
            )
            if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
                raise SourceError("himalayas changed its format: no 'jobs' list")
            jobs.extend(data["jobs"])
            time.sleep(SECONDS_BETWEEN_CALLS)
            if is_last_page(data["jobs"], oldest_wanted):
                break
        else:  # the loop used all its pages without reaching the last one
            print(f"himalayas: '{term}' has more new posts than {MAX_PAGES_PER_TERM} pages")
    return jobs


def fetch_remoteok(session):
    """One call returns the newest posts. https://remoteok.com/api"""
    data = get_json(session, "https://remoteok.com/api")
    if not isinstance(data, list):
        raise SourceError("remoteok changed its format: expected a list")
    # The first element is their legal notice, not a job.
    jobs = [item for item in data if not (isinstance(item, dict) and "legal" in item)]
    for job in jobs:
        if isinstance(job, dict) and isinstance(job.get("description"), str):
            job["description"] = APPLICANT_NOTE.sub("", job["description"])
    return jobs


# source -> (download function, id field, fields every post must have)
SOURCES = {
    "himalayas": (fetch_himalayas, "guid", ("guid", "title", "companyName", "pubDate")),
    "remoteok": (fetch_remoteok, "id", ("id", "position", "company", "date")),
}


def collect(source, session):
    """Return (postings, rejected_count) for one job board."""
    fetch, id_field, required = SOURCES[source]
    jobs = fetch(session)
    if not jobs:
        raise SourceError(f"{source} returned 0 jobs")

    postings, rejected = {}, 0
    for job in jobs:
        if not isinstance(job, dict) or any(job.get(field) in (None, "") for field in required):
            rejected += 1
            continue
        job_id = str(job[id_field])
        postings[job_id] = Posting(source, job_id, job)  # same job, two searches: keep one

    if not postings:
        raise SourceError(f"{source} changed its format: no post has {', '.join(required)}")
    return list(postings.values()), rejected


def new_session():
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    return session
