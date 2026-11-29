# Instructions for Claude Code

- Read `APP_BLUEPRINT.md` before doing anything. Follow its §14 phase order (ML first).
- UI must match `design/mockup/<Screen>.dc.html`: inline styles are exact values, `renderVals()` holds mock data and interaction state, `href`s show navigation. Where the blueprint and the mockup disagree on visuals, the mockup wins.
- Stack: Expo SDK 58 (Expo Router, NativeWind) in `apps/mobile`; Supabase (migrations in `supabase/migrations`, RLS on every table); FastAPI in `services/api`; ML in `ml/`.
- The app must run in Expo Go SDK 58: only use libraries bundled in Expo Go (install with `npx expo install`).
- Never commit secrets. Use `.env` (gitignored); keep `.env.example` updated. The Supabase service-role key is server-only.
- All accounts are private; no districts; quests are either at a place or "Anywhere".
- Add an AI-attribution comment to every generated file/function (course rule) and log notable AI help in `ATTRIBUTION.md`.
- Work on feature branches and open PRs; don't push to `main` directly.
