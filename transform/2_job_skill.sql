-- Which skills does each post mention? One row per job and skill.

delete from clean.job_skill
using clean.job join clean.latest_post using (source, source_job_id)
where job_skill.job_id = job.job_id;

with post_text as materialized (   -- the whole post as plain text, without web page code
    select job.job_id,
           job.title || ' ' || translate(regexp_replace(
               replace(replace(post.payload ->> 'description', '&amp;', '&'), '&nbsp;', ' '),
               '<[^>]+>', ' ', 'g'), chr(160), ' ') || ' ' || coalesce(post.payload ->> 'tags', '') as words
    from clean.latest_post post
    join clean.job using (source, source_job_id)
)
insert into clean.job_skill (job_id, skill)
select post_text.job_id, skill.skill
from post_text
join rules.skill on post_text.words ~* skill.pattern;
