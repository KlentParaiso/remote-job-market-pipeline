-- Question 1, part 2: is the demand for the top 10 skills changing?
-- It compares percentages, because the number of new jobs is different every week.
-- Only full weeks count. The first one is December 28 to January 3, so this is empty before that.

with target_job as (
    select job_key, week_start, count(*) over (partition by week_start) as jobs_that_week
    from warehouse.fact_job_posting
    join warehouse.dim_role using (role_key)
    join warehouse.dim_date on date_key = posted_date_key
    where is_target_role and not is_repost and is_full_week

), top_skill as (
    select skill_key
    from target_job
    join warehouse.bridge_job_skill using (job_key)
    group by skill_key
    order by count(*) desc, skill_key
    limit 10

), per_week as (
    select skill, week_start, jobs_that_week, count(*) as jobs,
           round(100.0 * count(*) / jobs_that_week) as percent_of_jobs
    from target_job
    join warehouse.bridge_job_skill using (job_key)
    join top_skill using (skill_key)
    join warehouse.dim_skill using (skill_key)
    group by skill, week_start, jobs_that_week
)
select skill, week_start, jobs, jobs_that_week, percent_of_jobs,
       percent_of_jobs - lag(percent_of_jobs) over (partition by skill order by week_start) as change
from per_week
order by skill, week_start;
