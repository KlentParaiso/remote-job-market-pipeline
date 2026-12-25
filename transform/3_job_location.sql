-- Where can people work from? One row per job and place.

delete from clean.job_location
using clean.job join clean.latest_post using (source, source_job_id)
where job_location.job_id = job.job_id;

insert into clean.job_location (job_id, location)
select job.job_id, place.location
from clean.latest_post post
join clean.job using (source, source_job_id)
cross join lateral (
    select distinct trim(country) as location
    from jsonb_array_elements_text(post.payload -> 'locationRestrictions') as country
    union all
    select 'Anywhere' where post.payload -> 'locationRestrictions' = '[]'
) place
where post.source = 'himalayas' and jsonb_typeof(post.payload -> 'locationRestrictions') = 'array'

union all

select job.job_id, coalesce(rule.location, trim(post.payload ->> 'location'))
from clean.latest_post post
join clean.job using (source, source_job_id)
left join rules.location rule on rule.remoteok_text = trim(post.payload ->> 'location')
where post.source = 'remoteok' and trim(post.payload ->> 'location') <> '';
