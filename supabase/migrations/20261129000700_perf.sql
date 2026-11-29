-- AI-assisted: Claude (claude.ai). Reviewed by Phey.
-- Performance fixes from the Supabase advisor.

-- 1) Evaluate auth.uid() once per query instead of once per row in every policy.
do $$
declare p record; q text; c text; stmt text;
begin
  for p in select schemaname, tablename, policyname, qual, with_check from pg_policies
           where schemaname in ('public','storage')
             and (qual like '%auth.uid()%' or with_check like '%auth.uid()%') loop
    q := replace(replace(p.qual, '( SELECT auth.uid() AS uid)', 'auth.uid()'), 'auth.uid()', '(select auth.uid())');
    c := replace(replace(p.with_check, '( SELECT auth.uid() AS uid)', 'auth.uid()'), 'auth.uid()', '(select auth.uid())');
    stmt := format('alter policy %I on %I.%I', p.policyname, p.schemaname, p.tablename);
    if q is not null then stmt := stmt || format(' using (%s)', q); end if;
    if c is not null then stmt := stmt || format(' with check (%s)', c); end if;
    execute stmt;
  end loop;
end $$;

-- 2) Cover foreign keys with indexes.
create index if not exists events_quest_idx            on public.events (quest_id);
create index if not exists generation_jobs_run_idx     on public.generation_jobs (run_id);
create index if not exists log_replies_user_idx        on public.log_replies (user_id);
create index if not exists quests_cover_photo_idx      on public.quests (cover_photo_id);
create index if not exists quests_generation_job_idx   on public.quests (generation_job_id);
create index if not exists recommendations_user_idx    on public.recommendations (user_id);
create index if not exists reports_reporter_idx        on public.reports (reporter_id);
create index if not exists reports_resolved_by_idx     on public.reports (resolved_by);
