-- AI-assisted: Claude Code; reviewed/modified by Phey.
-- Fix enforce_photo_limit(): the old version evaluated `new.log_id` in its ELSIF even for quest_photos rows
-- (PL/pgSQL doesn't short-circuit across the AND at plan time), so every quest photo insert failed with
-- 'record "new" has no field "log_id"'. Branch on the table first so each row only touches its own columns.
create or replace function public.enforce_photo_limit() returns trigger
language plpgsql set search_path = public as $$
begin
  if tg_table_name = 'quest_photos' then
    if (select count(*) from public.quest_photos where quest_id = new.quest_id) >= 6 then
      raise exception 'a quest can have at most 6 photos';
    end if;
  elsif tg_table_name = 'log_photos' then
    if (select count(*) from public.log_photos where log_id = new.log_id) >= 6 then
      raise exception 'a log can have at most 6 photos';
    end if;
  end if;
  return new;
end $$;
