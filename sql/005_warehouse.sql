-- Layer 3: WAREHOUSE
-- A star schema: the jobs in the middle (fact), and lookup tables around them (dim).
-- It holds no job titles and no links, so a dashboard built on it shows totals, not job posts.

create schema if not exists warehouse;

create table if not exists warehouse.dim_company (
    company_key integer generated always as identity primary key,
    company     text not null
);
create unique index if not exists dim_company_name_idx
    on warehouse.dim_company (lower(company));   -- "agiloft" and "Agiloft" are one company

create table if not exists warehouse.dim_role (
    role_key       integer generated always as identity primary key,
    role           text    not null unique,
    is_target_role boolean not null              -- a role this project is about
);

create table if not exists warehouse.dim_skill (
    skill_key integer generated always as identity primary key,
    skill     text not null unique,
    category  text not null
);

create table if not exists warehouse.dim_location (
    location_key integer generated always as identity primary key,
    location     text not null unique
);

-- One row per day, also for days without jobs, so charts have no gaps.
create table if not exists warehouse.dim_date (
    date_key     integer primary key,            -- 20261225
    date         date    not null unique,
    day_name     text    not null,
    week_start   date    not null,               -- the Monday of that week
    month_start  date    not null,
    month_name   text    not null,
    year         integer not null,
    is_full_week boolean not null                -- we collected this whole week: safe to compare
);

-- One row per job post.
create table if not exists warehouse.fact_job_posting (
    job_key             bigint  primary key,     -- the same number as clean.job.job_id
    company_key         integer not null references warehouse.dim_company,
    role_key            integer not null references warehouse.dim_role,
    posted_date_key     integer not null references warehouse.dim_date,
    source              text    not null,
    seniority           text    not null,        -- 'Not given' when the post does not say
    employment_type     text    not null,
    open_to_philippines text    not null check (open_to_philippines in ('Yes', 'No', 'Not sure')),
    is_repost           boolean not null,        -- leave these out when you count jobs
    salary_min_usd_year integer,                 -- empty when there is no salary we can use:
    salary_max_usd_year integer,                 -- a 0 would pull every average down
    salary_mid_usd_year integer generated always as
                        ((salary_min_usd_year + salary_max_usd_year) / 2) stored
);

-- One job asks for many skills and can be open to many places. These tables connect them.
create table if not exists warehouse.bridge_job_skill (
    job_key   bigint  not null references warehouse.fact_job_posting on delete cascade,
    skill_key integer not null references warehouse.dim_skill,
    primary key (job_key, skill_key)
);

create table if not exists warehouse.bridge_job_location (
    job_key      bigint  not null references warehouse.fact_job_posting on delete cascade,
    location_key integer not null references warehouse.dim_location,
    primary key (job_key, location_key)
);

-- Did everything arrive? The warehouse must match the clean tables exactly.
create or replace view warehouse.data_check as
select check_name,
       abs(in_clean - in_warehouse)  as problems,
       in_clean <> in_warehouse      as is_serious,
       null::text                    as details
from (values
    ('jobs: difference between clean and warehouse',
        (select count(*) from clean.job),
        (select count(*) from warehouse.fact_job_posting)),
    ('job skills: difference between clean and warehouse',
        (select count(*) from clean.job_skill),
        (select count(*) from warehouse.bridge_job_skill)),
    ('job places: difference between clean and warehouse',
        (select count(*) from clean.job_location),
        (select count(*) from warehouse.bridge_job_location)),
    ('salaries added up: difference between clean and warehouse',
        (select coalesce(sum(salary_min_usd_year::bigint + salary_max_usd_year), 0) from clean.job),
        (select coalesce(sum(salary_min_usd_year::bigint + salary_max_usd_year), 0)
           from warehouse.fact_job_posting))
) as total (check_name, in_clean, in_warehouse);
