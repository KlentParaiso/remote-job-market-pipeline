-- A repost is the same company posting the same title again, for the same country, within 60 days.
-- The same title for ANOTHER country is a separate job: people from there can only apply to that one.

with checked as (
    select job_id, exists (
               select 1 from clean.job earlier
               where earlier.repost_key = later.repost_key
                 and (earlier.posted_at, earlier.job_id) < (later.posted_at, later.job_id)
                 and earlier.posted_at > later.posted_at - interval '60 days'
                 and exists (select location from clean.job_location where job_id = earlier.job_id
                             intersect
                             select location from clean.job_location where job_id = later.job_id)
           ) as is_repost
    from clean.job later
)
update clean.job
set is_repost = checked.is_repost
from checked
where checked.job_id = job.job_id and checked.is_repost <> job.is_repost;
