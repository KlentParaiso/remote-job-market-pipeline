-- Connect every job to its skills and places.

insert into warehouse.bridge_job_skill (job_key, skill_key)
select job_skill.job_id, dim_skill.skill_key
from clean.job_skill
join warehouse.dim_skill using (skill);

insert into warehouse.bridge_job_location (job_key, location_key)
select job_location.job_id, dim_location.location_key
from clean.job_location
join warehouse.dim_location using (location);
