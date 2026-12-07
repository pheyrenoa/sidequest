-- AI-assisted: Claude (claude.ai). Reviewed by Phey.
-- Lock down function execution. Postgres grants EXECUTE to PUBLIC by default, so revoke that,
-- then grant only what signed-in users actually need.

-- Trigger functions: nobody calls these directly (triggers don't need EXECUTE).
revoke execute on function public.on_follow_request_insert(), public.on_follow_request_update(), public.on_follow_delete(),
  public.on_quest_publish(), public.after_quest_publish(), public.check_cover_photo(), public.after_log_change(),
  public.enforce_photo_limit(), public.set_updated_at(), public.notify(uuid, text, jsonb)
  from public, anon, authenticated;

-- RLS helpers and app RPCs: signed-in users only.
revoke execute on function public.is_following(uuid), public.is_admin(), public.can_see_log(public.logs),
  public.username_available(text), public.profile_stats(uuid), public.quest_social(uuid),
  public.quests_in_bbox(double precision, double precision, double precision, double precision, integer),
  public.search_quests(text, integer), public.search_people(text, integer)
  from public, anon;
grant execute on function public.is_following(uuid), public.is_admin(), public.can_see_log(public.logs),
  public.username_available(text), public.profile_stats(uuid), public.quest_social(uuid),
  public.quests_in_bbox(double precision, double precision, double precision, double precision, integer),
  public.search_quests(text, integer), public.search_people(text, integer)
  to authenticated;

-- New functions in public won't be executable by everyone by default.
alter default privileges in schema public revoke execute on functions from public, anon;
-- rls_auto_enable() is created by the dashboard's "auto-enable RLS" setting, not by a migration, so it
-- only exists on the hosted project. Guarded so `supabase db reset` works on a fresh local database.
do $$
begin
  if to_regprocedure('public.rls_auto_enable()') is not null then
    revoke execute on function public.rls_auto_enable() from public, anon, authenticated;
  end if;
end $$;
