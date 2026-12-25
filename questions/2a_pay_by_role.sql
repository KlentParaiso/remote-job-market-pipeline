-- Question 2: which roles pay more?
-- The median is the middle salary, so one very high salary does not change it much.
-- Roles with fewer than 5 salaries are left out: too few to say anything.
-- Careful: the place matters more than the role. See 2c_pay_by_place.sql.

select role,
       count(*) as jobs_with_salary,
       percentile_cont(0.25) within group (order by salary_mid_usd_year)::integer as lower_quarter,
       percentile_cont(0.50) within group (order by salary_mid_usd_year)::integer as median_usd_year,
       percentile_cont(0.75) within group (order by salary_mid_usd_year)::integer as upper_quarter
from warehouse.fact_job_posting
join warehouse.dim_role using (role_key)
where is_target_role and not is_repost and salary_mid_usd_year is not null
group by role
having count(*) >= 5
order by median_usd_year desc;
