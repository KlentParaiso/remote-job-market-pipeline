-- One row per job post. Emptied and filled again on every run, so it always matches clean.job.
-- All steps run in one transaction: nobody ever sees the empty table.

delete from warehouse.fact_job_posting;   -- also empties the two bridge tables

insert into warehouse.fact_job_posting
      (job_key, company_key, role_key, posted_date_key, source, seniority, employment_type,
       open_to_philippines, is_repost, salary_min_usd_year, salary_max_usd_year)
select job.job_id,
       dim_company.company_key,
       dim_role.role_key,
       dim_date.date_key,
       job.source,
       coalesce(job.seniority, 'Not given'),
       coalesce(job.employment_type, 'Not given'),
       case job.open_to_philippines when true then 'Yes' when false then 'No' else 'Not sure' end,
       job.is_repost,
       job.salary_min_usd_year,
       job.salary_max_usd_year
from clean.job
join warehouse.dim_company on lower(dim_company.company) = lower(job.company)
join warehouse.dim_role    on dim_role.role = job.role
join warehouse.dim_date    on dim_date.date = (job.posted_at at time zone 'UTC')::date;
