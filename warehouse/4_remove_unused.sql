-- After a rule changes, an old role or skill can be left without jobs.
-- Remove it, so it does not show up as an empty choice in the dashboard.

delete from warehouse.dim_company dim
where not exists (select 1 from warehouse.fact_job_posting where company_key = dim.company_key);

delete from warehouse.dim_role dim
where not exists (select 1 from warehouse.fact_job_posting where role_key = dim.role_key);

delete from warehouse.dim_skill dim
where not exists (select 1 from warehouse.bridge_job_skill where skill_key = dim.skill_key);

delete from warehouse.dim_location dim
where not exists (select 1 from warehouse.bridge_job_location where location_key = dim.location_key);
