-- Question 1: which skills are asked for most?
-- "companies" shows if many companies want the skill, or one company that posts a lot.

with target_job as (
    select job_key, company_key
    from warehouse.fact_job_posting
    join warehouse.dim_role using (role_key)
    where is_target_role and not is_repost
)
select skill,
       category,
       count(*)                                                       as jobs,
       round(100.0 * count(*) / (select count(*) from target_job))    as percent_of_jobs,
       count(distinct company_key)                                    as companies
from target_job
join warehouse.bridge_job_skill using (job_key)
join warehouse.dim_skill using (skill_key)
group by skill, category
order by jobs desc, skill
limit 20;
