"""The star schema and the questions it answers. These need a database: see conftest.py."""

import shutil
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import psycopg
import pytest

from pipeline import clean, run, warehouse
from pipeline.sources import Posting
from tests.conftest import URL
from tests.test_clean import check, one, rows, save_and_clean
from tests.test_sources import days_ago, himalayas_job, remoteok_job

QUESTIONS = sorted((clean.PROJECT / "questions").glob("*.sql"))


def save_and_build(db, *jobs):
    save_and_clean(db, *jobs)
    warehouse.build(db)


def ask(db, number):
    """Run the file in questions/ that starts with this number."""
    file = next(f for f in QUESTIONS if f.name.startswith(number))
    return rows(db, file.read_text(encoding="utf-8"))


def this_monday():
    today = datetime.now(timezone.utc).date()
    return today - timedelta(days=today.weekday())


def noon(day):
    return datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)


def fact(db, columns):
    return rows(db, f"""select {columns} from warehouse.fact_job_posting
                        join warehouse.dim_company using (company_key)
                        join warehouse.dim_role using (role_key)
                        join warehouse.dim_date on date_key = posted_date_key order by job_key""")


# ---------------------------------------------------------------- the star

def test_the_star_gives_back_the_clean_data(db):
    save_and_build(db,
                   himalayas_job(1, minSalary=50000, maxSalary=60001, locationRestrictions=["Peru", "Chile"]),
                   himalayas_job(2, title="Nurse", companyName="Other", locationRestrictions=["Peru"]),
                   remoteok_job(3, location="Worldwide", salary_min=90000, salary_max=100000))
    db.rollback()   # changes nothing: the warehouse is already saved
    assert fact(db, "job_key, company, role, is_target_role, date, source, seniority, "
                    "salary_min_usd_year, salary_max_usd_year") \
        == rows(db, "select job_id, company, role, is_target_role, (posted_at at time zone 'UTC')::date, "
                    "source, coalesce(seniority, 'Not given'), salary_min_usd_year, "
                    "salary_max_usd_year from clean.job order by job_id")
    assert rows(db, "select job_key, skill from warehouse.bridge_job_skill "
                    "join warehouse.dim_skill using (skill_key) order by 1, 2") \
        == rows(db, "select * from clean.job_skill order by 1, 2")
    assert rows(db, "select job_key, location from warehouse.bridge_job_location "
                    "join warehouse.dim_location using (location_key) order by 1, 2") \
        == rows(db, "select * from clean.job_location order by 1, 2")
    assert warehouse.totals(db) == (3, 2, 2, 3)
    assert [problems for _, problems, _, _ in warehouse.checks(db)] == [0, 0, 0, 0]


def test_missing_facts_are_readable_and_a_missing_salary_stays_empty(db):
    save_and_build(db, remoteok_job(1), remoteok_job(2, location="Worldwide"),
                   remoteok_job(3, location="US Only", salary_min=90000, salary_max=100000))
    assert set(fact(db, "open_to_philippines, salary_mid_usd_year, seniority, employment_type")) == {
        ("Not sure", None, "Not given", "Not given"),
        ("Yes", None, "Not given", "Not given"),
        ("No", 95000, "Not given", "Not given")}


def test_one_company_spelled_two_ways_is_one_company(db):
    save_and_build(db, himalayas_job(1, companyName="agiloft"))
    save_and_build(db, himalayas_job(1, companyName="Agiloft"), remoteok_job(2, company="AGILOFT"))
    assert fact(db, "company") == [("agiloft",), ("agiloft",)]   # the first spelling stays


def test_a_company_keeps_its_number(db):
    numbers = "select company, company_key from warehouse.dim_company where company in ('Bravo', 'Delta')"
    save_and_build(db, himalayas_job(1, companyName="Bravo"), himalayas_job(2, companyName="Delta"))
    before = sorted(rows(db, numbers))
    save_and_build(db, himalayas_job(3, companyName="Alpha"), himalayas_job(4, companyName="Charlie"))
    warehouse.build(db)
    assert sorted(rows(db, numbers)) == before and warehouse.totals(db)[1] == 4


def test_no_titles_or_links_in_the_warehouse(db):
    """Himalayas and RemoteOK: do not pass the posts on. A dashboard must be safe to share."""
    save_and_build(db, himalayas_job(1, title="Data Analyst SECRETTITLE"), remoteok_job(2))
    tables = rows(db, "select table_name from information_schema.tables "
                      "where table_schema = 'warehouse' and table_type = 'BASE TABLE'")
    assert len(tables) == 8
    for (table,) in tables:
        content = str(rows(db, f"select t::text from warehouse.{table} t"))
        assert "SECRETTITLE" not in content and "http" not in content


# ---------------------------------------------------------------- the calendar

def test_the_calendar_has_every_day_until_the_end_of_this_year(db):
    save_and_build(db, himalayas_job(1, pubDate=days_ago(400)))   # expired long ago: still counted
    first_year, last_year = (noon(datetime.now(timezone.utc) - timedelta(days=d)).year for d in (400, 0))
    first, last, days = rows(db, "select min(date), max(date), count(*) from warehouse.dim_date")[0]
    assert (first, last) == (date(first_year, 1, 1), date(last_year, 12, 31))
    assert days == (last - first).days + 1
    assert rows(db, "select count(*) from warehouse.dim_date where extract(isodow from week_start) <> 1 "
                    "or date - week_start not between 0 and 6") == [(0,)]


def test_the_day_is_in_utc_and_the_next_year_is_ready(db):
    db.execute("set timezone = 'Asia/Manila'")   # there it is already January 1
    save_and_build(db, remoteok_job(1, date="2025-12-31T23:30:00+00:00"))
    assert fact(db, "date, date_key, day_name, week_start, month_name") \
        == [(date(2025, 12, 31), 20251231, "Wed", date(2025, 12, 29), "Dec 2025")]
    save_and_build(db, remoteok_job(2, date="2026-01-01T00:10:00+00:00"))
    assert fact(db, "date")[1] == (date(2026, 1, 1),)


def test_only_weeks_we_collected_completely_are_full(db):
    monday = this_monday()
    save_and_clean(db, himalayas_job(1, pubDate=days_ago(50)))
    tuesday = noon(monday - timedelta(days=20))   # we started on a Tuesday, three weeks ago
    db.execute("update clean.job set first_seen_at = %s", (tuesday,))
    warehouse.build(db)
    full = rows(db, "select distinct week_start from warehouse.dim_date where is_full_week order by 1")
    assert full == [(monday - timedelta(days=14),), (monday - timedelta(days=7),)]


def test_a_week_becomes_full_once_it_is_over(db):
    save_and_build(db, himalayas_job(1, pubDate=days_ago(20)))
    assert rows(db, "select 1 from warehouse.dim_date where is_full_week") == []
    db.execute("update clean.job set first_seen_at = first_seen_at - interval '15 days'")
    warehouse.build(db)
    assert len(rows(db, "select distinct week_start from warehouse.dim_date where is_full_week")) in (1, 2)


def test_dates_in_a_wrong_unit_do_not_fill_the_calendar(db):
    """If Himalayas starts to send milliseconds, the dates land in the year 57000."""
    save_and_build(db, himalayas_job(1), himalayas_job(2, pubDate=days_ago(0) * 1000))
    assert warehouse.totals(db)[0] == 1 and rows(db, "select count(*) < 400 from warehouse.dim_date")[0][0]
    assert check(db, "could not be cleaned") == (1, True, None)


# ---------------------------------------------------------------- running every day

def test_a_renamed_role_leaves_nothing_behind(db, monkeypatch, tmp_path):
    save_and_build(db, himalayas_job(1), himalayas_job(2, title="Nurse", description="Excel skills"))
    for folder in ("rules", "transform", "warehouse"):
        shutil.copytree(clean.PROJECT / folder, tmp_path / folder)
    roles = tmp_path / "rules" / "role.csv"
    roles.write_text(roles.read_text(encoding="utf-8").replace(",Data Analyst,true", ",Analyst,false"),
                     encoding="utf-8")
    skills = tmp_path / "rules" / "skill.csv"
    skills.write_text(skills.read_text(encoding="utf-8").replace("Python,Language", "Python 3,Code")
                      .replace("\nSQL,Language", "\nSQL,Query language"), encoding="utf-8")
    monkeypatch.setattr(clean, "PROJECT", tmp_path)
    clean.clean(db)
    warehouse.build(db)
    assert rows(db, "select role, is_target_role from warehouse.dim_role order by 1") \
        == [("Analyst", False), ("Other", False)]
    assert rows(db, "select skill, category from warehouse.dim_skill order by 1") \
        == [("Excel", "Analytics"), ("Python 3", "Code"), ("SQL", "Query language")]


def test_a_role_can_become_a_target(db, monkeypatch, tmp_path):
    save_and_build(db, himalayas_job(1, title="Business Analyst"))
    for folder in ("rules", "transform", "warehouse"):
        shutil.copytree(clean.PROJECT / folder, tmp_path / folder)
    roles = tmp_path / "rules" / "role.csv"
    roles.write_text(roles.read_text(encoding="utf-8").replace("Other Analyst,false", "Other Analyst,true"),
                     encoding="utf-8")
    monkeypatch.setattr(clean, "PROJECT", tmp_path)
    clean.clean(db)
    warehouse.build(db)
    assert rows(db, "select role, is_target_role from warehouse.dim_role") == [("Other Analyst", True)]


def test_an_expired_job_still_counts(db):
    save_and_build(db, himalayas_job(1, pubDate=days_ago(61), expiryDate=days_ago(1)), himalayas_job(2))
    save_and_build(db)
    assert one(db, "title is null") and warehouse.totals(db)[:2] == (2, 1)


def test_a_failed_step_leaves_yesterdays_warehouse_alone(db, monkeypatch, tmp_path):
    save_and_build(db, himalayas_job(1))
    save_and_clean(db, himalayas_job(2))
    shutil.copytree(clean.PROJECT / "warehouse", tmp_path / "warehouse")
    (tmp_path / "warehouse" / "9_broken.sql").write_text("select 1 / 0", encoding="utf-8")
    monkeypatch.setattr(clean, "PROJECT", tmp_path)
    result = run.run_step(db, "warehouse", run.WAREHOUSE)
    assert result == {"status": "failed", "error": "division by zero", "checks": []}
    assert warehouse.totals(db)[0] == 1
    assert rows(db, "select status, error from ops.pipeline_run where source = 'warehouse'") \
        == [("failed", "division by zero")]


@pytest.mark.parametrize("damage", [
    "delete from warehouse.fact_job_posting where job_key = 1",
    "delete from warehouse.bridge_job_skill where job_key = 1",
    "delete from warehouse.bridge_job_location where job_key = 1",
    "update warehouse.fact_job_posting set salary_max_usd_year = 1 where job_key = 1",
])
def test_a_difference_with_the_clean_tables_is_serious(db, damage):
    good = {"status": "success", "checks": []}
    save_and_build(db, himalayas_job(1, minSalary=50000, maxSalary=60000), himalayas_job(2))
    assert run.is_healthy([], good, {"status": "success", "checks": warehouse.checks(db)})
    db.execute(damage)
    assert not run.is_healthy([], good, {"status": "success", "checks": warehouse.checks(db)})


def test_no_warehouse_when_the_cleaning_fails(db, monkeypatch, capsys):
    def broken(connection):
        raise psycopg.errors.InvalidRegularExpression("invalid regular expression")

    monkeypatch.setattr(run, "collect", lambda source, session: ([Posting(source, "1", remoteok_job(1))], 0))
    monkeypatch.setattr(run, "CLEANING", (broken, clean.totals, clean.checks))
    monkeypatch.setattr("sys.argv", ["run"])
    monkeypatch.setenv("DATABASE_URL", URL)
    assert run.main() == 1
    text = capsys.readouterr().out
    assert "**Cleaning failed:** invalid regular expression" in text and "**Warehouse skipped:**" in text
    assert rows(db, "select 1 from ops.pipeline_run where source = 'warehouse'") == []


# ---------------------------------------------------------------- the questions

@pytest.mark.parametrize("file", QUESTIONS, ids=lambda f: f.stem)
def test_every_question_runs_on_an_empty_warehouse(db, file):
    ask(db, file.name)


def test_top_skills(db):
    save_and_build(db,
                   himalayas_job(1, description="SQL, Python"), himalayas_job(2, description="SQL"),
                   himalayas_job(3, description="SQL", companyName="B", title="Data Engineer"),
                   himalayas_job(4, description="none", companyName="C"),
                   himalayas_job(5, description="Excel skills", title="Nurse"))    # not a target role
    # Job 2 is the same company, title and country as job 1: a repost, so it is not counted.
    assert ask(db, "1a") == [("SQL", "Language", 2, 67, 2), ("Python", "Language", 1, 33, 1)]


def test_skills_per_week_uses_only_full_weeks(db):
    three_weeks_ago, two_weeks_ago, last_week = (this_monday() - timedelta(days=d) for d in (21, 14, 7))

    def job(number, day, skill):
        return himalayas_job(number, pubDate=int(noon(day).timestamp()), companyName=f"Company {number}",
                             description=skill)

    save_and_clean(db, job(1, three_weeks_ago, "SQL"),   # from before we started
                   job(2, two_weeks_ago, "SQL"), job(3, two_weeks_ago, "none"), job(4, last_week, "SQL"))
    db.execute("update clean.job set first_seen_at = %s", (noon(two_weeks_ago),))
    warehouse.build(db)
    assert ask(db, "1b") == [("SQL", two_weeks_ago, 1, 2, 50, None), ("SQL", last_week, 1, 1, 100, 50)]


def paid(numbers, **changes):
    return [himalayas_job(f"{changes['title']}{n}", companyName=f"Company {n}", minSalary=n * 10000,
                          maxSalary=n * 10000, **changes) for n in numbers]


def test_pay_by_role_and_skill(db):
    save_and_build(db, *paid([1, 2, 3, 4, 50], title="Data Analyst"),
                   *paid([5, 6, 7, 8, 9], title="Data Engineer"),
                   *paid([1, 2, 3, 4], title="Data Scientist"),          # 4 salaries: too few
                   himalayas_job(99, companyName="No salary"))
    assert ask(db, "2a") == [("Data Engineer", 5, 60000, 70000, 80000),
                             ("Data Analyst", 5, 20000, 30000, 40000)]
    assert ask(db, "2b") == [("Python", 14, 40000), ("SQL", 14, 40000)]


def test_pay_by_place(db):
    places = {"US": (["United States", "Canada"], 100000), "world": ([], 50000), "Peru": (["Peru"], 20000),
              "unknown": (None, 30000)}
    jobs = [himalayas_job(f"{name}{n}", companyName=f"{name}{n}", locationRestrictions=countries,
                          minSalary=salary, maxSalary=salary)
            for name, (countries, salary) in places.items() for n in range(5)]
    save_and_build(db, *jobs[:-1])   # the last group has 4 salaries: too few
    assert ask(db, "2c") == [("United States (some also allow other countries)", 5, 100000),
                             ("Anywhere", 5, 50000), ("Other countries only", 5, 20000)]
    save_and_build(db, jobs[-1])
    assert ask(db, "2c")[2] == ("Not given", 5, 30000)


def test_open_to_the_philippines(db):
    save_and_build(db, himalayas_job(1), himalayas_job(2, companyName="B", locationRestrictions=["Peru"]),
                   himalayas_job(3, companyName="C", locationRestrictions=None),
                   remoteok_job(4, location="Worldwide"), himalayas_job(5, title="Nurse"))
    assert ask(db, "3") == [("All target roles", 4, 2, 1, 50), ("Data Analyst", 3, 1, 1, Decimal("33.3")),
                            ("Data Engineer", 1, 1, 0, 100)]


def test_companies_that_keep_hiring(db):
    save_and_build(db,
                   himalayas_job(1, companyName="Steady", title="Data Analyst", pubDate=days_ago(20)),
                   himalayas_job(2, companyName="Steady", title="Data Engineer", pubDate=days_ago(3)),
                   *[himalayas_job(n, companyName="Busy", title=f"Data Analyst {n}", pubDate=days_ago(2))
                     for n in range(3, 8)])
    answer = ask(db, "4")
    assert [row[:4] for row in answer] == [("Steady", 2, 2, "Data Analyst, Data Engineer"),
                                           ("Busy", 1, 5, "Data Analyst")]
