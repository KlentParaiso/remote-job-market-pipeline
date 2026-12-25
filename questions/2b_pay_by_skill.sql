-- Question 2, part 2: which skills come with higher pay?
-- Careful: a skill can look well paid only because senior or US jobs ask for it.

select skill,
       count(*) as jobs_with_salary,
       percentile_cont(0.50) within group (order by salary_mid_usd_year)::integer as median_usd_year
from warehouse.fact_job_posting
join warehouse.dim_role using (role_key)
join warehouse.bridge_job_skill using (job_key)
join warehouse.dim_skill using (skill_key)
where is_target_role and not is_repost and salary_mid_usd_year is not null
group by skill
having count(*) >= 10
order by median_usd_year desc, skill;
