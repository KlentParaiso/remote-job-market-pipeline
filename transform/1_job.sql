-- One clean row per job post. Running this again updates the same rows.

with both_boards as (   -- step 1: give both job boards the same columns

    select source, source_job_id, first_seen_at, last_seen_at,
           payload ->> 'title'       as title,
           payload ->> 'companyName' as company,
           to_timestamp(clean.to_number(payload ->> 'pubDate')::float)    as posted_at,
           to_timestamp(clean.to_number(payload ->> 'expiryDate')::float) as expires_at,
           case   -- a post can list several levels: take the lowest one it accepts
               when payload -> 'seniority' ? 'Entry-level' then 'Entry'
               when payload -> 'seniority' ? 'Mid-level'   then 'Mid'
               when payload -> 'seniority' ? 'Senior'      then 'Senior'
               when payload -> 'seniority' ? 'Manager'     then 'Manager'
               when payload -> 'seniority' ? 'Director'    then 'Director'
               when payload -> 'seniority' ? 'Executive'   then 'Executive'
           end as seniority,
           payload ->> 'employmentType' as employment_type,
           clean.to_number(payload ->> 'minSalary') as salary_min,
           clean.to_number(payload ->> 'maxSalary') as salary_max,
           upper(payload ->> 'currency')     as currency,
           lower(payload ->> 'salaryPeriod') as salary_period,
           case when jsonb_typeof(payload -> 'locationRestrictions') = 'array'
                then payload -> 'locationRestrictions' = '[]'   -- empty list = anywhere
                     or payload -> 'locationRestrictions' ? 'Philippines'
           end as open_to_philippines,
           payload ->> 'guid' as url
    from clean.latest_post
    where source = 'himalayas'

    union all

    select post.source, post.source_job_id, post.first_seen_at, post.last_seen_at,
           clean.repair_text(post.payload ->> 'position'),
           clean.repair_text(post.payload ->> 'company'),
           clean.to_time(post.payload ->> 'date'),
           clean.to_time(post.payload ->> 'date') + interval '60 days',   -- they give no expiry date
           case   -- RemoteOK has no level, so read it from the title
               when post.payload ->> 'position' ~* '\m(intern|internship|junior|jr|entry|trainee)\M' then 'Entry'
               when post.payload ->> 'position' ~* '\m(vp|vice president|chief)\M'                   then 'Executive'
               when post.payload ->> 'position' ~* '\m(director|head)\M'                             then 'Director'
               when post.payload ->> 'position' ~* '\m(senior|sr|staff|principal|lead)\M'            then 'Senior'
               when post.payload ->> 'position' ~* '\mmanager\M'                                     then 'Manager'
           end,
           null,
           nullif(clean.to_number(post.payload ->> 'salary_min'), 0),     -- 0 means "not given"
           nullif(clean.to_number(post.payload ->> 'salary_max'), 0),
           'USD', 'annual',
           place.open_to_philippines,
           post.payload ->> 'url'
    from clean.latest_post post
    left join rules.location place on place.remoteok_text = trim(post.payload ->> 'location')
    where post.source = 'remoteok'

), in_dollars as (      -- step 2: every salary as US dollars per year

    select both_boards.*,
           round(coalesce(salary_min, salary_max) * times_per_year / per_usd) as usd_min,
           round(coalesce(salary_max, salary_min) * times_per_year / per_usd) as usd_max
    from both_boards
    left join rules.currency using (currency)
    left join (values ('hourly', 2080), ('daily', 260), ('weekly', 52),   -- 2080 = 40 hours x 52 weeks
                      ('monthly', 12), ('annual', 1), ('yearly', 1)
              ) as period (salary_period, times_per_year) using (salary_period)

), judged as (          -- step 3: can we trust the salary?

    select in_dollars.*,
           case
               when coalesce(salary_min, salary_max) is null then 'not given'
               when usd_min is null                          then 'unknown currency or period'
               when usd_min < 3000 or usd_max > 600000
                    or usd_min > usd_max                     then 'not plausible'
               else 'given'
           end as salary_status
    from in_dollars
)

insert into clean.job as job
      (source, source_job_id, title, company, role, is_target_role, seniority, employment_type,
       posted_at, expires_at, salary_min_usd_year, salary_max_usd_year, salary_status,
       open_to_philippines, repost_key, url, first_seen_at, last_seen_at)
select source, source_job_id, trim(title), trim(company), rule.role, rule.is_target,
       seniority, employment_type, posted_at, coalesce(expires_at, posted_at + interval '60 days'),
       case when salary_status = 'given' then usd_min end,
       case when salary_status = 'given' then usd_max end,
       salary_status, open_to_philippines,
       md5(lower(trim(company)) || '|' || lower(trim(title))),
       url, first_seen_at, last_seen_at
from judged
cross join lateral (    -- the first rule that matches the title decides the role
    select role, is_target from rules.role
    where title ~* include and (exclude is null or title !~* exclude)
    order by priority limit 1
) rule
where posted_at is not null
on conflict (source, source_job_id) do update
set title = excluded.title, company = excluded.company, role = excluded.role,
    is_target_role = excluded.is_target_role, seniority = excluded.seniority,
    employment_type = excluded.employment_type, posted_at = excluded.posted_at,
    expires_at = excluded.expires_at, salary_min_usd_year = excluded.salary_min_usd_year,
    salary_max_usd_year = excluded.salary_max_usd_year, salary_status = excluded.salary_status,
    open_to_philippines = excluded.open_to_philippines, repost_key = excluded.repost_key,
    url = excluded.url, first_seen_at = least(job.first_seen_at, excluded.first_seen_at),
    last_seen_at = greatest(job.last_seen_at, excluded.last_seen_at);

-- The same company posting the same title again within 60 days is a repost, not a new job.
with checked as (
    select job_id, exists (
               select 1 from clean.job earlier
               where earlier.repost_key = later.repost_key
                 and (earlier.posted_at, earlier.job_id) < (later.posted_at, later.job_id)
                 and earlier.posted_at > later.posted_at - interval '60 days'
           ) as is_repost
    from clean.job later
)
update clean.job
set is_repost = checked.is_repost
from checked
where checked.job_id = job.job_id and checked.is_repost <> job.is_repost;
