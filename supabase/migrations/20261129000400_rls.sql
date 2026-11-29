-- AI-assisted: Claude (claude.ai). Reviewed by Phey.
-- Row Level Security (APP_BLUEPRINT.md §10.3). All accounts are private.
-- Tables with RLS on and no policy are server-only (FastAPI uses the service role, which bypasses RLS).

alter table public.profiles enable row level security;
alter table public.preferences enable row level security;
alter table public.notification_prefs enable row level security;
alter table public.places enable row level security;
alter table public.quests enable row level security;
alter table public.quest_photos enable row level security;
alter table public.user_quests enable row level security;
alter table public.logs enable row level security;
alter table public.log_photos enable row level security;
alter table public.log_replies enable row level security;
alter table public.follow_requests enable row level security;
alter table public.follows enable row level security;
alter table public.notifications enable row level security;
alter table public.events enable row level security;
alter table public.recommendations enable row level security;
alter table public.bandit_state enable row level security;
alter table public.generation_runs enable row level security;
alter table public.generation_jobs enable row level security;
alter table public.safety_verdicts enable row level security;
alter table public.reports enable row level security;

-- profiles: basic fields are readable (needed for search, Find people, requests). Users can't grant themselves admin.
create policy profiles_read on public.profiles for select to authenticated using (true);
create policy profiles_insert_self on public.profiles for insert to authenticated with check (id = (select auth.uid()) and is_admin = false);
create policy profiles_update_self on public.profiles for update to authenticated using (id = (select auth.uid())) with check (id = (select auth.uid()));
revoke update on public.profiles from authenticated;
grant update (username, display_name, avatar_path, bio) on public.profiles to authenticated;

create policy preferences_own on public.preferences for all to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy notification_prefs_own on public.notification_prefs for all to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));

create policy places_read on public.places for select to authenticated using (active);

-- quests: published quests are public to signed-in users; authors see their own drafts.
-- Inserts/updates go through FastAPI (service role) so the safety check always runs.
create policy quests_read on public.quests for select to authenticated
  using (status = 'published' or author_id = (select auth.uid()) or public.is_admin());
create policy quests_admin_update on public.quests for update to authenticated
  using (public.is_admin()) with check (public.is_admin());

create policy quest_photos_read on public.quest_photos for select to authenticated
  using (exists (select 1 from public.quests q where q.id = quest_id and (q.status = 'published' or q.author_id = (select auth.uid()))));
create policy quest_photos_author_insert on public.quest_photos for insert to authenticated
  with check (exists (select 1 from public.quests q where q.id = quest_id and q.author_id = (select auth.uid())));
create policy quest_photos_author_delete on public.quest_photos for delete to authenticated
  using (exists (select 1 from public.quests q where q.id = quest_id and q.author_id = (select auth.uid())));

-- user_quests: your own rows; accepted followers can see completed ones (Done tab, "people you follow did this").
create policy user_quests_own on public.user_quests for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy user_quests_followers_completed on public.user_quests for select to authenticated
  using (status = 'completed' and public.is_following(user_id));

-- logs
create policy logs_read on public.logs for select to authenticated
  using (show_on_quest or user_id = (select auth.uid()) or public.is_following(user_id));
create policy logs_insert_own on public.logs for insert to authenticated with check (user_id = (select auth.uid()));
create policy logs_update_own on public.logs for update to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy logs_delete_own on public.logs for delete to authenticated using (user_id = (select auth.uid()));

create policy log_photos_read on public.log_photos for select to authenticated
  using (exists (select 1 from public.logs l where l.id = log_id and public.can_see_log(l)));
create policy log_photos_insert_own on public.log_photos for insert to authenticated
  with check (exists (select 1 from public.logs l where l.id = log_id and l.user_id = (select auth.uid())));
create policy log_photos_delete_own on public.log_photos for delete to authenticated
  using (exists (select 1 from public.logs l where l.id = log_id and l.user_id = (select auth.uid())));

create policy log_replies_read on public.log_replies for select to authenticated
  using (exists (select 1 from public.logs l where l.id = log_id and public.can_see_log(l)));
create policy log_replies_insert on public.log_replies for insert to authenticated
  with check (user_id = (select auth.uid()) and exists (select 1 from public.logs l where l.id = log_id and public.can_see_log(l)));
create policy log_replies_delete_own on public.log_replies for delete to authenticated using (user_id = (select auth.uid()));

-- follow requests: requester creates/cancels; target accepts/declines.
create policy follow_requests_read on public.follow_requests for select to authenticated
  using (requester_id = (select auth.uid()) or target_id = (select auth.uid()));
create policy follow_requests_create on public.follow_requests for insert to authenticated
  with check (requester_id = (select auth.uid()) and status = 'pending');
create policy follow_requests_respond on public.follow_requests for update to authenticated
  using (target_id = (select auth.uid())) with check (target_id = (select auth.uid()));
create policy follow_requests_cancel on public.follow_requests for delete to authenticated
  using (requester_id = (select auth.uid()) or target_id = (select auth.uid()));

-- follows: created only by the accept trigger; either side can end it (unfollow / remove follower).
create policy follows_read on public.follows for select to authenticated
  using (follower_id = (select auth.uid()) or followee_id = (select auth.uid()));
create policy follows_delete on public.follows for delete to authenticated
  using (follower_id = (select auth.uid()) or followee_id = (select auth.uid()));

create policy notifications_own_read on public.notifications for select to authenticated using (user_id = (select auth.uid()));
create policy notifications_own_update on public.notifications for update to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy notifications_own_delete on public.notifications for delete to authenticated using (user_id = (select auth.uid()));

create policy events_insert_own on public.events for insert to authenticated with check (user_id = (select auth.uid()));
create policy events_read_own on public.events for select to authenticated using (user_id = (select auth.uid()));

create policy reports_insert_own on public.reports for insert to authenticated with check (reporter_id = (select auth.uid()));
create policy reports_admin_read on public.reports for select to authenticated using (public.is_admin());
create policy reports_admin_update on public.reports for update to authenticated using (public.is_admin()) with check (public.is_admin());

create policy generation_runs_admin_read on public.generation_runs for select to authenticated using (public.is_admin());
create policy generation_jobs_admin_read on public.generation_jobs for select to authenticated using (public.is_admin());

-- Functions: only signed-in users may call the RPCs.
revoke execute on function public.notify(uuid, text, jsonb) from public, anon, authenticated;
revoke execute on function public.username_available(text) from anon;
revoke execute on function public.profile_stats(uuid) from anon;
revoke execute on function public.quest_social(uuid) from anon;
revoke execute on function public.quests_in_bbox(double precision, double precision, double precision, double precision, integer) from anon;
revoke execute on function public.search_quests(text, integer) from anon;
revoke execute on function public.search_people(text, integer) from anon;
