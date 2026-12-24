-- Count edited posts apart from new ones.
-- Why: on the second real run, all 100 RemoteOK posts came back as "new or edited".
-- With one combined number, that looks like a busy day instead of a problem.

alter table ops.pipeline_run
    add column if not exists rows_edited integer;   -- posts we had, with changed content
