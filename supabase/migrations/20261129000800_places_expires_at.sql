-- AI-assisted: Claude Code; reviewed/modified by Phey.
-- Time-bound places (Duke public events, APP_BLUEPRINT.md §12.1) expire. Expired places are hidden
-- from clients. Quests at them stay in the DB (the ML event logs reference them); the feed service
-- filters them out by joining on places.expires_at.
alter table public.places add column expires_at timestamptz;
create index places_expires_idx on public.places (expires_at) where expires_at is not null;

drop policy places_read on public.places;
create policy places_read on public.places for select to authenticated
  using (active and (expires_at is null or expires_at > now()));
