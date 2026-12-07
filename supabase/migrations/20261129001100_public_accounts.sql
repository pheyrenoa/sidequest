-- AI-assisted: Claude Code; reviewed/modified by Phey.
-- Public accounts (owner decision 2026-11-29, replaces private accounts / blueprint C9):
-- every profile, follower list and completed quest is visible to signed-in users, and following is instant
-- (no request/accept step).

-- ---------- follows: instant, public ----------
drop table public.follow_requests cascade;          -- also drops its policies and triggers
drop function public.on_follow_request_insert();
drop function public.on_follow_request_update();
drop trigger follow_delete on public.follows;      -- only existed to clean up old requests
drop function public.on_follow_delete();

drop policy follows_read on public.follows;
create policy follows_read on public.follows for select to authenticated using (true);
create policy follows_insert_self on public.follows for insert to authenticated
  with check (follower_id = (select auth.uid()));
-- follows_delete (either side can end it: unfollow / remove follower) is unchanged.

-- ---------- notifications: "X followed you" instead of request/accepted ----------
update public.notifications set type = 'new_follower',
  payload = jsonb_build_object('follower_id', payload->'requester_id') where type = 'follow_request';
delete from public.notifications where type = 'request_accepted';
alter table public.notifications drop constraint notifications_type_check;
alter table public.notifications add constraint notifications_type_check check (type in
  ('new_follower','spinoff_of_yours','followee_posted','log_on_yours','new_near_your_spot','quest_approved','still_on_quest','digest'));

alter table public.notification_prefs rename column follow_requests to new_followers;

create or replace function public.notify(p_user uuid, p_type text, p_payload jsonb) returns void
language plpgsql security definer set search_path = public as $$
declare pref boolean := true;
begin
  select case p_type
           when 'new_follower' then np.new_followers
           when 'spinoff_of_yours' then np.spinoffs
           when 'log_on_yours' then np.logs
           when 'digest' then np.digest
           else true end
    into pref from public.notification_prefs np where np.user_id = p_user;
  if coalesce(pref, true) then
    insert into public.notifications (user_id, type, payload) values (p_user, p_type, p_payload);
  end if;
end $$;

create or replace function public.on_follow_insert() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  perform public.notify(new.followee_id, 'new_follower', jsonb_build_object('follower_id', new.follower_id));
  return new;
end $$;
create trigger follow_insert after insert on public.follows
  for each row execute function public.on_follow_insert();
revoke execute on function public.on_follow_insert() from public, anon, authenticated;

-- ---------- activity is public ----------
drop policy user_quests_followers_completed on public.user_quests;
create policy user_quests_completed_public on public.user_quests for select to authenticated
  using (status = 'completed');

-- Logs: shown on the quest page unless the author turned that off; a hidden log is visible only to its author.
create or replace function public.can_see_log(l public.logs) returns boolean
language sql stable security definer set search_path = public as $$
  select l.show_on_quest or l.user_id = auth.uid();
$$;
drop policy logs_read on public.logs;
create policy logs_read on public.logs for select to authenticated
  using (show_on_quest or user_id = (select auth.uid()));

-- Profile stats: quests done and XP are visible to everyone now.
create or replace function public.profile_stats(p_user uuid)
returns table (followers bigint, following bigint, quests_posted bigint, spinoffs_inspired bigint, quests_done bigint, xp bigint)
language sql stable security definer set search_path = public as $$
  select
    (select count(*) from public.follows where followee_id = p_user),
    (select count(*) from public.follows where follower_id = p_user),
    (select count(*) from public.quests where author_id = p_user and status = 'published'),
    (select count(*) from public.quests c join public.quests p on c.parent_quest_id = p.id
       where p.author_id = p_user and c.status = 'published' and c.author_id is distinct from p_user),
    (select count(*) from public.user_quests where user_id = p_user and status = 'completed'),
    (select coalesce(sum(q.xp * greatest(uq.times_completed, 1)), 0) from public.user_quests uq
       join public.quests q on q.id = uq.quest_id where uq.user_id = p_user and uq.status = 'completed');
$$;
