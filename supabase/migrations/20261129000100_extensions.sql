-- AI-assisted: Claude (claude.ai). Reviewed by Phey.
-- Extensions used by Sidequest: embeddings, geo, case-insensitive usernames, fuzzy search.
create extension if not exists vector with schema extensions;
create extension if not exists postgis with schema extensions;
create extension if not exists citext with schema extensions;
create extension if not exists pg_trgm with schema extensions;
