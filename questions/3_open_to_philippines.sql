-- Question 3: how many jobs are open to people in the Philippines?
-- This comes from the place the job board gives, so read the post before you apply.
-- "not_sure" means that place is missing or too vague, like "Asia".

select coalesce(role, 'All target roles')                          as role,
       count(*)                                                    as jobs,
       count(*) filter (where open_to_philippines = 'Yes')         as open,
       count(*) filter (where open_to_philippines = 'Not sure')    as not_sure,
       round(100.0 * count(*) filter (where open_to_philippines = 'Yes')
             / nullif(count(*), 0), 1)                             as percent_open
from warehouse.fact_job_posting
join warehouse.dim_role using (role_key)
where is_target_role and not is_repost
group by rollup (role)          -- rollup adds the total row
order by grouping(role) desc, jobs desc;
