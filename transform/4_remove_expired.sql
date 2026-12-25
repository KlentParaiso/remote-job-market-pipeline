-- Himalayas asks that jobs are removed once they expire. Delete the post itself and keep
-- only the facts needed for statistics (role, skills, salary, places, dates, company).

delete from raw.job_posting
using clean.job
where job.source = job_posting.source
  and job.source_job_id = job_posting.source_job_id
  and job.expires_at < now();

update clean.job
set title = null, url = null
where expires_at < now() and (title is not null or url is not null);
