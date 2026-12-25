-- Fill the lookup tables. MERGE adds what is new and updates what changed.
-- A company keeps its number forever, so a dashboard never mixes up two companies.

merge into warehouse.dim_company dim
using (
    select distinct on (lower(company)) company   -- the first spelling we saw
    from clean.job order by lower(company), job_id
) new on lower(new.company) = lower(dim.company)
when not matched then insert (company) values (new.company);

merge into warehouse.dim_role dim
using (
    select role, coalesce(bool_or(rule.is_target), bool_or(job.is_target_role)) as is_target_role
    from clean.job left join rules.role rule using (role)
    group by role
) new on new.role = dim.role
when matched and new.is_target_role <> dim.is_target_role
    then update set is_target_role = new.is_target_role
when not matched then insert (role, is_target_role) values (new.role, new.is_target_role);

merge into warehouse.dim_skill dim
using (
    select skill, coalesce(max(rule.category), 'No longer tracked') as category
    from clean.job_skill left join rules.skill rule using (skill)
    group by skill
) new on new.skill = dim.skill
when matched and new.category <> dim.category then update set category = new.category
when not matched then insert (skill, category) values (new.skill, new.category);

merge into warehouse.dim_location dim
using (select distinct location from clean.job_location) new on new.location = dim.location
when not matched then insert (location) values (new.location);

-- The calendar: every day from the year of the first job until the end of this year, in UTC.
-- The first posts we collected go back to days we only saw a part of. Comparing those weeks with
-- later ones would show growth that never happened, so is_full_week marks the weeks to use.
merge into warehouse.dim_date dim
using (
    select day::date                      as date,
           date_trunc('week', day)::date  as week_start,
           date_trunc('week', day)::date >= first_day
               and date_trunc('week', day)::date + 7 <= (now() at time zone 'UTC')::date as is_full_week
    from (
        select date_trunc('year', min(posted_at) at time zone 'UTC') as first_year,
               date_trunc('year', greatest(max(posted_at), now()) at time zone 'UTC') as last_year,
               (min(first_seen_at) at time zone 'UTC')::date         as first_day
        from clean.job
    ) known
    cross join generate_series(first_year, last_year + interval '1 year - 1 day', interval '1 day') day
) new on new.date = dim.date
when matched and new.is_full_week <> dim.is_full_week
    then update set is_full_week = new.is_full_week
when not matched then
    insert (date_key, date, day_name, week_start, month_start, month_name, year, is_full_week)
    values (to_char(new.date, 'YYYYMMDD')::integer, new.date, to_char(new.date, 'Dy'), new.week_start,
            date_trunc('month', new.date)::date, to_char(new.date, 'Mon YYYY'),
            extract(year from new.date), new.is_full_week);
