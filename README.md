# Remote Job Market Data Pipeline

Collects remote job posts every day, stores them in PostgreSQL, and prepares them for
analysis: which skills are in demand, what they pay, and where people can work from.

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
| 2. Clean the data | Next |
| 3. Star schema warehouse ([design](docs/warehouse_design.md)) | Designing |
| 4. Power BI dashboard | Planned |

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

## Set up

1. **Database.** Create a free project on [Supabase](https://supabase.com). Use only letters
   and numbers in the database password, because symbols can break the connection string.
2. **Code.** Put these files in a GitHub repository.
3. **Secret.** In Supabase, click **Connect > Direct > Session pooler** and copy the string.
   Replace `[YOUR-DATABASE-PASSWORD]` with your password. In GitHub, go to **Settings > Secrets
   and variables > Actions > New repository secret**, name it `DATABASE_URL`, and paste the string.
4. **Run.** Open **Actions > Daily collection > Run workflow**.

It then runs every day at about 7:17 AM Philippine time. GitHub turns schedules off after
60 days without any activity in a public repository; you can turn it back on in the Actions tab.

Check the result in the Supabase SQL editor:

```sql
select source, status, rows_fetched, rows_new, rows_edited, started_at
from ops.pipeline_run
order by run_id desc;
```

## Run it on your computer (optional)

```
pip install -r requirements.txt
python -m pipeline.run --dry-run
```

`--dry-run` shows what the job boards return and saves nothing.

## Limits of this data

- It follows the roles listed in `pipeline/sources.py`, not the whole remote job market.
- The Himalayas search is broad. In the first run, about 4 in 10 of its posts had one of these
  roles in the title, so Part 2 has to label the role of each post.
- It counts new posts, not open jobs. The job boards share their newest posts, so an older job can
  still be open without being seen again.
- RemoteOK shares only its newest 100 posts, so a missed week cannot be recovered.
- In the first run, 42% of posts gave a salary, so pay results come from a smaller group of jobs.

## Data sources and rules

Job data comes from [Himalayas](https://himalayas.app) and [Remote OK](https://remoteok.com).
This project publishes totals and trends, not the job posts themselves. Raw posts stay in a
private database and are never added to this repository. Himalayas asks that jobs are removed
once they expire, so Part 2 will delete the text of expired posts and keep only the facts
needed for statistics.
