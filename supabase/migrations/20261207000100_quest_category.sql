-- AI-assisted: Claude Code; reviewed/modified by Phey.
-- quests.category: one of the 12 Sidequest categories. The feed ranker (LinUCB context, diversity caps) and the
-- item tower need it. Backfill: the place's category, else the first tag that is a category slug (catalog quests
-- always carry their category as a tag). supabase/seed/20_quest_vectors.sql then sets the exact labeled value.
alter table public.quests add column category text
  check (category in ('food_drink','outdoors_trails','fitness','art_murals','photography','history',
                      'music_nightlife','thrift_shopping','books','games_puzzles','hidden_gems','campus_life'));

update public.quests q set category = coalesce(
  (select p.category from public.places p where p.id = q.place_id),
  (select t from unnest(q.tags) with ordinality as u(t, i)
    where t in ('food_drink','outdoors_trails','fitness','art_murals','photography','history',
                'music_nightlife','thrift_shopping','books','games_puzzles','hidden_gems','campus_life')
    order by i limit 1),
  'hidden_gems')
where q.category is null;

create index quests_category_idx on public.quests (status, category);

-- Two-tower vectors are 32-d (E3's best config: dim 32), not the 64 first planned. No rows have values yet.
drop index if exists public.quests_item_vector_idx;
alter table public.quests alter column item_vector type extensions.vector(32) using null;
create index quests_item_vector_idx on public.quests using hnsw (item_vector extensions.vector_ip_ops);
alter table public.preferences alter column user_vector type extensions.vector(32) using null;
