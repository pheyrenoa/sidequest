-- AI-assisted: Claude (claude.ai). Reviewed by Phey.
-- Helpers, triggers and RPCs (APP_BLUEPRINT.md §10.2).

-- ---------- helpers used by RLS ----------
create or replace function public.is_following(target uuid) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.follows where follower_id = auth.uid() and followee_id = target);
$$;

create or replace function public.is_admin() returns boolean
language sql stable security definer set search_path = public as $$
  select coalesce((select is_admin from public.profiles where id = auth.uid()), false);
$$;

create or replace function public.can_see_log(l public.logs) returns boolean
language sql stable security definer set search_path = public as $$
  select l.show_on_quest or l.user_id = auth.uid() or public.is_following(l.user_id);
$$;

create or replace function public.notify(p_user uuid, p_type text, p_payload jsonb) returns void
language plpgsql security definer set search_path = public as $$
declare pref boolean := true;
begin
  select case p_type
           when 'follow_request' then np.follow_requests
           when 'spinoff_of_yours' then np.spinoffs
           when 'log_on_yours' then np.logs
           when 'digest' then np.digest
           else true end
    into pref from public.notification_prefs np where np.user_id = p_user;
  if coalesce(pref, true) then
    insert into public.notifications (user_id, type, payload) values (p_user, p_type, p_payload);
  end if;
end $$;

-- ---------- follow requests ----------
create or replace function public.on_follow_request_insert() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if exists (select 1 from public.follows where follower_id = new.requester_id and followee_id = new.target_id) then
    raise exception 'already following';
  end if;
  perform public.notify(new.target_id, 'follow_request', jsonb_build_object('requester_id', new.requester_id));
  return new;
end $$;
create trigger follow_request_insert after insert on public.follow_requests
  for each row execute function public.on_follow_request_insert();

create or replace function public.on_follow_request_update() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if new.requester_id <> old.requester_id or new.target_id <> old.target_id then
    raise exception 'cannot change request parties';
  end if;
  if new.status <> old.status then
    new.responded_at := now();
    if new.status = 'accepted' then
      insert into public.follows (follower_id, followee_id) values (new.requester_id, new.target_id)
        on conflict do nothing;
      perform public.notify(new.requester_id, 'request_accepted', jsonb_build_object('target_id', new.target_id));
    end if;
  end if;
  return new;
end $$;
create trigger follow_request_update before update on public.follow_requests
  for each row execute function public.on_follow_request_update();

-- Unfollowing removes the old request so the user can request again later.
create or replace function public.on_follow_delete() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  delete from public.follow_requests where requester_id = old.follower_id and target_id = old.followee_id;
  return old;
end $$;
create trigger follow_delete after delete on public.follows
  for each row execute function public.on_follow_delete();

-- ---------- quests ----------
create or replace function public.on_quest_publish() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if new.status = 'published' and (tg_op = 'INSERT' or old.status is distinct from 'published') then
    new.published_at := coalesce(new.published_at, now());
  end if;
  return new;
end $$;
create trigger quest_publish_stamp before insert or update of status on public.quests
  for each row execute function public.on_quest_publish();

create or replace function public.after_quest_publish() returns trigger
language plpgsql security definer set search_path = public as $$
declare parent_author uuid; f record;
begin
  if new.status = 'published' and (tg_op = 'INSERT' or old.status is distinct from 'published') then
    if new.parent_quest_id is not null then
      update public.quests set spinoff_count = spinoff_count + 1 where id = new.parent_quest_id
        returning author_id into parent_author;
      if parent_author is not null and parent_author is distinct from new.author_id then
        perform public.notify(parent_author, 'spinoff_of_yours',
          jsonb_build_object('quest_id', new.id, 'parent_quest_id', new.parent_quest_id, 'author_id', new.author_id));
      end if;
    end if;
    if new.author_id is not null then
      if tg_op = 'UPDATE' and old.status = 'in_review' then
        perform public.notify(new.author_id, 'quest_approved', jsonb_build_object('quest_id', new.id));
      end if;
      for f in select follower_id from public.follows where followee_id = new.author_id loop
        perform public.notify(f.follower_id, 'followee_posted', jsonb_build_object('quest_id', new.id, 'author_id', new.author_id));
      end loop;
    end if;
  end if;
  return new;
end $$;
create trigger quest_after_publish after insert or update of status on public.quests
  for each row execute function public.after_quest_publish();

-- Cover photo must belong to the quest.
create or replace function public.check_cover_photo() returns trigger
language plpgsql set search_path = public as $$
begin
  if new.cover_photo_id is not null and not exists
     (select 1 from public.quest_photos p where p.id = new.cover_photo_id and p.quest_id = new.id) then
    raise exception 'cover photo must belong to this quest';
  end if;
  return new;
end $$;
create trigger quest_cover_check before insert or update of cover_photo_id on public.quests
  for each row execute function public.check_cover_photo();

-- ---------- logs ----------
create or replace function public.after_log_change() returns trigger
language plpgsql security definer set search_path = public as $$
declare q uuid := coalesce(new.quest_id, old.quest_id); qa uuid;
begin
  update public.quests set
    log_count = (select count(*) from public.logs where quest_id = q),
    avg_rating = (select round(avg(rating)::numeric, 1) from public.logs where quest_id = q)
  where id = q returning author_id into qa;
  if tg_op = 'INSERT' and qa is not null and qa <> new.user_id then
    perform public.notify(qa, 'log_on_yours', jsonb_build_object('quest_id', q, 'log_id', new.id, 'user_id', new.user_id));
  end if;
  return coalesce(new, old);
end $$;
create trigger log_after_change after insert or delete or update of rating on public.logs
  for each row execute function public.after_log_change();

-- ---------- photo limits (max 6) ----------
create or replace function public.enforce_photo_limit() returns trigger
language plpgsql set search_path = public as $$
begin
  if tg_table_name = 'quest_photos' and (select count(*) from public.quest_photos where quest_id = new.quest_id) >= 6 then
    raise exception 'a quest can have at most 6 photos';
  elsif tg_table_name = 'log_photos' and (select count(*) from public.log_photos where log_id = new.log_id) >= 6 then
    raise exception 'a log can have at most 6 photos';
  end if;
  return new;
end $$;
create trigger quest_photos_limit before insert on public.quest_photos for each row execute function public.enforce_photo_limit();
create trigger log_photos_limit before insert on public.log_photos for each row execute function public.enforce_photo_limit();

-- ---------- RPCs ----------
create or replace function public.username_available(name text) returns boolean
language sql stable security definer set search_path = public as $$
  select name ~ '^[a-z0-9_.]{3,20}$' and not exists (select 1 from public.profiles where username = name::extensions.citext);
$$;

-- Profile stats. Quests done and XP are only visible to the user and their accepted followers.
create or replace function public.profile_stats(p_user uuid)
returns table (followers bigint, following bigint, quests_posted bigint, spinoffs_inspired bigint, quests_done bigint, xp bigint)
language sql stable security definer set search_path = public as $$
  select
    (select count(*) from public.follows where followee_id = p_user),
    (select count(*) from public.follows where follower_id = p_user),
    (select count(*) from public.quests where author_id = p_user and status = 'published'),
    (select count(*) from public.quests c join public.quests p on c.parent_quest_id = p.id
       where p.author_id = p_user and c.status = 'published' and c.author_id is distinct from p_user),
    case when p_user = auth.uid() or public.is_following(p_user)
      then (select count(*) from public.user_quests where user_id = p_user and status = 'completed') end,
    case when p_user = auth.uid() or public.is_following(p_user)
      then (select coalesce(sum(q.xp * greatest(uq.times_completed, 1)), 0) from public.user_quests uq
            join public.quests q on q.id = uq.quest_id where uq.user_id = p_user and uq.status = 'completed') end;
$$;

-- "People you follow did this" for a quest.
create or replace function public.quest_social(p_quest uuid)
returns table (total bigint, user_ids uuid[], usernames text[])
language sql stable security definer set search_path = public as $$
  with done as (
    select p.id, p.username::text as username, uq.completed_at
    from public.user_quests uq
    join public.follows f on f.followee_id = uq.user_id and f.follower_id = auth.uid()
    join public.profiles p on p.id = uq.user_id
    where uq.quest_id = p_quest and uq.status = 'completed'
  )
  select (select count(*) from done),
         (select array_agg(id) from (select id from done order by completed_at desc nulls last limit 3) a),
         (select array_agg(username) from (select username from done order by completed_at desc nulls last limit 3) b);
$$;

create or replace function public.quests_in_bbox(min_lng double precision, min_lat double precision,
                                                 max_lng double precision, max_lat double precision, lim integer default 200)
returns table (id uuid, title text, place_name text, lng double precision, lat double precision, avg_rating numeric, price_tier text, est_minutes smallint)
language sql stable set search_path = public, extensions as $$
  select q.id, q.title, pl.name, extensions.st_x(pl.geog::extensions.geometry), extensions.st_y(pl.geog::extensions.geometry),
         q.avg_rating, q.price_tier, q.est_minutes
  from public.quests q join public.places pl on pl.id = q.place_id
  where q.status = 'published'
    and extensions.st_intersects(pl.geog, extensions.st_makeenvelope(min_lng, min_lat, max_lng, max_lat, 4326)::extensions.geography)
  limit least(lim, 500);
$$;

create or replace function public.search_quests(q text, lim integer default 30)
returns setof public.quests
language sql stable set search_path = public, extensions as $$
  select * from public.quests
  where status = 'published'
    and (tsv @@ websearch_to_tsquery('english', q) or title ilike '%' || q || '%' or extensions.similarity(title, q) > 0.3)
  order by ts_rank(tsv, websearch_to_tsquery('english', q)) desc, extensions.similarity(title, q) desc
  limit least(lim, 50);
$$;

create or replace function public.search_people(q text, lim integer default 20)
returns table (id uuid, username text, display_name text, avatar_path text)
language sql stable set search_path = public, extensions as $$
  select p.id, p.username::text, p.display_name, p.avatar_path from public.profiles p
  where p.id <> coalesce(auth.uid(), '00000000-0000-0000-0000-000000000000'::uuid)
    and (p.username::text ilike '%' || q || '%' or p.display_name ilike '%' || q || '%')
  order by extensions.similarity(p.username::text, q) desc
  limit least(lim, 50);
$$;
