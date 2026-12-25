# Warehouse design

The warehouse arranges the clean jobs so that questions are easy to answer. It is built by the SQL
steps in `warehouse/`, right after the cleaning, on every run.

## The questions

| Question | Query |
|---|---|
| 1. Which skills are asked for most, and is that changing? | [`1a`](../questions/1a_top_skills.sql), [`1b`](../questions/1b_skills_per_week.sql) |
| 2. Which roles and skills pay more? | [`2a`](../questions/2a_pay_by_role.sql), [`2b`](../questions/2b_pay_by_skill.sql), [`2c`](../questions/2c_pay_by_place.sql) |
| 3. How many jobs are open to people in the Philippines? | [`3`](../questions/3_open_to_philippines.sql) |
| 4. Which companies keep hiring? | [`4`](../questions/4_companies_hiring.sql) |

## Star schema

The jobs are in the middle (the **fact** table). Around them are lookup tables (the **dimensions**)
that say who, what, when and where.

```mermaid
erDiagram
    dim_company  ||--o{ fact_job_posting : "posted by"
    dim_role     ||--o{ fact_job_posting : "is a"
    dim_date     ||--o{ fact_job_posting : "posted on"
    fact_job_posting ||--o{ bridge_job_skill    : "asks for"
    dim_skill        ||--o{ bridge_job_skill    : ""
    fact_job_posting ||--o{ bridge_job_location : "open to"
    dim_location     ||--o{ bridge_job_location : ""

    fact_job_posting {
        bigint  job_key PK
        integer company_key FK
        integer role_key FK
        integer posted_date_key FK
        text    source
        text    seniority
        text    employment_type
        text    open_to_philippines
        boolean is_repost
        integer salary_min_usd_year
        integer salary_max_usd_year
        integer salary_mid_usd_year
    }
    dim_company {
        integer company_key PK
        text    company
    }
    dim_role {
        integer role_key PK
        text    role
        boolean is_target_role
    }
    dim_skill {
        integer skill_key PK
        text    skill
        text    category
    }
    dim_location {
        integer location_key PK
        text    location
    }
    dim_date {
        integer date_key PK
        date    date
        text    day_name
        date    week_start
        date    month_start
        text    month_name
        integer year
        boolean is_full_week
    }
```

## Decisions

### 1. One row in the fact table is one job post

| Option | One row is | Good for | Cost |
|---|---|---|---|
| A | one job post | Counting jobs, skills, salaries | Cannot show day-by-day changes directly |
| B | one job post on one day | Counting open jobs per day | The same job is counted many times by mistake |

**A.** A job should count once, however long it stays open. With option B, a job open for 30 days
becomes 30 rows, so its skills and salary would count 30 times by mistake.

This means the warehouse cannot say how many jobs are open on a given day. The job boards only share
their newest posts, so an older job can still be open without being seen again. Reports count **new
jobs per week**, by the date they were posted.

### 2. Skills and places have their own tables

One job asks for many skills and can be open to many countries, so those cannot be single columns.
A bridge table has one row for each job and skill (or place).

Adding up jobs per skill gives more than the number of jobs, because one job counts for each of its
skills. That is why the queries show percentages of jobs.

### 3. Companies, roles, skills and places keep their number

The dimensions are updated with `MERGE`: new rows are added and existing rows keep their key. The fact
and bridge tables are emptied and filled again. All steps run in one transaction, so a report never sees
half a warehouse, and a failed step leaves the tables of the last good run.

Refilling 45,000 jobs, about a year of data, took 5 seconds in a test. Loading only the changes would
be faster, but it is harder to get right and not needed at this size.

### 4. Missing text says "Not given", and a missing salary stays empty

"Not given" is a choice people can see and filter in a report. A salary of 0 would pull every average
down, so a missing salary stays empty and is skipped.

### 5. Only full weeks are compared

The first posts we collected go back to December 3, 2026, but only a few posts from those first weeks
were still in reach. Next to a later, complete week, that would look like growth that never happened.
`dim_date.is_full_week` marks the weeks we collected from Monday to Sunday. The first one is
December 28 to January 3.

### 6. No job titles and no links

The job boards do not want their posts passed on. The warehouse only has facts for statistics, so a
dashboard built on it is safe to share. `job_key` is the same number as `clean.job.job_id`, so any
number can still be traced back to the post in the private database.

## Is it correct?

After every run, `warehouse.data_check` compares the warehouse with the clean tables: the number of jobs,
job skills and job places, and the salaries added up. Any difference makes the run fail, so GitHub sends
an email.
