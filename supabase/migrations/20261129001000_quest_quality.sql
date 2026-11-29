-- AI-assisted: Claude Code; reviewed/modified by Phey.
-- Quest quality for feed ranking (APP_BLUEPRINT.md §12.2 "Quality prior").
--
-- quality_score: the judge model's 1–5 score (how much someone would want to go do it), set when a quest
--   enters the catalog or is published. It's the starting point for a quest nobody has rated yet.
-- quality_blend: the judge score blended with people's ratings, with ratings weighted more heavily as they
--   accumulate. The judge counts as 3 ratings: blend = (3 × judge + n × avg_rating) / (3 + n), so the
--   judge's share is 3 / (3 + n): n = 0 → 100%, 3 → 50%, 9 → 25%, 27 → 10%. Every rating counts as much
--   as a third of the judge, and from the 4th rating on, people outweigh the judge.
--   Unscored quests (e.g. a user post before the judge has run) use a neutral 3.5 prior.
-- It's a generated column, so it updates by itself whenever the log trigger changes avg_rating/log_count.
alter table public.quests
  add column quality_score smallint check (quality_score between 1 and 5),
  add column quality_model text,
  add column quality_blend numeric(3,2) generated always as (
    round((3 * coalesce(quality_score, 3.5) + log_count * coalesce(avg_rating, 0)) / (3 + log_count), 2)
  ) stored;

-- Fallback feed (ML service down) and cold-start ordering read the best published quests first.
create index quests_quality_idx on public.quests (status, quality_blend desc);
