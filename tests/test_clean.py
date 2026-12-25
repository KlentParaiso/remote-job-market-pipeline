"""Cleaning. Most cases here come from real posts. These need a database: see conftest.py."""

import csv
import shutil

import psycopg
import pytest

from pipeline import clean, load
from pipeline.sources import Posting
from tests.test_sources import days_ago, himalayas_job, remoteok_job


def save_and_clean(db, *jobs):
    for source, id_field in (("himalayas", "guid"), ("remoteok", "id")):
        postings = [Posting(source, job[id_field], job) for job in jobs if id_field in job]
        load.save_postings(db, load.start_run(db, source), postings)
    db.commit()
    clean.clean(db)


def rows(db, sql):
    return db.execute(sql).fetchall()


def one(db, columns):
    return db.execute(f"select {columns} from clean.job").fetchone()


def check(db, name):
    return db.execute("select problems, is_serious, details from clean.data_check "
                      "where check_name like %s", (f"%{name}%",)).fetchone()


def per_usd(currency):
    with open(clean.PROJECT / "rules" / "currency.csv", encoding="utf-8") as file:
        return next(float(r["per_usd"]) for r in csv.DictReader(file) if r["currency"] == currency)


# ---------------------------------------------------------------- roles

@pytest.mark.parametrize("title, role", [
    ("Senior Data Analyst - Brno, Czech Republic - Remote", "Data Analyst"),
    ("Data Engineer (GCP / BigQuery)", "Data Engineer"),
    ("Engenheiro de Dados Sênior (4857)", "Data Engineer"),
    ("Sr. Business Intelligence Analyst/Data Engineer", "Data Engineer"),
    ("Vietnam I Senior Analytics Engineer", "Analytics Engineer"),
    ("AI/ML Data Scientist", "Data Scientist"),
    ("Power BI Architect", "Business Intelligence"),
    ("Forward AI Deployment Engineer (FDE)", "AI / ML Engineer"),
    ("Junior AI Automation Engineer", "Automation"),
    ("Analista de Automação (RPA)", "Automation"),
    ("Amazon Listing and Flat File Specialist (Remote, Brazil)", "E-commerce"),
    ("Business Analyst", "Other Analyst"),
    # These look similar but are something else
    ("Automation QA Engineer", "Other"),
    ("Senior / Principal Network Automation Engineer (Data Center)", "Other"),
    ("AI Evaluator - Senior Music Producers & Audio Engineers (7+ Yrs) | USA", "Other"),
    ("Principal Solutions Engineer, Amazon Connect", "Other"),
    ("Data Center Engineer", "Other"),
    ("Analyst Relations Manager", "Other"),
])
def test_role_comes_from_the_title(db, title, role):
    save_and_clean(db, himalayas_job(1, title=title))
    assert one(db, "role") == (role,)


def test_only_our_roles_are_targets(db):
    save_and_clean(db, himalayas_job(1, title="Data Analyst"), himalayas_job(2, title="Business Analyst"),
                   himalayas_job(3, title="Nurse"))
    assert rows(db, "select title from clean.job where is_target_role") == [("Data Analyst",)]


# ---------------------------------------------------------------- salaries

@pytest.mark.parametrize("low, high, currency, period, expected, status", [
    (60000, 80000, "USD", "annual", (60000, 80000), "given"),
    (20, 25, "USD", "hourly", (41600, 52000), "given"),
    (45000, 72000, "PHP", "monthly", "convert x12", "given"),
    (None, 50000, "USD", "annual", (50000, 50000), "given"),
    (None, None, "USD", "annual", (None, None), "not given"),
    (1, 1, "USD", "hourly", (None, None), "not plausible"),              # a real "Chief of Staff"
    (1000000, 1000000, "USD", "annual", (None, None), "not plausible"),
    (90000, 50000, "USD", "annual", (None, None), "not plausible"),
    (500, 900, "XYZ", "monthly", (None, None), "unknown currency or period"),
    (500, 900, "USD", "per project", (None, None), "unknown currency or period"),
])
def test_salary_becomes_dollars_per_year(db, low, high, currency, period, expected, status):
    save_and_clean(db, himalayas_job(1, minSalary=low, maxSalary=high, currency=currency,
                                     salaryPeriod=period))
    if expected == "convert x12":
        expected = (round(low * 12 / per_usd(currency)), round(high * 12 / per_usd(currency)))
    assert one(db, "salary_min_usd_year, salary_max_usd_year, salary_status") == (*expected, status)


def test_remoteok_salary_of_zero_means_not_given(db):
    save_and_clean(db, remoteok_job(1), remoteok_job(2, salary_min=110000, salary_max=135000),
                   remoteok_job(3, salary_min=26, salary_max=32))  # hourly pay saved as yearly
    assert rows(db, "select salary_status from clean.job order by source_job_id") \
        == [("not given",), ("given",), ("not plausible",)]


# ---------------------------------------------------------------- skills

@pytest.mark.parametrize("text, skills", [
    ("<li>SQL</li><li>Python</li>", {"SQL", "Python"}),
    ("Experience with Python, R and SQL", {"SQL", "Python", "R"}),
    ("Our R&amp;D team moves ASAP", set()),
    ("JavaScript is required", {"JavaScript"}),
    ("Advanced MS Excel skills", {"Excel"}),
    ("You excel at details. Excel in a fast team", set()),
    ("Power\u00a0BI and Power&nbsp;BI", {"Power BI"}),
    ("Tools like Zapier, Make, or n8n", {"Zapier", "Make", "n8n"}),
    ("Make sure our spark never fades, and go further", set()),
    ("PySpark on Databricks", {"Spark", "Databricks"}),
    ("PostgreSQL or SQL Server", {"PostgreSQL", "SQL Server", "SQL"}),
    ("Databases such as SQL Server, Oracle and MySQL", {"SQL Server", "SQL", "Oracle", "MySQL"}),
    ("Trusted by Adobe, eBay, JPMorgan Chase, Oracle, the BBC", set()),
    ("Sell on Amazon, Shopify, eBay and more", {"Shopify", "eBay"}),
    ("Seller Central, product listings and PPC",
     {"Amazon Seller / Vendor Central", "Product listings", "Google Ads / PPC"}),
])
def test_skills_come_from_the_description(db, text, skills):
    save_and_clean(db, himalayas_job(1, description=text))
    assert {skill for (skill,) in rows(db, "select skill from clean.job_skill")} == skills


# ---------------------------------------------------------------- places, levels and text

@pytest.mark.parametrize("countries, open_to_philippines, places", [
    (["Philippines", "Vietnam"], True, ["Philippines", "Vietnam"]),
    ([], True, ["Anywhere"]),
    (["United States"], False, ["United States"]),
    (None, None, []),
])
def test_himalayas_places(db, countries, open_to_philippines, places):
    save_and_clean(db, himalayas_job(1, locationRestrictions=countries))
    assert one(db, "open_to_philippines") == (open_to_philippines,)
    assert [p for (p,) in rows(db, "select location from clean.job_location order by 1")] == places


@pytest.mark.parametrize("text, open_to_philippines, places", [
    ("Worldwide", True, ["Anywhere"]),
    ("US Only", False, ["United States"]),
    ("Asia", None, ["Asia"]),   # usually one country in Asia, so we do not know
    ("", None, []),
])
def test_remoteok_places(db, text, open_to_philippines, places):
    save_and_clean(db, remoteok_job(1, location=text))
    assert one(db, "open_to_philippines") == (open_to_philippines,)
    assert [p for (p,) in rows(db, "select location from clean.job_location")] == places
    assert check(db, "location.csv") == (0, False, None)


def test_a_new_remoteok_place_is_kept_and_reported(db):
    save_and_clean(db, remoteok_job(1, location="Cebu City"))
    assert one(db, "open_to_philippines") == (None,)
    assert rows(db, "select location from clean.job_location") == [("Cebu City",)]
    assert check(db, "location.csv") == (1, False, "Cebu City")


@pytest.mark.parametrize("levels, expected", [
    (["Senior"], "Senior"), (["Mid-level", "Entry-level"], "Entry"), ([], None), (None, None)])
def test_himalayas_level(db, levels, expected):
    save_and_clean(db, himalayas_job(1, seniority=levels))
    assert one(db, "seniority") == (expected,)


def test_remoteok_level_and_broken_text(db):
    broken = "Senior Counsel II – Womenʼs Health".encode().decode("latin-1")
    save_and_clean(db, remoteok_job(1, position=broken, company="Café Ünal"))
    assert one(db, "title, seniority, company") \
        == ("Senior Counsel II – Womenʼs Health", "Senior", "Café Ünal")


# ---------------------------------------------------------------- running every day

def test_cleaning_twice_gives_the_same_result(db):
    everything = ("select * from clean.job order by job_id", "select * from clean.job_skill order by 1, 2",
                  "select * from clean.job_location order by 1, 2")
    save_and_clean(db, himalayas_job(1), himalayas_job(2, locationRestrictions=[]), remoteok_job(3))
    before = [rows(db, sql) for sql in everything]
    clean.clean(db)
    assert [rows(db, sql) for sql in everything] == before and len(before[0]) == 3


def test_an_edited_post_updates_its_row(db):
    save_and_clean(db, himalayas_job(1, description="SQL"))
    save_and_clean(db, himalayas_job(1, description="Python", minSalary=50000, maxSalary=60000))
    assert rows(db, "select salary_min_usd_year from clean.job") == [(50000,)]
    assert rows(db, "select skill from clean.job_skill") == [("Python",)]


def test_a_changed_rule_applies_to_posts_we_already_have(db, monkeypatch, tmp_path):
    save_and_clean(db, himalayas_job(1, title="Nurse"))
    for folder in ("rules", "transform"):
        shutil.copytree(clean.PROJECT / folder, tmp_path / folder)
    with open(tmp_path / "rules" / "role.csv", "a", encoding="utf-8") as file:
        file.write("50,Healthcare,true,nurse,\n")
    monkeypatch.setattr(clean, "PROJECT", tmp_path)
    clean.clean(db)
    assert one(db, "role, is_target_role") == ("Healthcare", True)


def test_a_broken_rule_leaves_yesterdays_tables_alone(db, monkeypatch, tmp_path):
    save_and_clean(db, himalayas_job(1))
    for folder in ("rules", "transform"):
        shutil.copytree(clean.PROJECT / folder, tmp_path / folder)
    with open(tmp_path / "rules" / "skill.csv", "a", encoding="utf-8") as file:
        file.write("Broken,Test,(oops\n")
    monkeypatch.setattr(clean, "PROJECT", tmp_path)
    with pytest.raises(psycopg.Error, match="invalid regular expression"):
        clean.clean(db)
    db.rollback()
    assert {skill for (skill,) in rows(db, "select skill from clean.job_skill")} == {"SQL", "Python"}
    assert rows(db, "select 1 from rules.skill where skill = 'Broken'") == []


def test_reposts_are_marked(db):
    in_the_us = {"title": "Lead Engineer", "locationRestrictions": ["United States"]}
    save_and_clean(db,
                   himalayas_job(1, **in_the_us, pubDate=days_ago(100)),
                   himalayas_job(2, **in_the_us, pubDate=days_ago(30)),    # 70 days later: a new job
                   himalayas_job(3, **in_the_us, companyName="Other"),
                   himalayas_job(4, title="Lead Engineer", locationRestrictions=["Philippines"]),
                   remoteok_job(5, position="lead engineer ", company="ACME", location="US Only"))
    assert rows(db, "select source_job_id from clean.job where is_repost") == [("5",)]


def test_an_expired_post_is_removed_but_its_facts_stay(db):
    old = himalayas_job(1, pubDate=days_ago(61), expiryDate=days_ago(1), minSalary=50000,
                        maxSalary=60000)
    save_and_clean(db, old, himalayas_job(2))
    clean.clean(db)  # and again the next day
    assert rows(db, "select source_job_id from raw.job_posting") == [(himalayas_job(2)["guid"],)]
    assert rows(db, "select title, url, role, company, salary_min_usd_year from clean.job "
                    "where title is null") == [(None, None, "Data Analyst", "Acme", 50000)]
    assert rows(db, "select count(*) from clean.job_skill group by job_id") == [(2,), (2,)]
    assert check(db, "without a title") == (0, False, None)


def test_a_post_with_a_bad_date_is_reported_and_the_rest_is_cleaned(db):
    save_and_clean(db, himalayas_job(0, pubDate="soon"), *[himalayas_job(n) for n in range(1, 30)])
    assert rows(db, "select count(*) from clean.job") == [(29,)]
    assert check(db, "could not be cleaned") == (1, False, None)   # 1 of 30: worth knowing
    save_and_clean(db, *[himalayas_job(n, pubDate="soon") for n in range(40, 45)])
    assert check(db, "could not be cleaned") == (6, True, None)    # 6 of 35: something is wrong
