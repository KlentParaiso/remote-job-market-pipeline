-- Question 2, part 3: how much does the place matter?
-- A lot. Look at this before you compare roles or skills: a role can look well paid only because
-- most of its jobs are in the United States. Groups with fewer than 5 salaries are left out.

with paid_job as (
    select job_key, salary_mid_usd_year,
           coalesce(bool_or(location = 'United States'), false) as in_the_us,
           coalesce(bool_or(location = 'Anywhere'), false)      as anywhere,
           count(location)                                      as places
    from warehouse.fact_job_posting
    join warehouse.dim_role using (role_key)
    left join warehouse.bridge_job_location using (job_key)
    left join warehouse.dim_location using (location_key)
    where is_target_role and not is_repost and salary_mid_usd_year is not null
    group by job_key
)
select case when in_the_us  then 'United States (some also allow other countries)'
            when anywhere   then 'Anywhere'
            when places = 0 then 'Not given'
            else 'Other countries only' end as open_to,
       count(*) as jobs_with_salary,
       percentile_cont(0.50) within group (order by salary_mid_usd_year)::integer as median_usd_year
from paid_job
group by open_to
having count(*) >= 5
order by median_usd_year desc;
