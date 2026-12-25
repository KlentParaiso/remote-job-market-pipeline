-- "Asia" on RemoteOK usually means one country in Asia (often India). So the rule for a place
-- can now be yes, no, or empty: we do not know if the job is open to the Philippines.

alter table rules.location alter column open_to_philippines drop not null;
