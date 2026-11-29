-- AI-assisted: Claude (claude.ai). Reviewed by Phey.
-- Core tables (APP_BLUEPRINT.md §10). No districts: a quest is at a place or "anywhere".
set search_path = public, extensions;

create or replace function public.set_updated_at() returns trigger
language plpgsql set search_path = public as $$
begin new.updated_at = now(); return new; end $$;

-- Profiles: every account is private (no visibility flag by design).
create table public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username extensions.citext not null unique check (username::text ~ '^[a-z0-9_.]{3,20}$'),
  display_name text not null check (char_length(display_name) between 1 and 40),
  avatar_path text,
  bio text check (char_length(bio) <= 160),
  is_admin boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create trigger profiles_updated before update on public.profiles for each row execute function public.set_updated_at();

create table public.preferences (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  interests text[] not null default '{}',
  time_pref text check (time_pref in ('lt1h','h1_2','h2_4','halfday')),
  price_pref text check (price_pref in ('free','budget','splurge')),
  mobility text check (mobility in ('walk','bike','bus','car')),
  group_pref text check (group_pref in ('solo','friends','either')),
  calibration jsonb,
  user_vector extensions.vector(64),
  distance_origin extensions.geography(point, 4326),
  updated_at timestamptz not null default now()
);
create trigger preferences_updated before update on public.preferences for each row execute function public.set_updated_at();

create table public.notification_prefs (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  follow_requests boolean not null default true,
  spinoffs boolean not null default true,
  logs boolean not null default true,
  digest boolean not null default false
);

create table public.places (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  category text not null,
  geog extensions.geography(point, 4326) not null,
  address text,
  source text not null check (source in ('osm','durham_open_data','duke_events','user','manual')),
  source_ref text not null unique,
  description text,
  embedding extensions.vector(384),
  tsv tsvector generated always as (to_tsvector('english', coalesce(name,'') || ' ' || coalesce(category,'') || ' ' || coalesce(description,''))) stored,
  active boolean not null default true,
  created_at timestamptz not null default now()
);
create index places_geog_idx on public.places using gist (geog);
create index places_tsv_idx on public.places using gin (tsv);

create sequence public.quest_serial_seq start 100;

create table public.quests (
  id uuid primary key default gen_random_uuid(),
  serial_no integer not null unique default nextval('public.quest_serial_seq'),
  title text not null check (char_length(title) between 5 and 60),
  hook text not null check (char_length(hook) between 10 and 140),
  steps jsonb not null check (jsonb_typeof(steps) = 'array' and jsonb_array_length(steps) between 1 and 5),
  needs text[] not null default '{}',
  anywhere boolean not null default false,
  place_id uuid references public.places(id) on delete restrict,
  est_minutes smallint not null check (est_minutes between 15 and 240),
  price_tier text not null check (price_tier in ('free','budget','splurge')),
  setting text not null default 'either' check (setting in ('indoor','outdoor','either')),
  group_size text not null default 'any' check (group_size in ('solo','friends','any')),
  tags text[] not null default '{}',
  source text not null check (source in ('user','ai','catalog')),
  author_id uuid references public.profiles(id) on delete set null,
  parent_quest_id uuid references public.quests(id) on delete set null,
  changed_steps integer[] not null default '{}',
  cover_photo_id uuid,
  status text not null default 'draft' check (status in ('draft','in_review','published','hidden','removed')),
  safety_label text check (safety_label in ('safe','caution','unsafe')),
  xp smallint not null default 25 check (xp between 5 and 100),
  avg_rating numeric(2,1),
  log_count integer not null default 0,
  spinoff_count integer not null default 0,
  gen_reason text check (gen_reason in ('new_place','user_new_place','gap_fill')),
  generation_job_id uuid,
  embedding extensions.vector(384),
  item_vector extensions.vector(64),
  tsv tsvector generated always as (to_tsvector('english', coalesce(title,'') || ' ' || coalesce(hook,''))) stored,
  published_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint quests_place_xor_anywhere check ((anywhere and place_id is null) or (not anywhere and place_id is not null)),
  constraint quests_spinoff_changes_a_step check (parent_quest_id is null or cardinality(changed_steps) >= 1),
  constraint quests_not_own_parent check (parent_quest_id is null or parent_quest_id <> id)
);
create trigger quests_updated before update on public.quests for each row execute function public.set_updated_at();
create index quests_feed_idx on public.quests (status, published_at desc);
create index quests_place_idx on public.quests (place_id);
create index quests_parent_idx on public.quests (parent_quest_id);
create index quests_author_idx on public.quests (author_id);
create index quests_tsv_idx on public.quests using gin (tsv);
create index quests_title_trgm_idx on public.quests using gin (title extensions.gin_trgm_ops);
create index quests_embedding_idx on public.quests using hnsw (embedding extensions.vector_cosine_ops);
create index quests_item_vector_idx on public.quests using hnsw (item_vector extensions.vector_ip_ops);

create table public.quest_photos (
  id uuid primary key default gen_random_uuid(),
  quest_id uuid not null references public.quests(id) on delete cascade,
  storage_path text not null,
  position smallint not null check (position between 0 and 5),
  created_at timestamptz not null default now(),
  unique (quest_id, position)
);
alter table public.quests add constraint quests_cover_photo_fk foreign key (cover_photo_id) references public.quest_photos(id) on delete set null;

create table public.user_quests (
  user_id uuid not null references public.profiles(id) on delete cascade,
  quest_id uuid not null references public.quests(id) on delete cascade,
  status text not null check (status in ('saved','active','completed','dismissed')),
  started_at timestamptz,
  completed_at timestamptz,
  times_completed smallint not null default 0,
  updated_at timestamptz not null default now(),
  primary key (user_id, quest_id)
);
create trigger user_quests_updated before update on public.user_quests for each row execute function public.set_updated_at();
create index user_quests_quest_idx on public.user_quests (quest_id, status);

-- Quest logs (not "reviews"): newest first, up to 6 photos, threaded replies.
create table public.logs (
  id uuid primary key default gen_random_uuid(),
  quest_id uuid not null references public.quests(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  rating smallint not null check (rating between 1 and 5),
  body text check (char_length(body) <= 1000),
  show_on_quest boolean not null default true,
  created_at timestamptz not null default now()
);
create index logs_quest_recent_idx on public.logs (quest_id, created_at desc);
create index logs_user_idx on public.logs (user_id);

create table public.log_photos (
  id uuid primary key default gen_random_uuid(),
  log_id uuid not null references public.logs(id) on delete cascade,
  storage_path text not null,
  position smallint not null check (position between 0 and 5),
  unique (log_id, position)
);

create table public.log_replies (
  id uuid primary key default gen_random_uuid(),
  log_id uuid not null references public.logs(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  body text not null check (char_length(body) between 1 and 500),
  created_at timestamptz not null default now()
);
create index log_replies_log_idx on public.log_replies (log_id, created_at);

-- Private accounts: follow = request, then accept.
create table public.follow_requests (
  requester_id uuid not null references public.profiles(id) on delete cascade,
  target_id uuid not null references public.profiles(id) on delete cascade,
  status text not null default 'pending' check (status in ('pending','accepted','declined')),
  created_at timestamptz not null default now(),
  responded_at timestamptz,
  primary key (requester_id, target_id),
  check (requester_id <> target_id)
);
create index follow_requests_target_idx on public.follow_requests (target_id, status);

create table public.follows (
  follower_id uuid not null references public.profiles(id) on delete cascade,
  followee_id uuid not null references public.profiles(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (follower_id, followee_id),
  check (follower_id <> followee_id)
);
create index follows_followee_idx on public.follows (followee_id);

create table public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  type text not null check (type in ('follow_request','request_accepted','spinoff_of_yours','followee_posted','log_on_yours','new_near_your_spot','quest_approved','still_on_quest','digest')),
  payload jsonb not null default '{}',
  read_at timestamptz,
  created_at timestamptz not null default now()
);
create index notifications_user_idx on public.notifications (user_id, created_at desc);

-- ML / ops tables (written by the FastAPI service with the service role).
create table public.events (
  id bigserial primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  quest_id uuid not null references public.quests(id) on delete cascade,
  type text not null check (type in ('impression','open','save','unsave','dismiss','accept','abandon','complete','rate')),
  value real,
  rec_id uuid,
  position smallint,
  context jsonb,
  idempotency_key text not null unique,
  client_ts timestamptz,
  server_ts timestamptz not null default now()
);
create index events_user_idx on public.events (user_id, server_ts desc);

create table public.recommendations (
  rec_id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  model_version text not null,
  items jsonb not null,
  created_at timestamptz not null default now()
);

create table public.bandit_state (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  a jsonb not null,
  b jsonb not null,
  n_updates integer not null default 0,
  updated_at timestamptz not null default now()
);

create table public.generation_runs (
  id uuid primary key default gen_random_uuid(),
  trigger text not null check (trigger in ('weekly_refresh','gap_fill','manual','user_new_place')),
  places_processed integer not null default 0,
  candidates integer not null default 0,
  passed_schema integer not null default 0,
  passed_grounding integer not null default 0,
  passed_safety integer not null default 0,
  passed_novelty integer not null default 0,
  published integer not null default 0,
  started_at timestamptz not null default now(),
  finished_at timestamptz
);

create table public.generation_jobs (
  id uuid primary key default gen_random_uuid(),
  run_id uuid references public.generation_runs(id) on delete set null,
  place_id uuid references public.places(id) on delete cascade,
  reason text not null check (reason in ('new_place','user_new_place','gap_fill')),
  status text not null default 'queued' check (status in ('queued','running','done','failed','dead')),
  attempts smallint not null default 0,
  model text,
  generator_version text not null,
  retrieved_place_ids uuid[] not null default '{}',
  context_quest_ids uuid[] not null default '{}',
  candidates jsonb,
  started_at timestamptz,
  finished_at timestamptz,
  created_at timestamptz not null default now(),
  unique (place_id, generator_version)
);
alter table public.quests add constraint quests_generation_job_fk foreign key (generation_job_id) references public.generation_jobs(id) on delete set null;
create index generation_jobs_queue_idx on public.generation_jobs (status, created_at);

create table public.safety_verdicts (
  id uuid primary key default gen_random_uuid(),
  target_type text not null check (target_type in ('quest','generation_candidate')),
  target_id uuid not null,
  layer_results jsonb not null,
  label text not null check (label in ('safe','caution','unsafe')),
  model_version text not null,
  created_at timestamptz not null default now()
);

create table public.reports (
  id uuid primary key default gen_random_uuid(),
  quest_id uuid not null references public.quests(id) on delete cascade,
  reporter_id uuid not null references public.profiles(id) on delete cascade,
  reason text not null check (reason in ('unsafe','wrong_info','spam','offensive','other')),
  note text check (char_length(note) <= 500),
  resolved_by uuid references public.profiles(id),
  resolution text,
  created_at timestamptz not null default now(),
  unique (quest_id, reporter_id)
);
