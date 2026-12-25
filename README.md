# Remote Job Market Data Pipeline

Collects remote job posts every day, stores them in PostgreSQL, and prepares them for
analysis: which skills are in demand, what they pay, and where people can work from.

[![The dashboard: 5 of 202 jobs are open to people in the Philippines](dashboard/overview.png)](dashboard)

*December 25, 2026: only 5 of 202 data, AI, automation and e-commerce jobs were clearly open to people in the
Philippines. [See all four pages](dashboard).*

```mermaid
flowchart LR
    A[Himalayas API] --> C[Python collector]
    B[RemoteOK API] --> C
    C --> D[(raw)]
    D --> E[(clean)]
    E --> F[(warehouse)]
    F --> G[Power BI]
    H[GitHub Actions, daily] -.-> C
```

| Part | Status |
|---|---|
| 1. Collect and store raw data | Running daily since December 25, 2026 |
| 2. Clean the data | Running daily since December 25, 2026 |
| 3. Star schema warehouse ([design](docs/warehouse_design.md)) | Running daily since December 25, 2026 |
| 4. Power BI dashboard ([pages and design](dashboard)) | Done. Refresh it in Power BI for new numbers. |

## What Part 1 handles

- **Running twice is safe.** The same post is never saved twice.
- **Edited posts keep their history.** A changed salary creates a new version, and edits are
  counted apart from new posts.
- **A late or missed day is covered.** Each run reads the last two days, not just today.
- **Bad posts are rejected and counted**, for example a post without a title.
- **One job board failing does not stop the other.** The run is still marked as failed.
- **A changed or empty feed stops that source** instead of quietly saving nothing.
- **Every run is logged** in `ops.pipeline_run`.

## A bug the first real runs caught

On the second run, all 100 RemoteOK posts came back as edited, although nobody had edited them.
Comparing both versions of each post showed only one difference: the description. RemoteOK ends it
with an anti-spam note that contains the IP address of whoever downloads the post, and GitHub uses
a different computer for every run.

Left alone, this would have saved every RemoteOK post again each day. The collector now removes
that note, a test repeats the problem, and the run report warns when most posts look edited.

## What Part 2 does

Every run cleans all the posts we have, in five SQL steps (`transform/`):

1. **One row per job** in `clean.job`: role, level, company, dates, and a yearly salary in US dollars.
2. **Skills** in `clean.job_skill`, found in the title and description.
3. **Places** in `clean.job_location`, and whether the job is open to the Philippines.
4. **Reposts** are marked, so one job is not counted twice.
5. **Expired posts are removed.** Only the facts needed for statistics stay.

The rules are plain lists that anyone can edit on GitHub. The next run applies a change to every
post that has not expired.

| List | What it decides |
|---|---|
| [`rules/role.csv`](rules/role.csv) | Which titles belong to which role. The first match wins. |
| [`rules/skill.csv`](rules/skill.csv) | Which words count as which skill |
| [`rules/currency.csv`](rules/currency.csv) | Exchange rates |
| [`rules/location.csv`](rules/location.csv) | What RemoteOK's place names mean |

Real posts are messy, so some rules exist because of posts we really found:

- A "Chief of Staff" paid $1 an hour, and hourly pay saved as a yearly salary. Yearly pay under
  $3,000 or over $600,000 is marked as `not plausible` and not used.
- Broken characters from RemoteOK, which are repaired.
- The same job posted twice. The later one is marked with `is_repost`, but only if it is for the same
  country. Many companies post one title once per country, and those are separate jobs.
- RemoteOK's "Asia" usually means one country, often India. So it does not count as open to the
  Philippines: `open_to_philippines` stays empty.

**Quality checks** run after every cleaning: `select * from clean.data_check;`. A serious problem
makes the run fail, so GitHub sends an email. If a cleaning step fails, yesterday's tables stay.

## What Part 3 does

After the cleaning, four SQL steps (`warehouse/`) arrange the jobs in a star schema: one table with the
jobs, and tables around it for companies, roles, dates, skills and places.

```mermaid
flowchart LR
    C[dim_company] --- F[(fact_job_posting)]
    R[dim_role] --- F
    D[dim_date] --- F
    F --- BS[bridge_job_skill] --- S[dim_skill]
    F --- BL[bridge_job_location] --- L[dim_location]
```

It answers four questions, with the queries in [`questions/`](questions):

1. Which skills are asked for most, and is that changing?
2. Which roles and skills pay more?
3. How many jobs are open to people in the Philippines?
4. Which companies keep hiring?

The [design page](docs/warehouse_design.md) explains the choices. The most important ones:

- **One row is one job post**, so a job never counts twice because it stays open longer.
- **Only full weeks are compared.** The first weeks were only partly collected, and would look like growth
  that never happened.
- **No job titles or links**, so a dashboard built on it shows totals and not the job boards' posts.
- **It must match the clean tables.** Any difference makes the run fail: `select * from warehouse.data_check;`

## What Part 4 does

A Power BI dashboard reads the warehouse and shows the answers on four pages: Overview, Skills, Pay and
Who's hiring. It connects with a read-only login that sees only the warehouse. The
[dashboard page](dashboard) has the pictures, the design choices, and the steps to open it.

## Set up

1. **Database.** Create a free project on [Supabase](https://supabase.com). Use only letters
   and numbers in the database password, because symbols can break the connection string.
2. **Code.** Put these files in a GitHub repository.
3. **Secret.** In Supabase, click **Connect > Direct > Session pooler** and copy the string.
   Replace `[YOUR-DATABASE-PASSWORD]` with your password. In GitHub, go to **Settings > Secrets
   and variables > Actions > New repository secret**, name it `DATABASE_URL`, and paste the string.
4. **Run.** Open **Actions > Daily collection > Run workflow**.

It then runs once a day. The schedule says 7:17 AM Philippine time, but GitHub can start it hours
late: the first one started at 11:03 AM. That is fine, because each run reads back two days. GitHub
turns schedules off after 60 days without any activity in a public repository; you can turn it back
on in the Actions tab.

Paste any query from `questions/` in the Supabase SQL editor to see the answer. To see the jobs
themselves:

```sql
select title, company, salary_min_usd_year, salary_max_usd_year, posted_at, url
from clean.job
where role = 'Data Analyst' and open_to_philippines
order by posted_at desc;
```

`ops.pipeline_run` has the log of every run.

## Run it on your computer (optional)

```
pip install -r requirements.txt
python -m pipeline.run --dry-run
```

`--dry-run` shows what the job boards return and saves nothing.

## Limits of this data

- It follows the roles listed in `pipeline/sources.py`, not the whole remote job market.
- The Himalayas search is broad, so many posts are for other jobs. Part 2 labels the role of each
  post, and `is_target_role` separates the ones this project is about.
- It counts new posts, not open jobs. The job boards share their newest posts, so an older job can
  still be open without being seen again.
- RemoteOK shares only its newest 100 posts, so a missed week cannot be recovered.
- In the first run, 42% of posts gave a salary, so pay results come from a smaller group of jobs.
- Pay depends mostly on the place. On December 25, 2026, the middle salary was $130,000 for the 63 target
  jobs open to the United States or to anywhere, and $24,081 for the 18 others. So comparing roles or skills without
  looking at the place is misleading: see `questions/2c_pay_by_place.sql`.
- Hourly pay is turned into a full-time year (2,080 hours), also for part-time jobs.
- A skill counts when the post mentions it, even if it is only nice to have.
- `open_to_philippines` comes from the place the job board gives. The post itself can say something else,
  so read it before you apply.
- Exchange rates do not update by themselves. `rules/currency.csv` says which day they are from.

## Data sources and rules

Job data comes from [Himalayas](https://himalayas.app) and [Remote OK](https://remoteok.com).
This project publishes totals and trends, not the job posts themselves. Raw posts stay in a
private database and are never added to this repository. Himalayas asks that jobs are removed
once they expire, so the cleaning step deletes expired posts and keeps only the facts needed for
statistics.

Exchange rates: [Rates By Exchange Rate API](https://www.exchangerate-api.com).
