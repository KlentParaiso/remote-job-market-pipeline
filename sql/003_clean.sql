-- Layer 2: CLEAN
-- "rules" holds the lists in the rules/ folder. "clean" holds the result.

create schema if not exists rules;
create schema if not exists clean;

create table if not exists rules.role (
    priority  integer primary key,   -- the first rule that matches the title wins
    role      text    not null,
    is_target boolean not null,      -- a role this project is about
    include   text    not null,
    exclude   text
);

create table if not exists rules.skill (
    skill    text primary key,
    category text not null,
    pattern  text not null
);

create table if not exists rules.currency (
    currency text    primary key,
    per_usd  numeric not null,       -- how much of it you get for 1 US dollar
    as_of    date    not null
);

create table if not exists rules.location (
    remoteok_text       text    primary key,
    location            text    not null,
    open_to_philippines boolean not null
);

-- One row per job post.
create table if not exists clean.job (
    job_id              bigint generated always as identity primary key,
    source              text        not null,
    source_job_id       text        not null,
    title               text,                  -- emptied when the post expires
    company             text        not null,
    role                text        not null,
    is_target_role      boolean     not null,
    seniority           text,                  -- null = the post does not say
    employment_type     text,                  -- null = the post does not say
    posted_at           timestamptz not null,
    expires_at          timestamptz not null,
    salary_min_usd_year integer,               -- filled only when salary_status = 'given'
    salary_max_usd_year integer,
    salary_status       text        not null,
    open_to_philippines boolean,               -- null = the post does not say
    is_repost           boolean     not null default false,
    repost_key          text        not null,  -- company + title, to recognise a repost
    url                 text,                  -- emptied when the post expires
    first_seen_at       timestamptz not null,
    last_seen_at        timestamptz not null,
    unique (source, source_job_id)
);

create index if not exists job_repost_key_idx on clean.job (repost_key);

create table if not exists clean.job_skill (
    job_id bigint not null references clean.job (job_id) on delete cascade,
    skill  text   not null,
    primary key (job_id, skill)
);

create table if not exists clean.job_location (
    job_id   bigint not null references clean.job (job_id) on delete cascade,
    location text   not null,
    primary key (job_id, location)
);

-- "35000" becomes 35000. Anything that is not a number becomes empty instead of an error.
create or replace function clean.to_number(value text) returns numeric
language sql immutable as $$
    select case when pg_input_is_valid(value, 'numeric') then value::numeric end
$$;

create or replace function clean.to_time(value text) returns timestamptz
language sql stable as $$
    select case when pg_input_is_valid(value, 'timestamptz') then value::timestamptz end
$$;

-- RemoteOK sends some characters broken: an apostrophe arrives as three odd ones.
-- The bytes are right but were read with the wrong alphabet, so read them again.
create or replace function clean.repair_text(value text) returns text
language plpgsql immutable as $$
begin
    return convert_from(convert_to(value, 'LATIN1'), 'UTF8');
exception when others then
    return value;   -- it was not broken: keep it as it is
end
$$;

-- The newest version of every post that is still in the raw table.
create or replace view clean.latest_post as
select distinct on (post.source, post.source_job_id)
       post.source,
       post.source_job_id,
       post.payload,
       min(post.first_seen_at) over same_post as first_seen_at,
       max(post.last_seen_at)  over same_post as last_seen_at
from raw.job_posting post
window same_post as (partition by post.source, post.source_job_id)
order by post.source, post.source_job_id, post.last_seen_at desc, post.first_seen_at desc;

-- Quality checks. Look at them any time with: select * from clean.data_check;
-- A serious problem makes the daily run fail, so GitHub sends an email.
create or replace view clean.data_check as
select 'posts that could not be cleaned' as check_name,
       count(*) filter (where job.job_id is null) as problems,
       count(*) filter (where job.job_id is null) > count(*) * 0.05 as is_serious,   -- over 5%
       null::text as details
from clean.latest_post
left join clean.job using (source, source_job_id)
union all
select 'open jobs without a title', count(*), count(*) > 0, null
from clean.job where title is null and expires_at > now()
union all
select 'salaries where the minimum is above the maximum', count(*), count(*) > 0, null
from clean.job where salary_min_usd_year > salary_max_usd_year
union all
select 'jobs posted in the future', count(*), false, null
from clean.job where posted_at > now() + interval '1 day'
union all
select 'salaries in a currency or period we do not know', count(*), false, null
from clean.job where salary_status = 'unknown currency or period'
union all
select 'salaries that cannot be right, so not used', count(*), false, null
from clean.job where salary_status = 'not plausible'
union all
select 'RemoteOK places missing from rules/location.csv', count(distinct place), false,
       string_agg(distinct place, ', ')
from clean.latest_post
cross join lateral (select trim(payload ->> 'location') as place) as given
where source = 'remoteok' and place <> ''
  and not exists (select 1 from rules.location where remoteok_text = place)
union all
select 'target jobs where we found no skill', count(*), false, null
from clean.job
where is_target_role and not exists (select 1 from clean.job_skill where job_skill.job_id = job.job_id);
