# Warehouse design (draft)

The warehouse turns the clean job posts into tables that answer questions quickly. The cleaning
itself is built: see `rules/` and `transform/`.

## Questions it must answer

1. Which skills are asked for most, and is that changing?
2. Which roles and skills pay more?
3. How many jobs are open to people in the Philippines?
4. Which companies keep hiring?

## Star schema

```mermaid
erDiagram
    dim_company  ||--o{ fact_job_posting : "posted by"
    dim_role     ||--o{ fact_job_posting : "is a"
    dim_date     ||--o{ fact_job_posting : "posted on"
    fact_job_posting ||--o{ job_skill    : "asks for"
    dim_skill    ||--o{ job_skill        : ""
    fact_job_posting ||--o{ job_location : "open to"
    dim_location ||--o{ job_location     : ""

    fact_job_posting {
        bigint job_key PK
        text   source
        text   source_job_id
        int    company_key FK
        int    role_key FK
        int    posted_date_key FK
        text   seniority
        numeric salary_min_usd_year
        numeric salary_max_usd_year
        timestamptz first_seen_at
        timestamptz last_seen_at
    }
```

`job_skill` and `job_location` are link tables. One job can ask for many skills
and be open to many countries, so those cannot be single columns.

## Decision 1: what is one row in `fact_job_posting`?

| Option | One row is | Good for | Cost |
|---|---|---|---|
| A | one job post | Counting jobs, skills, salaries | Cannot show day-by-day changes directly |
| B | one job post on one day | Counting open jobs per day | The same job is counted many times by mistake |

**Decision:** A. One row is one job post.

**Reason:** A job should count once, however long it stays open. With option B, a job open for
30 days becomes 30 rows, so its skills and salary would be counted 30 times by mistake.

**What this cannot tell us:** how many jobs are open on a given day. The collector reads the
newest posts, so an older job can still be open without being seen again. `last_seen_at` says when
we last saw a post, not when the job closed. The dashboard counts **new jobs per week**, by the
date they were posted.

## Rules for cleaning

- Salary: compare only after converting to USD per year. Real posts mix yearly, monthly and hourly
  pay, in USD, EUR, GBP, CAD, BRL, INR, PHP and VND. `0` means "not given", not free work.
- Role: label it from the title, because the job board search also returns many other jobs.
- RemoteOK text has broken characters (`â` where an apostrophe or dash should be). Repair them.
- Empty `locationRestrictions` on Himalayas means worldwide, not unknown.
- The same company posting the same title again within 60 days, for the same country, is one job.
  The later post is kept, but marked with `is_repost` so it is not counted twice.
