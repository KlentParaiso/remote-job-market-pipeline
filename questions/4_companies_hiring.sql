-- Question 4: which companies keep hiring?
-- A company that posts in many different weeks keeps hiring. One busy day is not the same.

select company,
       count(distinct week_start) as weeks_with_new_jobs,
       count(*)                   as jobs,
       string_agg(distinct role, ', ') as roles,
       max(date)                  as latest_post
from warehouse.fact_job_posting
join warehouse.dim_company using (company_key)
join warehouse.dim_role using (role_key)
join warehouse.dim_date on date_key = posted_date_key
where is_target_role and not is_repost
group by company
order by weeks_with_new_jobs desc, jobs desc, company
limit 20;
