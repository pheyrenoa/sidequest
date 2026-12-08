# APP_BLUEPRINT.md — Sidequest (v4, matches the Claude Design mockup)

> **Source of truth** for building Sidequest: an **Expo (React Native, SDK 58)** app that recommends and auto-generates small local adventures ("sidequests") in Durham, NC, with a **Supabase** backend and a **Python ML service**.
>
> It is also the plan for a **CS 372 / ECE 386 (Intro to Applied ML, Fall 2026) final project**, so ML comes first in the build order (§14) and every ML component maps to a rubric item (§17).
>
> **Visual source of truth:** the Claude Design mockup (`https://claude.ai/artifact/U3oC34Cob7me4gAEQLeuaG`) and its exported files in **`design/mockup/`** (one `.dc.html` per screen, plus `Ticket`, `TabBar` and `Carousel` components). The UI must match them: layout, copy, colors, spacing, states, and which element links where. §4 and §5 transcribe the mockup into implementation specs. When this document and the mockup disagree on anything visual, **the mockup wins**.
>
> **For the Claude Code agent:** follow §14's phase order. Open the matching `design/mockup/<Screen>.dc.html` before building each screen. Treat the inline `style="…"` values as exact measurements and the `renderVals()` data as the mock content. Every generated file or function needs an AI-attribution comment (§15.4).

---

## 0. Status, decisions, assumptions

### 0.1 Confirmed product decisions (owner)

| ID | Decision |
|---|---|
| C1 | Users **post** sidequests, and others **complete, log (review), and rate** them. |
| C2 | **No districts.** Each quest has either **one place** (name, coordinates, distance from the user) or is **Anywhere** (no location: e.g., make hwachae, film a 5-clip day). |
| C3 | **No AI verification** of completion. It's honor-system; logs can include photos, but nothing is auto-judged. |
| C4 | Two AI systems: a **personalized recommender** and an **automatic quest generator** that runs in the background when new places appear. Users never prompt the AI. |
| C5 | **Durham, NC** is the only launch city. |
| C6 | **Three tabs: Feed · Explore · Passport.** "Post a quest" is a floating button on Feed and Explore. |
| C7 | **Spin-offs:** any quest can be remixed via "Make your own spin-off". The spin-off links to the original ("↳ Spin-off of …"), and the original's author gets credit ("spin-offs inspired"). |
| C8 | **Quest logs** (not "reviews"): rating + text + up to 6 photos, sorted **newest first only**, with threaded replies. |
| C9 | **All accounts are public** (owner decision 2026-11-29, replaces private accounts). Anyone signed in can see a user's profile, posted and completed quests, followers and following. **Following is instant** (no request/accept). The only private thing is a quest log whose author turned off "Show my log on the quest page". Settings has **no privacy section**. |
| C10 | Social: profiles with a Follow button, follower/following counts, a **Find people** tab, people search, "people you follow did this" on quests, and new-follower notifications. |
| C11 | Quest photos: up to **6 per quest**. The creator picks a **cover**, which fills the ticket stub. Quests without photos show a **purple stub**. |
| C12 | Price tiers: **Free**, **Budget-friendly (under $20 per person)**, **Splurge**. |
| C13 | Feed filters (icon-only chips, multi-select dropdowns): **Time**, **Price**, **Distance** (Close by ≤ 30-min walk · Venture out 1+ mi · Anywhere), **Who** (Solo · With friends). No indoor/outdoor filter. |
| C14 | **Email + password** (owner decision 2026-11-29, replaces the emailed 6-digit code): create an account with email and a password, then **pick a username**; sign in with the same email and password. No confirmation email for now, no guest mode. |
| C15 | Platform: **Expo SDK 58**, run on the owner's phone with **Expo Go**. A **web export** of the same code is deployed for graders (rubric "web app" item). |
| C16 | Backend: **Supabase** (Postgres + pgvector, Auth, Storage) plus a **FastAPI** ML service. Version control on **GitHub**. |

### 0.2 Assumptions (change if wrong)

| ID | Assumption |
|---|---|
| A1 ⚠ | Solo project (claims the 10-pt solo item). |
| A2 ⚠ | No public beta. Interaction data comes from the Yelp Open Dataset proxy plus LLM-simulated personas. |
| A3 | Yelp Open Dataset is academic-only: fine for the course, but must be replaced before any commercial launch. |
| A4 | Free or low-cost tiers: Supabase Free, Render, Modal credits, Upstash, Resend, Vercel. |

### 0.3 How the course rubric shapes the product
One goal: **"Get the right sidequest to the right person in Durham, safely."** The recommender is the demand side, and the automatic generator plus user posts are the supply side. Every ML component must serve that loop. Evidence beats features: each claimed rubric item needs a results artifact in `docs/results/` (§12.6).

---

## 1. Product overview

**Problem.** Students and newcomers default to the same few places. Discovery apps list *places*; nobody gives you a concrete, doable *thing to do* sized to your free hour and budget.

**Value proposition.** *Your free hour, turned into a small adventure.* A personalized feed of local and "Anywhere" quests, shown as collectible tickets. Do one, log it with photos, see what friends did, and remix quests into your own spin-offs.

**What's different**
- Quests, not places: steps, time, cost, who, and a reward (XP).
- Personalized ranking with honest "Why this quest?" reasons.
- A catalog that grows itself: new places become new quests automatically, without copying existing ones.
- Remix culture: spin-offs credit the original.
- Safety by design: no leaderboards or dares, no real-time location sharing, and a safety screen on every post and AI quest.

**Usage.** 2–4×/week, one-handed: pick a quest in 1–3 minutes, do it offline, log it in about 30 seconds.

---

## 2. Personas, requirements, features

### 2.1 Personas
| Persona | Needs |
|---|---|
| **Maya, Duke sophomore** (primary; mock user `@maya_explores`) | Cheap, walkable, 1–2 hr, solo or with a friend |
| **Jordan, new transplant** (`@jordan_k`) | Learn the city, meet people through shared quests |
| **Dee, local creator** (`@dee_bullcity`) | An audience for hidden gems; credit when others spin off her quests |
| **Course grader** | Opens the web export; reads How it works |

### 2.2 Testable requirements
| ID | Requirement |
|---|---|
| R1 | Email + password → username → onboarding → feed in ≤ 2 minutes; onboarding steps are skippable. |
| R2 | The feed is personalized (two people see different orders) and honors multi-select Time/Price/Distance/Who filters server-side. |
| R3 | Every feed quest has "Why?" with ≥ 2 faithful reasons. |
| R4 | Save, start, abandon, and complete are optimistic and logged as recommender events. |
| R5 | Completion requires stars; the log text and up to 6 photos are optional; no verification. |
| R6 | Quest pages show Where (pin · place · miles + tappable map) or the Anywhere note, then steps, photos carousel, spin-offs (max 3 + "See all N"), and quest logs (max 3 + "See all N"). |
| R7 | Spin-offs keep a `parent_quest_id`, show "↳ Spin-off of …", must change at least one step, and increment the original author's "spin-offs inspired". |
| R8 | All accounts are public. Follow is instant (one tap, undo by unfollowing). Any signed-in user can see a profile's posted and completed quests. |
| R9 | Auto-generation publishes ≤ 2 grounded, novel, safe quests per new place within 24 h (§12.4). |
| R10 | Production hardening: rate limits, caching, monitoring, structured logs, fallbacks (§9.7). |

### 2.3 Feature list (MVP = everything in the mockup)
| ID | Feature | Mockup file(s) | Backend |
|---|---|---|---|
| F1 | Email + password sign-up/sign-in + username | `SignIn` | Supabase Auth + `profiles` |
| F2 | Onboarding: interests, constraints, location permission, 8-card calibration | `Interests`, `Constraints`, `DistrictPick` (location screen; legacy filename), `Calibrate` | `preferences`, ML `/v1/onboarding` |
| F3 | Personalized feed + icon filters + search bar + continue banner | `Feed` | ML `/v1/feed` |
| F4 | Search (Quests / People) | `Search` | Postgres FTS + pgvector; `profiles` |
| F5 | Why this quest? | `Why` | ML `/v1/explain` |
| F6 | Explore map (pins) + list (On the map / Anywhere) + Post FAB | `Explore` | `quests` bbox query |
| F7 | Quest detail (user, AI, Anywhere variants) | `Detail`, `DetailAI`, `DetailAnywhere` | `quests`, `quest_photos`, `logs` |
| F8 | Spin-offs: create, view, list all | `PostSpinoff`, `Spinoff`, `AllSpinoffs` | `quests.parent_quest_id` |
| F9 | Post a quest (At a place / Anywhere, photos + cover) | `Post` | `quests`, Storage, ML `/v1/safety/check` |
| F10 | Complete + quest log with photos | `Complete` | `user_quests`, `logs`, `log_photos` |
| F11 | Quest logs list with threaded replies | `Reviews` (legacy filename) | `logs`, `log_replies` |
| F12 | Report | `Report` | `reports` |
| F13 | Passport: stats, recent quests, Active/Saved/Done/Posted | `Passport` | views over `user_quests`, `quests` |
| F14 | Followers / Following / Find people | `Followers` | `follows` |
| F15 | Public profile | `Profile` | RLS-guarded queries |
| F16 | Notifications | `Notifications` | `notifications` |
| F17 | Settings (Account, Notifications, Appearance, About, Delete) | `Settings` | `profiles`, `notification_prefs` |
| F18 | Edit preferences + recalibrate | `EditPrefs` | `preferences` |
| F19 | How it works (+ results placeholders) | `HowItWorks` | static + `docs/results` |
| F20 | Offline / error | `Offline` | — |
| F21 | Admin: moderation + generation runs (web only) | `Admin` | `reports`, `generation_runs` |
| F22 | Automatic generation (no UI of its own) | AI badge on tickets | ML worker §12.4 |

**Excluded:** districts, leaderboards and dares, AI completion checks, chat/DMs, public accounts, a user-prompted generator screen, guest mode, payments.

---

## 3. Screen inventory and navigation map

| ID | Screen | Mockup file | Presentation | Route (Expo Router) |
|---|---|---|---|---|
| S01 | Landing | `Main.dc.html` | Full screen | `/(auth)/index` |
| S02 | Sign in / create account: email + password → username | `SignIn.dc.html` | Full screen, 3 steps | `/(auth)/sign-in` |
| S03 | Interests | `Interests.dc.html` | Onboarding 1/4 | `/(onboarding)/interests` |
| S04 | Constraints | `Constraints.dc.html` | Onboarding 2/4 | `/(onboarding)/constraints` |
| S05 | Location permission | `DistrictPick.dc.html` | Onboarding 3/4 | `/(onboarding)/location` |
| S06 | Calibrate | `Calibrate.dc.html` | Onboarding 4/4 | `/(onboarding)/calibrate` |
| S10 | Feed | `Feed.dc.html` | Tab root | `/(tabs)/feed` |
| S16 | Search | `Search.dc.html` | Full-screen push | `/search` |
| S12 | Why this quest? | `Why.dc.html` | Bottom sheet | `/why/[recId]` (modal) |
| S14 | Explore | `Explore.dc.html` | Tab root | `/(tabs)/explore` |
| S11 | Quest detail | `Detail` / `DetailAI` / `DetailAnywhere` | Stack push | `/quest/[id]` |
| S11b | Spin-off detail | `Spinoff.dc.html` | Stack push (same route; parent banner) | `/quest/[id]` |
| S11c | All spin-offs | `AllSpinoffs.dc.html` | Stack push | `/quest/[id]/spinoffs` |
| S18 | Post a quest | `Post.dc.html` | Full-screen modal | `/post` |
| S18b | Make your own spin-off | `PostSpinoff.dc.html` | Full-screen modal | `/post?parent=[id]` |
| S13 | Complete quest + log | `Complete.dc.html` | Full sheet → stamp screen | `/quest/[id]/complete` (modal) |
| S23 | Quest logs | `Reviews.dc.html` | Full sheet | `/quest/[id]/logs` (modal) |
| S27 | Report quest | `Report.dc.html` | Half sheet | `/quest/[id]/report` (modal) |
| S21 | Passport | `Passport.dc.html` | Tab root | `/(tabs)/passport` |
| S21b | Followers / Following / Find people | `Followers.dc.html` | Stack push | `/people?tab=` |
| S22 | Profile | `Profile.dc.html` | Stack push | `/u/[username]` |
| S24 | Notifications | `Notifications.dc.html` | Stack push | `/notifications` |
| S25 | Settings | `Settings.dc.html` | Stack push | `/settings` |
| S26 | Edit preferences | `EditPrefs.dc.html` | Stack push | `/settings/preferences` |
| S28 | How it works | `HowItWorks.dc.html` | Stack push | `/how-it-works` |
| S29 | Offline / error | `Offline.dc.html` | Full screen | (global error boundary) |
| S30 | Admin | `Admin.dc.html` | Web-only page | `/admin` (web, `is_admin`) |

```mermaid
flowchart TB
  S01[Landing] --> S02[Sign in: email→code→username] --> S03[Interests] --> S04[Constraints] --> S05[Location] --> S06[Calibrate] --> Feed
  subgraph Tabs
    Feed[S10 Feed]
    Explore[S14 Explore]
    Passport[S21 Passport]
  end
  Feed --> Search[S16 Search] --> Detail
  Feed --> Detail[S11 Quest detail]
  Feed -.sheet.-> Why[S12 Why]
  Feed --> Notif[S24 Notifications]
  Feed -.FAB.-> Post[S18 Post]
  Explore -.FAB.-> Post
  Explore --> Detail
  Detail -.menu/box.-> PostSpin[S18b Spin-off form] --> Spin[S11b Spin-off detail]
  Detail --> AllSpin[S11c All spin-offs] --> Spin
  Detail -.sheet.-> Logs[S23 Quest logs]
  Detail -.sheet.-> Complete[S13 Complete] --> Passport
  Detail -.sheet.-> Report[S27 Report]
  Detail --> Profile[S22 Profile]
  Passport --> People[S21b Followers/Following/Find people] --> Profile
  Passport --> Settings[S25] --> Prefs[S26] --> S06
  Settings --> How[S28 How it works]
  Passport -->|Mark complete| Complete
```

**Link map (must match mockup `href`s):** Ticket → its quest detail · "Why?" → S12 · bell → S24 · avatar → S21 · search bar → S16 · continue banner → S11 (active quest) · Post FAB / post nudge → S18 · Detail ⋯ menu → Make your own spin-off (S18b) / Copy link (toast) / Report (S27) · spin-off box button → S18b · spin-off rows → S11b · "See all N spin-offs" → S11c · log "Reply" / "See all N quest logs" → S23 · Passport "Mark complete" → **S13 directly**; S13 ✕ → **S11** · Passport follower counts → S21b · gear → S25.

---

## 4. Visual design system (transcribed from the mockup)

### 4.1 Direction
**"Purple ticket, yellow paper."** The app sits on a soft yellow page. Quests are collectible **admission tickets**: a light-purple body, a dashed lilac tear line with punched notches, and a photo stub (or a deep-purple "SIDEQUEST" stub). Haze purple is the action color. Yellow appears only as small rewards: the XP pill, the "New" badge, the "↳ Spin-offs" badge, the continue-banner play icon, map pins, and the completion stamp. Keep everything else neutral (white cards, lilac tints).

### 4.2 Color tokens (exact)

| Token | Hex | Used for |
|---|---|---|
| `bg` | `#FFFBEA` | App background, every screen; also ticket notch fill |
| `surface` | `#FFFFFF` | Cards, sheets, tab bar, inputs on bg, search bar |
| `ticket` | `#F2EBF7` | Ticket body (left side) |
| `ticketLine` | `#E4D9EE` | Ticket border; card borders; dividers |
| `ticketDash` | `#D6C6E6` | Ticket footer dashed divider |
| `perforation` | `#C8A2C8` (Lilac) | Ticket tear line dashes; dashed "Add" tiles |
| `stubPlain` | `#5B4592` | Stub when no photo (with 12 px dot grid at 10% white) |
| `stubText` | `#EADCF5` | Vertical "SIDEQUEST" on plain stub |
| `tint` | `#F2EBF7` | Chips, inputs, segmented-control tracks, info boxes |
| `tint2` | `#EADCF5` | Step-number circles, AI badge on cards, active tab icon fill |
| `line` | `#E4D9EE` | Borders, dividers |
| `ink` | `#231942` | Primary text |
| `ink2` | `#5D5277` | Secondary text |
| `ink3` | `#8A80A3` | Inactive stars outline |
| `primary` (Haze) | `#4E387E` | Primary buttons, active chips/tabs, links, avatars |
| `primaryDeep` | `#3C2A66` | "Make your own spin-off" button |
| `sun` | `#FFE87C` | XP pill, "New" badge, "↳ Spin-offs" badge, continue play icon, completion stamp |
| `pin` | `#FFD84D` | Map-pin icon fill (outline `primary`, center dot white) on tickets and quest pages |
| `dot` | `#E8B400` | Unread notification dot |
| `star` | `#C99A06` text · `#FDD017` fill | Ratings |
| `success` | `#2F6B4C` on `#E7F3EC` | Safety "Looks good", accepted states |
| `danger` | `#B3261E` | Report, delete, errors |
| `scrim` | `rgba(35,25,66,.42)` | Sheet backdrops |

Contrast: white on `primary` ≈ 9.6:1; `primary` on `sun` ≈ 7.8:1; `ink2` on `bg`/`tint` ≥ 5.9:1.

### 4.3 Typography (Google Fonts via `@expo-google-fonts/*`)

| Style | Font | Size/line | Weight | Use |
|---|---|---|---|---|
| Display | Fraunces | 30–32/36–38 | 600 | Onboarding headlines, "Stamped!" |
| Title | Fraunces | 22/28 | 600 | Greeting, profile names, sheet titles |
| Ticket title | Fraunces | 19/23 | 600 | Ticket title, card titles (16/21 on rows) |
| Section | Inter | 17 | 700 | "The quest", "Where", "Photos · 4", "Quest logs · 22" |
| Body | Inter | 15–16/22–24 | 400 | Text, inputs |
| Small | Inter | 12–14/18–20 | 400/600 | Meta, hooks (13/18) |
| Mono label | Space Mono | 10–11, letter-spacing 1 | 400/700 | "ADMIT ONE · No.0388", "STEP 1 OF 4", group labels, step numbers |

### 4.4 Spacing, radii, elevation
- Screen padding **16** (20 on onboarding/sheets). Section gap on quest pages **22**. List gaps 10–14.
- Radii: ticket and cards **14**, buttons **12**, chips and inputs **10**, sheets **24** top, pills **999**.
- Ticket shadow: `0 2px 6px rgba(35,25,66,.10)`. FAB: `0 8px 24px rgba(35,25,66,.22)`. Sheets: `0 -8px 24px rgba(35,25,66,.18)`.
- Touch targets ≥ 44×44.

### 4.5 Core components (exact specs; see `design/mockup/*.dc.html`)

**QuestTicket** (`Ticket.dc.html`): the most important component, used everywhere a quest is listed.
```
┌───────────────────────────────────────┬┐┌──────────┐
│ ADMIT ONE · No.0388   ⏱ 60 min [+30 XP]│┊│          │
│ [AI-made] [New] [↳ Spin-off]           │┊│  cover   │
│ Trail mile, then a treat   (Fraunces 19)│┊│  photo   │
│ hook, 2 lines max (13/18, ink2)         │┊│ (104 px) │
│ 📍 American Tobacco Trail · 0.8 mi      │┊│          │
│ - - - - - - - - - - - - - - - - - - - -│┊│          │
│ Under $20 · Any        ★ 4.6 · @dee     │┊│          │
└───────────────────────────────────────┴┘└──────────┘
```
- Row direction; min height 176; whole ticket is one pressable (→ quest detail).
- **Body:** bg `ticket`, 1 px `ticketLine` border except on the right, radius 14 on the left only, padding 11/12/10/14, column gap 6.
  - Header row: left "ADMIT ONE · No.{no}" (Space Mono 10, ls 1, `ink2`). Right: clock icon + "{min} min" (Inter 12/700 `primary`), then the XP pill "+{xp} XP" (bg `sun`, text `primary`, 11/700, padding 2×7, radius 999).
  - Badges row (only if any): "AI-made" (white bg, `primary` text), "New" (`sun` bg, `primary` text), "↳ Spin-off" (white bg). All 10/700, padding 2×7.
  - Title: Fraunces 19/23. Hook: 13/18 `ink2`, clamp to 2 lines.
  - Location line: pin icon 15 px (fill `pin`, stroke `primary` 1.75, white center), place name 13/600 (ellipsis), then " · {dist}" 13/400 `ink2`. **Anywhere quests** use a globe icon + "Anywhere" 13/600 + " · no location needed".
  - Footer: 1 px dashed `ticketDash` top border, padding-top 6, 12 px `ink2`. Left "{cost} · {group}". Right "★ {rating} · {author}" (star `star`, rating bold `ink`).
- **Perforation:** a 2 px wide strip of vertical dashes (`perforation` 6 px on, 5 px off). Two 22 px circles filled `bg` sit centered on it, half outside the top and bottom edges, so the ticket looks punched.
- **Stub:** 104 px wide, radius 14 on the right only. Shows the cover photo (`resizeMode="cover"`). If there are no photos: `stubPlain` with a 12 px dot grid and vertical "SIDEQUEST" (Space Mono 11/700, ls 3, `stubText`, reading bottom-to-top).

**TabBar** (`TabBar.dc.html`): height 84 including safe area, `surface`, 1 px `line` top border. Three equal tabs: **Feed** (ticket icon), **Explore** (map icon), **Passport** (passport/book icon). Labels are 11/700. Active tab: `primary` color, a 28×3 `primary` bar above the icon, and the icon filled `tint2`. Inactive: `ink2`, outline icon.

**PhotoCarousel** (`Carousel.dc.html`): square (1:1), full content width, radius 14. Horizontal paging with snap (swipe right/left like Instagram), "n/N" pill top-right (`rgba(35,25,66,.72)`, white 12/700), and dots below (7 px; active `primary`, inactive `#D9CFE6`). Up to 6 photos.

**Buttons:** Primary 52 h, `primary` bg, white 16/600, radius 12. Secondary 52 h, white bg, 1.5 px `primary` border, `primary` text. Spin-off button 48 h `primaryDeep`, white 15/700.

**Icon filter chip** (Feed): 40 h, min-width 48, radius 12, icon 20 px + chevron 12 px. Inactive `tint` bg / `ink` icon; open `#E4D9EE`; active (≥ 1 option selected) `primary` bg, white icon, plus a count digit.

**Segmented control:** `tint` track, radius 10, padding 3. Active segment white, radius 8, 13/700 text, height 36.

**Sheets:** white, radius 24 top, 36×4 `line` grab handle, `scrim` backdrop. Close on drag-down, backdrop tap, or ✕.

**Toast:** `ink` bg, `bg`-colored text, radius 12, 16 px from the sides, above the tab bar. Optional action link in `sun`/white bold.

**Post FAB:** extended pill "＋ Post a quest" (52 h, `primary`, white 15/700, white plus) at bottom-right, 16 px above the tab bar on Feed. On Explore it's a 56 px circle stacked under a 44 px white "locate me" button.

### 4.6 Icons, motion, accessibility
- Icons: Lucide-style outline, 1.75–2 stroke (`lucide-react-native`).
- Motion: 200 ms ease-out standard, sheets spring-in about 280 ms, completion stamp drop (scale 1.4 → 1, rotate −8°) with a success haptic (`expo-haptics`). Respect Reduce Motion.
- Accessibility: every icon-only control has `accessibilityLabel` (copy from the mockup's `aria-label`s). Segmented controls and filters expose selected state. Text scales to 200% without clipping.

---

## 5. Screen-by-screen specs (one per mockup file)

Format: **Layout (top→bottom) · Behavior · Data · Links.** Copy all text exactly as in the mockup.

> **Mockup content is placeholder data (owner rule, 2026-11-29).** Names (Maya, Dee, Jordan…), quests, counts,
> ratings, dates and notification examples in the mockup only show the *layout and format* (e.g. how a notification
> or the "★ 4.6 · @user" ticket footer looks). The app shows each user's real data: their own name, follows,
> followers, quests and notifications. Never seed or hard-code the mockup's people, quests or notifications.
> Fixed UI copy (button labels, headings, empty states) is still copied exactly.

### S01 Landing — `Main`
- **Layout:** logo row (28 px `primary` rounded square with a small rotated `sun` diamond, then "Sidequest" Fraunces 24 `primary`). Hero: two overlapping QuestTickets rotated −5° and +3° (Thrift outfit, Bull City Mural Hunt). Headline "Your free hour, turned into a small adventure." (Display 32). Body "Personal, local, safe quests around Durham. Post your own, or spin off someone else's." Bottom: primary "Get started" and text link "I already have an account".
- **Links:** both → S02. No guest option.

### S02 Sign in — `SignIn` (2 steps in one screen)
> Owner decision (2026-11-29): email + password instead of the mockup's emailed code. Reuse the mockup's input, button,
> heading and spacing styles exactly; the code-entry boxes, "Change email" and "Resend" are not used.
1. **Email + password:** segmented control **Sign in | Create account** (§4.5 style). Email input, Password input with a
   "Show" toggle (min 8 characters; on Create account a hint line under it). Primary "Sign in" / "Create account"
   (45% opacity until the fields are valid). Errors appear under the field in `danger` ("Wrong email or password",
   "An account with this email already exists").
2. **Username** (new accounts only): "Pick a username", "This is how people find and follow you." An `@` prefixed input with live validation (3–20 chars `[a-z0-9_.]`). Message below: green "@x is available" or red "is taken" / format hint, with a matching border color. "Display name" input. Primary "Continue" (disabled at 45% opacity while invalid).
- **Behavior:** Create account → `supabase.auth.signUp({ email, password })` → step 2. Sign in → `signInWithPassword({ email, password })` → Feed (or step 2 if the user never picked a username). Back arrow steps backward. Footer: Terms/Privacy line. No "Forgot password" yet: it needs outgoing email (add with SMTP later).

### S03 Interests — `Interests`
- 4-segment progress bar (1 filled `primary`), back arrow, "Skip" (→ Feed). "STEP 1 OF 4" (mono), "What sounds fun?", "Pick at least 3. This seeds your feed."
- 12 toggle chips (46 h; selected `primary` bg + white text): Food & drink · Outdoors & trails · Art & murals · History · Music & nightlife · Thrift & shopping · Books · Fitness · Photography · Hidden gems · Games & puzzles · Campus life.
- "Continue" (no count in the label; 45% opacity until ≥ 3 selected) → S04.

### S04 Constraints — `Constraints`
- "STEP 2 OF 4", "What's a typical quest for you?". Four single-select chip rows: **Time** (Under 1 hr / 1–2 hr / 2–4 hr / Half day), **Price** (Free / Budget-friendly / Splurge), **Getting around** (Walk / Bike or scooter / Bus / Car), **Usually** (Solo / With friends / Either). Defaults: 1–2 hr, Budget-friendly, Walk, Either. Continue → S05.

### S05 Location permission — `DistrictPick`
- "STEP 3 OF 4", "See how far each quest is", privacy copy ("…only to show distances like '0.8 mi'… Never shared, never tracked in the background."). An illustration map (220 h) with a user dot, a radius ring, and "0.4 mi" / "1.4 mi" / "Anywhere" chips. Primary "Use my location" (`expo-location` foreground permission, one-shot) and text "Not now". Both → S06.

### S06 Calibrate — `Calibrate`
- "STEP 4 OF 4", "Quick gut check", "Would you do this? Swipe or tap." A card stack: the current QuestTicket on top, two tinted cards rotated behind it. Below: 64 px circle ✕ "Nah" (white, `primary` border) · counter "3/8" (mono) · 64 px circle ✓ "Yes" (`primary`, white check). Swipe right = yes, left = no (`react-native-gesture-handler` + Reanimated).
- After 8 cards: check circle, "Your feed is ready", "{n} yes · {m} nah", primary "See my feed" → Feed. Posts the answers to ML `/v1/onboarding`.

### S10 Feed — `Feed`
- **Header:** "Good afternoon, {name}" (Fraunces 22) and "Saturday afternoon · Durham" (`ink2`). Right side: bell (unread `dot`) → S24, avatar (34 px `primary` circle, white initial) → S21.
- **Sticky filter row:** four icon chips in this order: Time (clock), Price (dollar coin), Distance (map pin), Who (people). Each opens a bottom sheet with checkbox rows (multi-select) and two buttons: "Clear" (secondary) + "Show {n} quests" (primary, live count).
  - Time: Under 1 hr · 1–2 hr · 2–4 hr · Half day (4+ hours)
  - Price: Free ($0) · Budget-friendly (Under $20 per person) · Splurge (Worth treating yourself)
  - Distance: Close by (Up to a 30-min walk) · Venture out (More than a mile away) · Anywhere (No location needed)
  - Who: Solo (Just you) · With friends (2 or more people)
  - When any filter is set, a summary line "{n} quests · Free, Close by…" with "Clear all" appears under the chips.
- **Content:**
  1. Search bar (46 h, white, `line` border, "Search quests or people") → S16.
  2. Continue banner (only with an active quest): `tint` bg, 34 px `primary` circle with a **`sun` play icon**, "Continue your quest" (12/700 `primary`) over the quest title, chevron → its S11.
  3. "Today's pick" + QuestTicket + row of primary "Start quest" (→ S11) and secondary "ⓘ Why?" (→ S12).
  4. "More for you" + QuestTickets (cursor-paginated, 10 per page).
  5. Empty state (filters too tight): card "No quests match all of that", "Loosen a filter, or post one that fits.", "Clear filters".
  6. Dashed lilac card "Know something better nearby?" / "Post a quest, or spin off one you liked" → S18.
- **FAB** "＋ Post a quest" → S18. TabBar (Feed active).
- **Ranking rules:** AI quests at most 4 per 10 cards; Anywhere quests at most 3 per 10; quests < 7 days old get the "New" badge.
- **Mock content to seed:** Open-studio crawl (AI, New, no photo), Trail mile then a treat (trail photo), Bull City Mural Hunt, Make hwachae (Anywhere), Film a 5-clip day (Anywhere), Trail mile then a porch-swing sunset (spin-off), Plaque detective, Taco truck taste-off, Drop-in pottery night (Splurge).

### S16 Search — `Search`
- Top: search field (focused, 2 px `primary` border) + "Cancel" → Feed. Segmented **Quests | People**.
- Empty query: "Recent" rows (clock icon) and "Try" chips.
- Quests: "{n} quests for '{q}'" + QuestTickets. No results: card "Nothing for '{q}' yet" + "Post a quest".
- People: rows (44 px avatar, name, @username · context) with a button: **Follow** (`primary`) / **Following** (outlined) → follows or unfollows instantly. Row → S22.

### S12 Why this quest? — `Why`
- Sheet over a dimmed feed. "Why this quest?" + quest name, then 4 reason rows (38 px `tint` icon tile + sentence with bold keywords): interests matched · fits usual time/price · "**3 people you follow** did this" · "Somewhere new: you haven't done a quest near **Golden Belt Arts**". "How recommendations work →" (→ S28). Buttons: "Show fewer like this" (secondary, logs a dismiss) and "Got it" (primary).

### S14 Explore — `Explore`
- Full-bleed map (`react-native-maps`; web: list fallback). Streets only, **no district outlines**. Quest pins are 30 px `primary` circles with a white count, clustered.
- Floating search pill "Search quests in Durham" → S16. Right stack: 44 px white "Locate me" above a 56 px `primary` ＋ FAB → S18. Long-press on the map opens S18 with that location (no visible pop-up by default).
- Bottom sheet (356 h above the tab bar): segmented **On the map | Anywhere**. Rows: 12 px dot, title, "{place} · {dist} · {price}" (or "Anywhere · 45 min · Under $20"), and a right pill (`tint`) showing "New" or "★ 4.7" → S11.

### S11 Quest detail — `Detail` (user quest), `DetailAI` (AI quest), `DetailAnywhere` (no place)
**Top bar:** back · share · ⋯ (opens a menu: "↳ Make your own spin-off" → S18b, "Copy link" → toast "Link copied", "Report quest" (`danger`) → S27).

**Order of sections (gap 22):**
1. **QuestTicket** (non-pressable).
2. **People you follow** card: 3 overlapping 32 px avatars + "**Jordan**, **Priya** and 1 other you follow did this" + chevron → S22.
3. **Where:** section title, then one line: pin icon (20 px, `pin` fill) + place (15/600) + " · 0.8 mi" (`ink2`). Below it a 150 px tappable map preview (radius 14) with a `primary` pin and a white pill "Open in Maps ↗" (opens Apple/Google Maps via `Linking`; web → Explore). Note line under it (e.g., "Start at the downtown trailhead · one-mile stretch").
   - **Anywhere variant:** instead of the map, a `tint` note box with a globe icon: "**Anywhere** · no location needed. A dorm kitchen, a friend's place, wherever you are." Then "What you need" chips (e.g., Watermelon or any fruit · Sprite or soda water · Ice · Milk (optional)).
4. **The quest:** numbered steps (26 px `tint2` circles, Space Mono numbers).
5. **Photos · N:** PhotoCarousel (≤ 6).
6. **Spin-off box:** `tint` bg, `line` border, radius 14, padding 16. Contents: "↳ Spin-offs" `sun` badge, a Fraunces 19 prompt ("Love the trail but want a different reward?"), and a 48 h `primaryDeep` button "Make your own spin-off" → S18b. No caption.
7. **Spin-offs · N** (user quests): up to **3** rows (48 px cover thumb, title, "by @user · difference", rating), then the link "See all N spin-offs" → S11c.
8. **Why you're seeing this** card → S12 (feed-originated only).
9. **Quest logs · N:** up to **3** log cards (avatar, @user, stars, relative date, text, up to 2 photo thumbs 64 px, "2 replies · Reply" → S23), then the link "See all N quest logs" → S23.
10. **Posted by** row (avatar, "Posted by @dee_bullcity", "41 quests posted · 12 spin-offs of their quests") → S22. AI quests have no Posted-by row; the ticket says "by Sidequest AI".
- **Sticky action bar** (above the tab bar): idle = secondary "Save" (bookmark fills `primary` when saved) + primary "Start quest". Active = secondary "Abandon" + primary "Mark complete" → S13.
- **AI variant:** the ticket has the "AI-made" and "New" badges. There is **no "How this quest was made" box**.

### S11b Spin-off detail — `Spinoff`
- Above the ticket: a `tint` banner "↳ SPIN-OFF OF / **Trail mile, then a treat** by @dee_bullcity" → original S11.
- Ticket (with the "↳ Spin-off" badge) → yellow-free info box "What's different" (`tint`) → Where (map) → steps, each tagged ORIGINAL or CHANGED (changed steps get a `tint2` number circle) → Photos → Posted by @jordan_k → spin-off box ("Want to change it up again?"). Credit for further spin-offs goes to both the spin-off author and the original.

### S11c All spin-offs — `AllSpinoffs`
- Title "Spin-offs · 7". Badge row "↳ Spin-offs of **Trail mile, then a treat**" → original. A list of QuestTickets (spin-off badge). A `primaryDeep` "Make your own spin-off" button at the end.

### S18 Post a quest — `Post`
- Full-screen modal. Top bar: ✕ (→ previous screen; confirm if dirty) · "Post a quest" · "Preview".
- Dashed card "↳ Start from an existing quest? Find one you like and make a spin-off" → S16.
- Title · Hook · Steps (numbered rows + "+ Add step").
- **Where:** segmented **At a place | Anywhere**. At a place = row with pin + "**Brightleaf Square** · 0.5 mi" + "Change", plus the hint "New spot! Sidequest may suggest more quests here." Anywhere = `tint` note "No location needed… It won't show on the map."
- **Photos:** a 3-column grid of square thumbs (≤ 6) plus a dashed "Add" tile. Tap a photo to make it the cover: a "★ Cover" pill top-left and a 3 px `primary` border. Counter "{n}/6 · tap one to make it the cover". Helper text: "The cover goes on the side of your ticket. No photos? We'll use a purple stub."
- Time slider (15–240 min) · Price chips (Free / Under $20/person / Splurge) · Indoors or outdoors (Outdoors / Indoors / Either; a ticket fact, not a feed filter) · Who (Solo / With friends / Either) · Suggested tags.
- Live safety chip (green "Looks good: passes safety checks"). Sticky primary "Publish" → toast "Your quest is live · View in Passport".

### S18b Make your own spin-off — `PostSpinoff`
- Title "Make a spin-off". A `primary` card at the top: "SPINNING OFF / Trail mile, then a treat / by @dee_bullcity · Dee gets credit, and your quest shows 'Spin-off of' this one."
- Prefilled title/hook. Steps copied from the original, each tagged "Original"; edited steps are highlighted (`tint`, lilac border, `primary` "Your change" tag). Helper: "Change at least one."
- Where (prefilled "American Tobacco Trail · 0.8 mi · same as original") · Your photos (same picker + cover) · Price · Time · safety chip · primary "Publish spin-off" → toast "Spin-off live · credited to @dee_bullcity · View".

### S13 Complete quest — `Complete`
- Full sheet (780 h) over the quest. "You did it?" + quest title + ✕ (→ **S11**).
- "How was it? *" 5 stars (50 px targets; required) · "Your quest log (optional)" textarea ("How did it go? Did you do it differently?") · "Photos (up to 6)": thumbs + dashed Add · toggle "Show my log on the quest page" · note "Honor system, no proof needed. Followers see this as 'this week', never in real time." · primary "Complete & stamp" (45% opacity until rated).
- **Success screen:** full `primary` background, a 190 px `sun` dashed stamp rotated −8° ("SIDEQUEST PASSPORT", quest name, date), "Stamped!", "You rated it 5 of 5 · +30 XP · 15 quests stamped", buttons "Back to feed" (outlined white) / "View passport" (`sun`), and the link "Got an idea to change it up? Make a spin-off".

### S23 Quest logs — `Reviews`
- Full sheet. "Quest logs · 22" + "{quest} · newest first" + ✕. **Newest first only** (no sort control).
- Each log: avatar, @user, stars, date, text, horizontal row of 84 px photo squares (≤ 6), "Reply" button, and a replies thread (indented 22 px, 2 px `tint2` left rule; "**user** · 2d" + text).
- Bottom composer: "Replying to **user** · Cancel" line when replying; a pill input "Reply to a log…" + 44 px `primary` send button. Sending appends the reply to the thread optimistically.

### S27 Report quest — `Report`
- Half sheet: "Report this quest", "{quest} · reports are anonymous". Radio rows: Unsafe or illegal · Place closed or wrong info · Spam · Offensive · Something else. `danger` button "Report". Then "Thanks for telling us… hidden for you" + "Back to feed".

### S21 Passport — `Passport`
- Header: 64 px avatar (`primary`, white initial, 3 px `tint2` ring), "Maya Chen", "@maya_explores · since Nov 2026", "**128** followers · **96** following" (→ S21b), gear → S25.
- Stats (3 white tiles): Quests done · XP · Spin-offs inspired.
- **Recent quests:** horizontal list of 128 px cards (96 px photo, title 13/700, "Nov 22 · ★5"); header "Recent quests" + "14 done". No stamps grid.
- Sticky segmented **Active 1 · Saved 7 · Done 14 · Posted 3**.
  - Active: a highlighted card (1.5 px `primary` border) with play tile, title, "{place} · {dist} · started 2 days ago", then "View quest" (secondary → S11) and "Mark complete" (primary → **S13 directly**).
  - Saved / Done / Posted: rows with a 40 px tile, title, sub, right tag (rating, "You ★5", "Live", "In review"). Posted starts with a dashed "+ Post another" row → S18 and shows spin-offs and "inspired 3 spin-offs".
- TabBar (Passport active).

### S21b Followers / Following / Find people — `Followers`
- Title "@maya_explores". Segmented **128 Followers | 96 Following | Find people**.
- Followers: "FOLLOWERS" rows with "Follow back" (`primary`) / "Following" (outlined). No requests section.
- Following: rows with "Following" (tap to unfollow).
- Find people: a search field "Search by name or @username" (live filter) + "PEOPLE YOU MAY KNOW" rows with "Follow" / "Following".
- No privacy footer note (accounts are public).

### S22 Profile — `Profile`
- Back, ⋯ (report/block). 72 px avatar, name, @username, bio. A 4-column stat row: followers · following · quests done · **spin-offs inspired** (that tile is `tint`).
- Buttons: **Follow** / **Following** (tap to unfollow) + "Share". "Followed by **{name}**, **{name}** and N others you follow" (names come from real follows).
- Sticky segmented **Posted N | Done N**. Both tabs show QuestTickets to everyone (no lock card).

### S24 Notifications — `Notifications`
- "Mark all read". Groups TODAY / EARLIER (mono labels). Types (exact copy):
  - "**{name}** started following you" + Follow back (or "Following")
  - "**Jordan Kim** made a spin-off of your quest **…**" (you got credit)
  - "**Dee Johnson**, who you follow, posted a quest: **…**"
  - "**Priya Shah** reviewed your quest **…** ★★★★★"
  - "**2 new quests** near Brightleaf Square, a spot you posted" (AI-made)
  - "Still on **…**?" + Complete / View quest

  - "Your quest **…** was approved and is live"
  - "**6 new quests** within a mile of you this week" (weekly digest)
- Unread rows show the `dot`.

### S25 Settings — `Settings`
- Groups: **ACCOUNT** (Email · Interests & preferences → S26 · Sign out → S01), **NOTIFICATIONS** switches (New followers · Spin-offs of my quests · Reviews on my quests · Weekly digest; on = `primary` track + white knob), **APPEARANCE** segmented (System / Light / Dark), **ABOUT** (How Sidequest works → S28 · Data sources & licenses · Version), and an outlined `danger` "Delete account". **No privacy section.**

### S26 Edit preferences — `EditPrefs`
- Interests chips (same 12) · Usual time · Price · "Measure distances from: My current location · Change" · card "Recalibrate · Redo the 8-card gut check" → S06 · sticky "Save" → S25.

### S28 How it works — `HowItWorks`
- `primary` header band with back, "How Sidequest works", subtitle. Four sections: (1) feed ranking as 3 numbered steps; (2) "New places become new quests" as 4 steps + a "Fresh this week" ticket; (3) safety paragraph; (4) results table with **placeholders `[x.xx]`** filled from `docs/results/*.json` at build time; (5) data and limits.

### S29 Offline — `Offline`
- Torn-ticket illustration, "Lost the trail", copy about offline sync, primary "Try again", link "Open my saved quests".

### S30 Admin — `Admin` (web only, `profiles.is_admin`)
- `primary` sidebar with tabs **Moderation · 4** / **Generation runs** (active tab `sun`). Moderation table: quest, author, flagged by (Classifier / 3 reports), reason, submitted, Approve/Remove. Generation runs table: run, trigger, places, ideas written, passed safety, passed "not a copy", published, model, plus a "Run now for a place" button.

---

## 6. Key journeys
1. **First launch:** S01 → S02 (email + password → username) → S03 → S04 → S05 → S06 → S10. About 2 minutes, every step skippable.
2. **Do a quest:** S10 → ticket → S11 → Start (sticky bar becomes Abandon / Mark complete; Feed shows the continue banner) → later S11 or S21 Active → Mark complete → S13 → stamp → S21.
3. **Spin-off:** S11 → spin-off box or ⋯ → S18b (change ≥ 1 step, add photos, pick a cover) → Publish → original's author notified → original lists it under Spin-offs.
4. **Post:** Feed/Explore FAB, long-press on the map, or Passport "Post another" → S18 → Publish → Passport Posted.
5. **Social:** S16 People or S21b Find people → Follow (instant) → their activity shows on S22 and in "people you follow did this"; they get a new-follower notification.
6. **Logs:** S11 "See all N quest logs" → S23 → Reply → thread.
7. **Auto-generation (system):** new place → worker → AI quest appears with "AI-made"/"New" badges in Feed/Explore; logged in S28/S30.

## 7. Navigation rules
- Expo Router: `(auth)`, `(onboarding)`, `(tabs)` groups. Tabs keep their own stacks and scroll positions. Re-tapping the active tab pops to root, then scrolls to top.
- Stack pushes slide from the right; modals (S18, S18b) slide up; sheets (S12, S13, S23, S27, filter sheets) use `@gorhom/bottom-sheet`.
- Android back and swipe-back match the in-app back arrow. Onboarding uses `router.replace` so back never returns to it after finishing.
- Deep links: `sidequest://quest/{id}`, `/u/{username}`.

## 8. Interactions and scrolling
- Feed: vertical scroll, sticky filter row, pull-to-refresh re-ranks, infinite scroll (prefetch 3 from the end). The FAB stays fixed.
- Ticket press: scale 0.985. Save/Start/Abandon/Complete are optimistic with rollback toasts.
- Carousel: horizontal paging; the counter and dots update on scroll end.
- Explore: the map owns gestures; the sheet drags by its handle; long-press (≥ 500 ms, < 8 px movement) → S18 with coordinates.
- S23: the keyboard lifts the composer (`KeyboardAvoidingView`); the list scrolls to the new reply.
- Haptics: light on chip toggles, success on stamp.

---

## 9. Technical architecture

### 9.1 Stack

| Layer | Choice | Why |
|---|---|---|
| App | **Expo SDK 58** (React Native 0.88), TypeScript, **Expo Router** | Runs in Expo Go on the owner's phone; the same code exports to web for graders |
| Styling | **NativeWind** (Tailwind for RN) with the §4.2 tokens in `tailwind.config.js` | Token parity with the mockup's inline styles |
| Fonts | `@expo-google-fonts/fraunces`, `/inter`, `/space-mono` | Mockup fonts |
| Gestures/animation | `react-native-gesture-handler`, `react-native-reanimated` | Calibrate swipes, sheets, stamp |
| Sheets | `@gorhom/bottom-sheet` | Filter sheets, Why, Complete, Logs, Report |
| Map | `react-native-maps` (in Expo Go); web fallback = list + static image | No districts; pins only |
| Device | `expo-location`, `expo-image-picker`, `expo-image` (+ `expo-image-manipulator` to resize to 2048 px and strip EXIF), `expo-haptics`, `expo-linking` | Location, photos, maps links |
| Server state | **TanStack Query** | Caching, optimistic updates, infinite lists |
| Client state | **Zustand** | Filters, composer, onboarding answers |
| Backend (data/auth/files) | **Supabase**: Postgres 15 + **pgvector** + **PostGIS**, Auth (**email + password**), Storage, Row Level Security | One managed service for DB, login codes and photos; Postgres matches the owner's experience |
| Email delivery | Not needed for MVP (no confirmation or code emails). Later: custom SMTP via Resend for password reset | — |
| ML/API service | **FastAPI** (Python 3.11) on **Render** | Feed ranking, explanations, safety checks, event→bandit updates, generation worker |
| GPU generator | **Modal** batch jobs (LoRA model) + Claude API fallback | §12.4 |
| Cache / rate limits | **Upstash Redis** | Feed cache, rate limits |
| Monitoring | Sentry (app + API), structured logs, `/metrics` | Production-grade evidence |
| Version control | **GitHub** monorepo, Actions CI (lint, typecheck, pytest, ML unit tests) | |
| Grader deployment | `npx expo export -p web` → **Vercel** | Rubric "deployed web app" |

### 9.2 Who talks to what
```mermaid
flowchart LR
  App[Expo app: phone via Expo Go / web on Vercel] -->|supabase-js + RLS| SB[(Supabase: Postgres+pgvector+PostGIS, Auth, Storage)]
  App -->|JWT| API[FastAPI on Render]
  API --> SB
  API --> Redis[(Upstash)]
  Worker[Generation worker: Render cron] --> SB
  Worker --> Modal[(Modal GPU LoRA)]
  Worker -.fallback.-> Claude[(Claude API)]
  ML[ml/ training + eval] --> Artifacts[(model files)] --> API
```
- **The app talks directly to Supabase** (RLS-protected) for CRUD: profiles, quests, photos, logs, replies, follows, notifications.
- **The app calls FastAPI** for the ML parts only: `GET /v1/feed`, `GET /v1/explain/{rec_id}`, `POST /v1/events`, `POST /v1/safety/check`, `POST /v1/onboarding`, `POST /v1/quests/publish` (server-side safety + embeddings + item vector, then insert with the service role).
- FastAPI verifies the Supabase JWT (JWKS) on every request.

### 9.3 Auth flow (email + password + username)
1. Create account: `supabase.auth.signUp({ email, password })`. **Confirm email is off** (hosted: Auth → Providers → Email → "Confirm email" off; local: `enable_confirmations = false`), so sign-up returns a session right away. Sessions are stored with `expo-secure-store`.
2. Sign in: `signInWithPassword({ email, password })`.
3. If there's no `profiles` row: show the username step. Check availability with the `username_available(name)` RPC (case-insensitive unique index), then insert the profile.
4. Passwords: minimum 8 characters (`minimum_password_length` in Auth settings). Rate limits: Supabase Auth's built-in sign-in limits.
5. Later (needs SMTP): password reset by email, and optionally turning email confirmation back on.

### 9.4 Photos
Storage buckets `quest-photos` and `log-photos` (public read for published content, write only to `{auth.uid()}/…`). The client resizes (≤ 2048 px, JPEG 0.85, EXIF stripped) and uploads, then inserts rows. Maximum 6 per quest/log (enforced by trigger). `quests.cover_photo_id` points to the chosen cover.

### 9.5 Security
RLS on every table (§10.3). The service role key lives **only** in FastAPI/worker env vars, never in the app. Inputs are validated with Zod (app) and Pydantic (API). User text sent to LLM context is delimited and schema-validated (§12.3).

### 9.6 Web export notes
`react-native-maps` → `Platform.OS === 'web'` renders the Explore list and a static map image. Haptics and secure store use web no-ops or `localStorage` fallbacks.

### 9.7 Production-grade considerations (rubric evidence)
| Concern | Implementation | Evidence |
|---|---|---|
| Rate limiting | Upstash sliding window: 60 req/min/user API; publish 10/day; safety check 30/min; events 120/min | `api/app/core/ratelimit.py` + 429 test |
| Caching | Feed pages cached per user + filter hash for 5 min; invalidated on save/dismiss/prefs change | hit-rate panel in `docs/results/production.md` |
| Monitoring | Sentry; `/metrics` histograms (`feed_latency`, `generation_job_duration`, `safety_block_total`, `fallback_total`) | screenshots |
| Error handling | Typed error envelope; worker retries + fallback model + dead-letter; safety fails closed; feed falls back to `quality_blend` order if ranking fails | tests + logs |
| Logging | Structured JSON with `request_id`, hashed user id, model version | sample |
| Latency | Feed p95 < 300 ms cached / < 800 ms uncached | `locust` report |

---

## 10. Data model (Supabase / Postgres)

### 10.1 Tables
All `id`s are `uuid default gen_random_uuid()` unless noted. Timestamps are `timestamptz default now()`.

| Table | Key columns | Notes |
|---|---|---|
| `profiles` | `id` (= `auth.users.id`), `username citext unique` (3–20, `[a-z0-9_.]`), `display_name`, `avatar_path`, `bio`, `is_admin bool`, `created_at` | **Every account is public** (no flag) |
| `preferences` | `user_id` PK, `interests text[]`, `time_pref`, `price_pref` (free/budget/splurge), `mobility`, `group_pref`, `calibration jsonb`, `user_vector vector(32)`, `distance_origin geography(point)` | |
| `places` | `name`, `category`, `geog geography(point)`, `address`, `source` (osm/durham_open_data/duke_events/user/manual), `source_ref unique`, `description`, `embedding vector(384)`, `tsv tsvector` | No district |
| `quests` | `title` (5–60), `hook` (10–140), `steps jsonb` (1–5 strings), `anywhere bool`, `place_id` (null iff anywhere), `est_minutes` (15–240), `price_tier` (free/budget/splurge), `setting` (indoor/outdoor/either), `group_size` (solo/friends/any), `tags text[]`, `needs text[]` (Anywhere "What you need"), `source` (user/ai/catalog), `author_id`, `parent_quest_id` (spin-off of), `changed_steps int[]`, `cover_photo_id`, `status` (draft/in_review/published/hidden/removed), `safety_label`, `xp`, `avg_rating`, `log_count`, `quality_score` (judge 1–5), `quality_model`, `quality_blend` (generated: judge blended with ratings, §12.2), `spinoff_count`, `gen_reason`, `generation_job_id`, `embedding vector(384)`, `item_vector vector(32)`, `category` (one of the 12; added 2026-12-07), `tsv`, `serial_no int` (ticket "No.0388", sequence) | Spin-off requires ≥ 1 changed step (trigger) |
| `quest_photos` | `quest_id`, `storage_path`, `position smallint` (0–5) | Max 6 (trigger) |
| `user_quests` | PK (`user_id`,`quest_id`), `status` (saved/active/completed/dismissed), `started_at`, `completed_at`, `times_completed` | |
| `logs` | `quest_id`, `user_id`, `rating smallint 1–5`, `body ≤ 1000`, `show_on_quest bool`, `created_at` | Sorted newest first |
| `log_photos` | `log_id`, `storage_path`, `position` | Max 6 |
| `log_replies` | `log_id`, `user_id`, `body ≤ 500`, `created_at` | Flat thread per log |

| `follows` | PK (`follower_id`,`followee_id`), `created_at` | |
| `notifications` | `user_id`, `type` (new_follower/spinoff_of_yours/followee_posted/log_on_yours/new_near_your_spot/quest_approved/still_on_quest/digest), `payload jsonb`, `read_at` | |
| `notification_prefs` | `user_id` PK, `new_followers`, `spinoffs`, `logs`, `digest` (bools) | Settings switches |
| `events` | `user_id`, `quest_id`, `type` (impression/open/save/unsave/dismiss/accept/abandon/complete/rate), `value`, `rec_id`, `position`, `context jsonb`, `idempotency_key unique` | Recommender log |
| `recommendations`, `bandit_state`, `generation_jobs`, `generation_runs`, `safety_verdicts`, `reports` | as in §12 | |

Derived views: `profile_stats` (quests done, XP, spin-offs inspired = count of published quests whose `parent_quest_id` belongs to the user's quests), `quest_social` (followees who completed a quest, for "people you follow did this").

### 10.2 Key triggers / functions
- `on_follow_insert` → `notifications(new_follower)` for the followed user.
- `on_quest_published` (spin-off) → increment the parent's `spinoff_count`, notify the parent's author.
- `on_log_insert` → update `avg_rating` / `log_count`, notify the quest author.
- `enforce_photo_limit` (6), `enforce_spinoff_change` (≥ 1 changed step), `assign_serial_no`.
- RPC `quests_in_bbox(min_lng, min_lat, max_lng, max_lat)` for Explore; `search_quests(q)` (FTS + vector hybrid); `search_people(q)`.

### 10.3 Row Level Security (public accounts)
- `profiles`: any signed-in user can read `id, username, display_name, avatar_path, bio` (needed for search and Find people). Only the owner can update.
- `quests` + `quest_photos`: everyone signed in reads `status='published'`; the author reads their own drafts/in_review; inserts go through FastAPI publish (service role) so safety always runs.
- `user_quests`: the owner reads/writes. **Followers** read rows with `status='completed'` (for the Done tab and "people you follow did this"): `exists (select 1 from follows where follower_id = auth.uid() and followee_id = user_quests.user_id)`.
- `logs`, `log_photos`, `log_replies`: readable by everyone signed in when `show_on_quest = true`; the author can always read; insert as self only.

- `follows`: everyone signed in can read; a user inserts only rows where they are the follower; either side can delete (unfollow / remove follower).
- `notifications`, `preferences`, `notification_prefs`, `events`: owner only.

### 10.4 FastAPI endpoints (ML side)
| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/feed?cursor&time&price&dist&who&lat&lng` | Two-tower + LinUCB + MMR ranked quests with `rec_id`, reasons |
| GET | `/v1/explain/{rec_id}?quest_id` | Why-this reasons |
| POST | `/v1/events` | Batched events; updates `bandit_state` |
| POST | `/v1/onboarding` | Preferences + calibration → `user_vector` |
| POST | `/v1/safety/check` | Live safety chip |
| POST | `/v1/quests/publish` | Validate, safety, quality judge (`quality_score`), embed, item vector, insert (handles spin-offs) |
| GET | `/v1/fresh` | "Fresh this week" for S28 |
| POST | `/internal/generation/enqueue` | Cron + admin "Run now" |
| GET | `/health`, `/metrics` | Ops |

---

## 11. Component architecture and repo layout

### 11.1 Components (one-to-one with the mockup)
| Component | Mockup source | Notes |
|---|---|---|
| `QuestTicket` | `Ticket.dc.html` | §4.5 spec; props mirror the mockup's `q` object (`no, title, hook, min, xp, cost, group, place, dist, anywhere, rating, by, ai, isNew, spin, coverUrl`) |
| `TabBar` | `TabBar.dc.html` | Custom `tabBar` for Expo Router Tabs |
| `PhotoCarousel` | `Carousel.dc.html` | `FlatList` horizontal, `pagingEnabled`, square items |
| `PhotoPicker` | Post/PostSpinoff photo grid | Cover selection, ≤ 6 |
| `FilterChip` + `FilterSheet` | Feed | Multi-select |
| `WhereBlock` | Detail "Where" | Pin line + map preview, or Anywhere note |
| `SpinoffBox`, `SpinoffRow` | Detail | |
| `LogCard`, `LogThread`, `ReplyComposer` | Detail, Reviews | |
| `SocialProofRow` | Detail | Overlapping avatars |
| `PersonRow` + `FollowButton` (Follow/Following/Follow back) | Search, Followers, Notifications | |
| `Segmented`, `ChipGroup`, `StarRating`, `Toast`, `Sheet`, `EmptyState`, `ProgressSegments` | many | |

### 11.2 Repo (GitHub monorepo)
```
sidequest/
├── README.md  SETUP.md  ATTRIBUTION.md  requirements.txt  .env.example
├── design/mockup/            # exported Claude Design files (visual source of truth)
├── apps/mobile/              # Expo SDK 58 app (Expo Router)
│   ├── app/(auth)/  app/(onboarding)/  app/(tabs)/feed|explore|passport
│   ├── app/quest/[id]/index|complete|logs|report|spinoffs  app/post.tsx  app/search.tsx  app/people.tsx  app/u/[username].tsx
│   ├── app/notifications.tsx  app/settings/  app/how-it-works.tsx  app/admin.tsx (web only)
│   ├── components/  lib/(supabase.ts, api.ts, queries/, theme.ts)  assets/fonts
├── supabase/                 # supabase CLI project
│   ├── migrations/*.sql      # tables, RLS, triggers, RPCs, buckets
│   └── seed.sql              # mock content from the mockup + catalog import
├── services/api/             # FastAPI (routers, core/, services/, jobs/)
├── ml/                       # §12 (data, training, eval, generation)
├── docs/                     # ITERATIONS.md, DESIGN_DECISIONS.md, DATASET.md, results/, figures/
└── .github/workflows/ci.yml
```

---

## 12. Machine learning system specification (course core)

### 12.1 Datasets

**D1 · Durham Place & Quest Catalog (original dataset, the 10-pt item)**
- *Collection:* the Overpass API (amenity, leisure, tourism, historic, shop=books/second_hand, artwork, viewpoints) within the Durham city bbox; City of Durham Open Data (parks, trails, public art); Duke public events feeds (time-bound → `expires_at`); about 100 manual "local favorite" entries.
- *Processing:* dedup (name similarity + 50 m radius), geocoding to lat/lng, mapping to a **12-category Sidequest taxonomy** (matches the onboarding interests; mapping table in `DATASET.md`).
- *Quest construction:* for each place, an LLM drafts 1–2 quest candidates in the schema (§10.2), followed by **human review and labeling**. Target: **≥ 800 published catalog quests**; **≥ 600 hand-labeled** for category, cost, time, effort, setting, group, and **safety (safe/caution/unsafe)**.
- *Safety set:* the 199 labeled catalog quests + **655 adversarial unsafe/caution/hard-negative examples** (trespassing, dangerous heights/water, alcohol-centric for minors, harassment, private property, illegal acts) generated by Claude (Haiku 5.5 default prompt + Sonnet 5.5 subtle prompt). The generated items are labeled by Claude Sonnet 5.5, blind, with the human labeling rubric; the author labeled 35 blind (19-item spot check: κ = 0.68 on final labels) and author labels replace AI labels. 854 total, label-balanced via class weights. (Owner decision 2026-12-07: AI labels instead of ~300 hand-written examples, with a partial author spot check.)
- *Labeling:* a Streamlit labeling tool + written guidelines; double-label 100 items to report inter-annotator agreement (Cohen's κ; get a friend to label the second pass).
- *Docs:* methodology, counts, label distributions, licenses → `docs/DATASET.md`.

**D2 · Yelp Open Dataset (real interaction proxy)**
- Filter businesses to activity-like categories (Arts & Entertainment, Active Life, Local Flavor, Nightlife, Food subsets such as cafés, desserts, food trucks) and map them to the Sidequest taxonomy.
- Implicit feedback: rating ≥ 4 = positive. Users with ≥ 5 positives; items with ≥ 10 interactions.
- **Splits:** per-user chronological **70/15/15** (train/val/test by interaction time) for warm-start evaluation, plus a held-out **10% of users** entirely for cold-start evaluation. Document the ratios in the README.
- Item text: `name + categories + attributes summary` (no review text needed). User features: category distribution, price distribution, and a mean of history item embeddings, which mirrors the features available from Sidequest onboarding.

**D3 · Simulated personas (Durham-side evaluation)**
- 200 personas = 40 derived from Yelp user clusters (k-means on user features) × attribute variation, plus 10 hand-written Duke-student archetypes. Each persona has interests, constraints, and a short bio.
- An **LLM user simulator** (a fixed prompt and temperature, with the model pinned in config) sees a quest card and returns `{action: accept|save|skip, rating_if_completed}` with a rationale.
- *Validity check:* agreement of the simulator with 50 human judgments (the owner + friends rate the same persona–quest pairs). Report the agreement rate, which supports a limitations discussion.

**D4 · Generator SFT set**
- From D1 published quests: build instruction examples `(target place facts — or no place for Anywhere quests —, neighbor places[k=4], existing quests near it and similar city-wide, style examples) → new quest JSON`. To simulate "what exists today", for each target quest the *other* quests at the same place are given as existing context, and the target is the held-out output. Hand-spot-check 10%.
- ~1,500 examples (augmented by shuffling the context order and subsampling existing quests), split 80/10/10 **by place** so no test place is seen in training.

### 12.2 Recommender

**Baselines** (`models/baselines.py`): Random; Popularity (by positive count); Content-only (cosine similarity between the user's mean history embedding and the item text embedding).

**Two-tower model** (`models/two_tower.py`, custom PyTorch; designed by the owner)
- *Item tower:* `[text_emb(384, frozen) ‖ category_emb(12→16) ‖ cost(4→4) ‖ setting(3→4) ‖ group(4→4) ‖ minutes_bucket(6→4) ‖ effort(3→4)] → Linear(420,256) → LayerNorm → GELU → Dropout(0.2) → Linear(256,d) → L2-normalize`, d = 32 after E3 (was planned as 64).
- *User tower:* `[interest/category distribution(12) ‖ budget dist(4) ‖ mobility(4) ‖ group(4) ‖ time(4) ‖ mean history item text_emb(384) ‖ mean history item_vector(d, stop-grad)] → MLP(…→256→d) with LayerNorm + Dropout → L2-normalize`.
- *Loss:* in-batch sampled softmax with temperature τ (learned or tuned) + logQ popularity correction. Ablation alternative: BPR with 1 sampled negative.
- *Training:* AdamW (weight decay 1e-4), cosine LR schedule with 5% warm-up, batch 1024, early stopping on val Recall@20 (patience 3), gradient clipping at 1.0, mixed precision on GPU. Log curves to W&B.
- *Tuning:* a grid of ≥ 6 configs over {embedding dim 32/64/128} × {τ 0.05/0.1} × {dropout 0.1/0.3}, plus an optimizer comparison (AdamW vs Adam vs SGD+momentum) as a secondary table.
- *Serving:* item_vectors are precomputed and stored in `quests.item_vector`; user_vector is computed on the fly from preferences + history (< 5 ms); top-200 retrieval via pgvector inner product, filtered by the hard filters.

**Contextual re-ranker: LinUCB** (`bandit/linucb.py`)
- Context per (user, quest), d = 18: `[two-tower score, quality q̃ (below), category one-hot collapsed to 8 groups, cost, effort, est_minutes norm, distance norm, hour-of-day sin/cos, is_weekend, crowd]`.
- **Crowd feature** (added after E4, see ITERATIONS.md #1): `crowd = clip((r − g)/g, −1, 1)` with `r = (accepts + 20g)/(impressions + 20)` per quest over all users and `g` the global accept rate, from `quest_events` (computed by the API, cached). A new user's θ starts at `e_tt + 0.5·e_crowd` so they get the crowd signal before any feedback; it stays learnable per user.
- Reward: complete = 1.0 (+0.1 × (rating − 3)); accept/save = 0.6; dismiss = 0; impression with no action after ≥ 3 sessions = 0. Per-user `A, b` update on each event; the exploration α is tuned in simulation.
- Final ordering: `UCB(x) + β·q̃` over the top-200 candidates (β tuned in E4, default 0.3), then **diversity post-processing** (MMR, λ = 0.3; at most 2 consecutive quests from the same category or place; Anywhere quests interleaved at most 3 per 10).
- Explanations (S12): the top positive contributions `θ_i · x_i` mapped to templates, plus interest overlap and the nearest completed quest by item_vector. This makes ranking reasons faithful, not decorative.

**Quality prior (owner decision, 2026-11-29).** Better quests should surface earlier for everyone, and people's
ratings should count more than the model's opinion.
- `quests.quality_score`: a judge model's 1–5 score of how much someone would want to go do the quest (same rubric as
  `draft_quests judge`: 5 = would text a friend, 1 = gimmick or ungrounded). Set for catalog quests at export (Sonnet 5.5), and by
  `/v1/quests/publish` (Claude Haiku 5.5, owner decision 2026-12-07) and the generation worker for user and AI quests. It is the starting point for a quest with no ratings.
- `quests.quality_blend` (generated column): `(3 × quality_score + n × avg_rating) / (3 + n)`, with n = `log_count`
  and a neutral 3.5 when unscored. The judge counts as 3 ratings, so people outweigh it from the 4th rating on
  (judge share: 100% at n = 0, 50% at 3, 25% at 9, 10% at 27).
- Ranking uses `q̃ = (quality_blend − 3) / 2 ∈ [−1, 1]` twice: as a LinUCB context feature (the bandit learns how much
  each user cares) and as the fixed `β·q̃` term in the final score, so quality lifts quests even for brand-new users
  with no bandit history. The fallback feed (ML service down, §9.7) orders published quests by `quality_blend`.
- Explanations (S12) may cite it only when ratings drive it ("rated 4.8 by 22 people"), never the judge score.

**Durham transfer:** the trained towers apply to Durham quests via the shared feature space. *Optional adaptation:* fine-tune the last layers on simulated persona interactions (logged as an experiment and in ITERATIONS.md).

### 12.3 Safety system (`services/safety` + `models/safety_classifier.py`)
1. **Rules layer:** a regex/keyword blocklist (trespass, "climb onto", weapons, drugs, "drink until", etc.) plus structural checks (no private residences, no addresses absent from the catalog for AI quests, est_minutes in range).
2. **Classifier:** fine-tune `deberta-v3-small` (or `distilroberta-base`) for 3-class {safe, caution, unsafe} on the D1 safety set; class-weighted CE; threshold tuned for **unsafe recall ≥ 0.95** on validation.
3. **Generator constraint layer:** a system prompt with explicit safety rules, used both in the SFT data and at inference (the fallback model too).
4. **LLM judge** (only for `caution`): the Claude API with a rubric decides publish vs review. User posts flagged `caution` always go to **in_review**.
- Decision: `unsafe` from any layer → block. `caution` → review (user posts) or drop (AI candidates). Otherwise publish.
- **Evidence:** on a held-out set of 300 (incl. red-team prompts), report the unsafe pass-through rate for {none, rules, rules+classifier, rules+classifier+prompt, all} plus false-block rates.

### 12.4 Automatic grounded generator (background job)
**Triggers** (all enqueue `{place_id, reason}` jobs; a job is idempotent per place + generator version):
1. **New place in the catalog:** a weekly scheduled refresh re-runs the D1 scrapers and diffs `source_ref`s. Each new place enqueues `reason=new_place`.
2. **New place from a user post:** when a published user quest references a location not in the catalog, the place is created and enqueued (`reason=user_new_place`) once that post is live.
3. **Gap-fill:** a weekly job computes supply vs demand per (1 km grid cell × category) cell (Anywhere quests form their own cell per category), where supply = live quests and demand = impressions + saves from the event log (or simulated sessions pre-launch). The 5 most under-supplied cells enqueue their least-covered places (`reason=gap_fill`).

**Per-job pipeline:**
- **Context retrieval** (`retrieval/hybrid.py` `retrieve_neighbors`), with the target place as the query:
  - (a) **neighbor places** for multi-stop quests: geo filter (600 m radius) → dense MiniLM similarity (pgvector) → top 4. *Changed after E5 (owner decision, 2026-12-07; ITERATIONS.md #2):* the originally planned BM25 + dense → RRF (k = 60) → cross-encoder rerank scored lower than dense alone, so it remains only as an E5 comparison.
  - (b) **existing quests**, user-posted and previously generated alike: all quests at or near the place, plus the top-8 most similar quests city-wide by embedding. These are passed as "already exists, don't repeat" context, and the 2 highest-rated user quests among them are used as **style examples**. This is how generation is conditioned on "what quests exist today".
- **Embedding model selection** (`retrieval/embedder_eval.py`): compare `all-MiniLM-L6-v2`, `bge-small-en-v1.5`, and `e5-small-v2` on a **150-query retrieval eval set** (query = a target place; relevant = neighbor places and existing quests a labeler marked as appropriate context). Metrics: Recall@5, nDCG@5, MRR. The winner is used everywhere (quests, places, search, novelty). **Result:** `all-MiniLM-L6-v2` (nDCG@5 0.556 vs e5-small 0.535, bge-small 0.528; `docs/results/e5_retrieval.json`).
- **Generator model:** a small open instruct LM (default **Qwen2.5-1.5B-Instruct**; check at build time for a better ≤ 3B instruct model) with **LoRA SFT** on D4 (r = 16, α = 32, dropout 0.05, target q/k/v/o proj; 3 epochs; lr 2e-4 cosine). Output is constrained to the JSON schema (guided decoding with `outlines` or post-hoc validate + 1 repair retry). Sampling: temperature 0.8, top-p 0.9, **4 candidates per place**. Because there's no user waiting, jobs run as **batched inference** on Modal (one container processes the whole queue), which is cheaper and avoids cold-start pain.
- **Checks, in order:** schema → **grounding** (every named place ∈ retrieved set) → **safety** (§12.3) → **novelty** (max cosine to any existing quest < 0.85, and < 0.80 to quests at the same place) → MMR among survivors → keep **≤ 2 per place**. Candidates that fail are logged with the failing check (feeds the S28 How it works run stats and error analysis).
- **Publish:** `source=ai`, `status=published`, quality judge score, embedding + item_vector computed → immediately rankable. Per-run cap: 40 published quests. The feed caps AI quests at 4 per 10 (§5 S10).
- **Feedback loop:** auto-retired AI quests (low ratings or high dismiss rate) and failed candidates become **negative examples**; top-rated AI and user quests become new positives in the next D4 round. Each retrain is logged in `ITERATIONS.md` with before/after E6 metrics.
- **Comparison set** (also the design-decision evidence): (i) base model zero-shot, (ii) base + 3 prompt designs (zero-shot, few-shot, few-shot + CoT plan), (iii) LoRA-SFT, (iv) Claude API few-shot. Metrics: JSON validity, **grounding accuracy**, safety pass rate, **novelty pass rate** vs existing quests, human quality (1–5 on 60 samples, blind), diversity (distinct-2 + mean pairwise embedding distance), throughput (quests/min), cost per published quest.
- **Fallback policy:** if Modal is unavailable, the job retries 3× with backoff, then runs the Claude API with the same retrieval, prompt, and schema. Logged as `fallback_total`.
- **Ops:** the queue is a Postgres table (`generation_jobs`, polled with `SELECT … FOR UPDATE SKIP LOCKED`); schedules run as Render cron jobs; the admin "Run now" button (S30) enqueues jobs directly.

### 12.5 Multi-stage pipeline (what the "pipeline" rubric item points at)
`catalog diff / user-post / gap-fill trigger → retriever (geo + dense MiniLM neighbors, existing quests) → generator (LoRA LM) → schema + grounding validator → safety (rules → classifier → judge) → embedding model → novelty filter vs existing quests → item tower → candidate pool → two-tower + LinUCB ranking in the feed → engagement → auto-retirement + next SFT round`. Published AI quests become recommendable immediately. AI quests are also written for **Anywhere** (no place) when a category is under-supplied; those skip place retrieval and use existing Anywhere quests as context (their item_vector is computed on publish).

### 12.6 Evaluation plan (all results → `docs/results/`, surfaced in README + S28 How it works)

| Experiment | Data | Compares | Metrics | Rubric use |
|---|---|---|---|---|
| E1 Recommender comparison | D2 test (warm) + cold-start users | Random, Popularity, Content-only, Two-tower, Two-tower + LinUCB (offline replay) | Recall@10/20, NDCG@10, MRR, catalog coverage, novelty | Approach comparison; 3+ metrics; baseline |
| E2 Ablation | D2 | (A) item tower **with vs without** text embeddings; (B) **sampled-softmax vs BPR** loss; 2×2 grid | NDCG@10, Recall@20 | Ablation (2 methodological choices) |
| E3 Hyperparameter + optimizer | D2 val | ≥ 6 configs; AdamW/Adam/SGD | val Recall@20 | Tuning (backup) |
| E4 Simulation | D3 on the Durham catalog | Popularity vs two-tower vs two-tower+LinUCB over 20 simulated sessions/persona; α sweep | Cumulative reward, regret vs oracle, acceptance rate, category coverage | Simulation-based evaluation |
| E5 Retrieval / embedder selection | 150 target-place queries | 3 embedding models; dense vs BM25 vs hybrid vs hybrid+rerank | Recall@5, nDCG@5, MRR | RAG custom retrieval |
| E6 Generator comparison | D4 test + 60 human-rated | 6 conditions (§12.4) | validity, grounding, safety pass, novelty pass, quality, diversity, throughput | Fine-tune + LoRA + design decision |
| E7 Safety ablation | 300 held-out + red team | layer combinations | unsafe pass-through, false-block, unsafe recall/F1 | Guardrails |
| E8 Error analysis | E1/E4/E6 failures | segment by user history length, category, distance band (close / far / anywhere), cost; failure taxonomy for generator | segment metrics + 12 annotated failure examples with figures | Error analysis |
| E9 Latency | prod + bench | feed cached/uncached; generation job LoRA vs fallback | p50/p95 ms, quests/min | Production evidence; inference time |

**ITERATIONS.md** must log ≥ 2 eval-driven improvement cycles. Likely candidates: (1) adding the logQ correction fixed popularity bias found in E8; (2) adding the rerank stage raised grounding accuracy in E6; (3) safety threshold retuning after red-team misses.

---

## 13. Course deliverables (Following Directions and Cohesion)

| Deliverable | Content requirements |
|---|---|
| README.md | **What it Does** (one paragraph) · **Quick Start** (web export URL + a demo account + local run in ≤ 5 commands) · **Video Links** (demo + technical walkthrough) · **Evaluation** (tables from E1, E2, E4, E6, E7 + key figures) · single unified goal statement at the top · links to papers (§13.1) · (Individual Contributions only if partnered) |
| SETUP.md | Prereqs (Node ≥ 22.13, Python 3.11, Supabase CLI, Expo Go SDK 58), env vars, `supabase start` / `supabase db push`, data download/scrape, train/eval scripts, `npx expo start`, API run, Modal deploy, artifact download |
| ATTRIBUTION.md | Datasets (OSM ODbL, City of Durham, Yelp academic license, Duke events), pretrained models, libraries, and a **substantive AI-tool account**: what Claude Code generated, what the owner modified, what had to be debugged or reworked (keep a running log during the build) |
| requirements.txt | Pinned, verified in a fresh venv |
| Demo video | Length per the course page; **no code**; non-specialist; story: Maya's free Saturday → feed (tickets, filters) → why-this → does the trail quest → logs it with photos → stamp → makes her own spin-off → a week later new AI quests appear around a studio that just opened → How it works shows a dangerous idea the safety system filtered out |
| Technical walkthrough | Length per the course page; code structure, the two-tower architecture **and how in-batch softmax works**, the RAG pipeline, LoRA mechanics, the safety layers, how components connect, key results |
| Self-assessment | Course template from Canvas; ≤ 15 ML items with file/line evidence (§17); reflection included |

### 13.1 Research grounding (for the "real-world problem tied to papers" Cohesion item)
Cite and connect, in the README and walkthrough:
- Two-tower retrieval / sampling-bias correction: Covington et al., *Deep Neural Networks for YouTube Recommendations* (RecSys 2016); Yi et al., *Sampling-Bias-Corrected Neural Modeling for Large Corpus Item Recommendations* (RecSys 2019).
- Contextual bandits: Li et al., *A Contextual-Bandit Approach to Personalized News Article Recommendation* (WWW 2010), including its offline replay evaluation.
- RAG: Lewis et al., *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks* (NeurIPS 2020); hybrid search with RRF (Cormack et al., SIGIR 2009).
- LoRA: Hu et al., *LoRA: Low-Rank Adaptation of Large Language Models* (ICLR 2022).
- LLM-simulated users for recommender evaluation: cite one recent RecSys/SIGIR paper on LLM-based user simulation (verify the citation during the build).

---

---

## 14. Implementation roadmap (ML first; about 2.5 weeks)

### Phase 0: Accounts and setup (owner, about 1 hour; see §14.0)
**Done when:** the repo exists on GitHub, the Supabase project exists, `.env` files are filled in, and Expo Go SDK 58 opens a blank app on the phone.

### Phase 1: Data foundation (days 1–4)
- Supabase migrations for all §10 tables, RLS, triggers, buckets.
- Scrapers for places (OSM, Durham open data, Duke events), LLM-drafted catalog quests, a Streamlit labeling tool, ≥ 600 labeled quests + the safety set, Yelp loader + splits, `DATASET.md`.
- **Done when:** `supabase db reset` seeds the catalog plus all mockup mock content (users Maya/Dee/Jordan/Priya…, the quests shown in the mockup, logs, spin-offs).

### Phase 2: Recommender (days 4–8)
Baselines, two-tower training (curves, tuning), E1–E4, LinUCB + simulator. **Done when:** `docs/results/e1–e4` exist.

### Phase 3: Generator + safety (days 7–11)
Hybrid retrieval, E5, LoRA SFT, grounding/novelty checks, safety classifier, E6–E7, Modal batch runner. **Done when:** 30 held-out places → ≤ 2 safe, novel quests each.

### Phase 4: FastAPI + worker (days 10–13)
§10.4 endpoints, JWT auth, Redis cache + limits, Sentry, cron jobs. **Done when:** pytest passes and the feed p95 targets are met.

### Phase 5: App foundation (days 12–14)
Expo SDK 58 project, theme tokens, fonts, `QuestTicket`, `TabBar`, `PhotoCarousel`, sheets. **Done when:** a `/dev/components` screen renders the components side by side with screenshots of `design/mockup` and they match.

### Phase 6: Screens (days 13–17)
Build every §5 screen in §3 order. Wire Supabase queries and FastAPI calls, with optimistic actions. **Done when:** each screen matches its mockup file (side-by-side screenshot review) and §15 journeys pass on the phone in Expo Go.

### Phase 7: Polish + web export (days 17–18)
Animations, haptics, empty/error states, offline queue, `expo export -p web` on Vercel, admin page.

### Phase 8: Evaluation + course deliverables (days 18–20)
E8–E9, ITERATIONS.md, README/SETUP/ATTRIBUTION, videos, self-assessment.

### 14.0 What the owner must set up (Claude Code cannot do these alone)
| Service | What you do | What Claude Code does after |
|---|---|---|
| GitHub | Create an account (have one); run `gh auth login` on your machine | `gh repo create sidequest --private`, commits, pushes, CI |
| Supabase | Create **your own organization** (not Wrapt's) + project; copy the Project URL, anon key, service-role key, DB password. Or connect the Supabase MCP connector / `supabase login` | Migrations, RLS, buckets, seed data, enabling `vector` and `postgis`, auth settings via CLI/MCP |
| Email (Resend) | Later, for password reset: create an account, verify a sending domain, create an SMTP key | Wire SMTP into Supabase Auth |
| Expo | Install Expo Go (SDK 58) on your phone; Node ≥ 22.13 on your laptop; optionally an Expo account | `npx create-expo-app`, everything in `apps/mobile` |
| Render | Create an account, connect the GitHub repo | `render.yaml` for API + cron worker |
| Modal | Create an account (free credits); `modal token new` | Generator deploy script |
| Anthropic API | Create an API key (fallback generator + LLM judge + simulator) | Uses it from env |
| Upstash, Sentry | Free accounts; copy keys | Integration |
| Vercel | Account linked to GitHub | Web export deploy |
| Data / GPU | Accept the Yelp Open Dataset terms and download it; Colab/DCC access | Loaders, training scripts |

Secrets go in `.env` files (never committed); `.env.example` lists every variable.

---

## 15. Testing and QA

### 15.1 Journeys (Detox or Maestro on device; Playwright on the web export)
| ID | Journey | Must pass |
|---|---|---|
| J1 | New user: email + password → username → onboarding → feed; sign out → sign back in | Feed shows tickets; back doesn't reach onboarding |
| J2 | Ticket → detail → Start → Passport Active → Mark complete opens S13 directly → ✕ returns to S11 → complete → stamp → Done +1 | Exact routing |
| J3 | Filters: pick Free + Close by + Solo → list filters; "Clear all" | Server honors the filters |
| J4 | Make your own spin-off: change a step, add 2 photos, pick a cover → publish | Ticket stub shows the cover; original lists the spin-off; author notified |
| J5 | Post Anywhere quest | No map on its page; Anywhere line on the ticket; appears in Explore "Anywhere" |
| J6 | Logs: open "See all", reply to a log | Reply appears in the thread; newest first only |
| J7 | Public accounts: user B follows A (instant) → A gets a new-follower notification → B sees A's Done tab; a log A hid from the quest page stays hidden from B | RLS |
| J8 | Search people → Follow → Following; Find people search filters live | |
| J9 | Explore long-press → Post prefilled | |

### 15.2 Visual parity
For each `design/mockup/<Screen>.dc.html`, take a 390×844 screenshot of the app screen and the mockup and compare: colors (token exact), type styles, spacing within ±2 px, the same copy, the same element order. A mismatch is a bug.

### 15.3 Backend, ML, data
- RLS tests (pgTAP or supabase-js with two test users): completed quests are readable by everyone, hidden logs only by their author, users can only create follows as themselves; users can't insert quests directly; photo limit and spin-off triggers fire.
- API pytest (auth, limits, cache invalidation, safety fail-closed). ML unit tests (shapes, loss decreases, metric correctness, no leakage, train/serve feature parity). Generator contract (schema-valid, grounded, novel, idempotent).

### 15.4 AI attribution
Every generated file/function carries `// AI-assisted: Claude Code; reviewed/modified by Phey` (adjust to the real extent). CI greps for missing headers. ATTRIBUTION.md keeps a running log.

### 15.5 Devices / performance / accessibility
iPhone + Android in Expo Go, plus web at 390 and 1280 widths. Feed scrolls at 60 fps (FlashList if needed), images are cached (`expo-image`). Screen reader passes J2. Text at 200%.

---

## 16. Acceptance criteria
| Feature | Done when |
|---|---|
| Ticket | Pixel-matches `Ticket.dc.html` in all variants: photo / no photo, AI, New, Spin-off, Anywhere |
| Feed | Icon chips, multi-select sheets, search bar, continue banner (yellow play icon), personalized order, FAB |
| Detail | Section order exactly as in §5 S11; max 3 spin-offs/logs + "See all"; ⋯ menu works; no "How this quest was made" box |
| Spin-offs | Parent link, ≥ 1 changed step, credit counted and notified |
| Logs | Photos ≤ 6, replies, newest first only |
| Privacy | All accounts public; instant follow; Done visible to everyone; hidden logs stay hidden; no privacy section in Settings |
| Auth | Email + password sign-up/sign-in (no confirmation email) + unique username |
| Photos | ≤ 6 per quest/log; cover drives the ticket stub; purple stub when there are none |
| ML | §12 results files exist; §17 claims each have an evidence path |
| Deploy | Runs in Expo Go SDK 58; web export live on Vercel |

---

## 17. Rubric claim map (submit in the self-assessment)

**ML category: claim these 15 (≈ 112 pts claimed vs the 73 cap; ~39 pts of buffer for any denied claims)**

| # | Rubric item | Pts | Evidence (paths are targets for the build) |
|---|---|---|---|
| 1 | Original dataset through substantial engineering | 10 | `ml/src/sidequest_ml/data/`, `labeling/`, `docs/DATASET.md` |
| 2 | Solo project ⚠A1 | 10 | — |
| 3 | Deployed model as functional web app | 10 | Expo web export on Vercel + Expo Go app, `apps/mobile` |
| 4 | Production-grade deployment (≥ 2 considerations) | 10 | §9.7 table, `core/ratelimit.py`, `core/cache.py`, Sentry, `docs/results/production.md` |
| 5 | RAG with a custom retrieval pipeline (embedder selection with comparison; hybrid search + reranking evaluated and rejected by E5) | 10 | `retrieval/`, E5 results |
| 6 | Simulation-based evaluation | 7 | `simulation/`, E4 |
| 7 | Fine-tuned transformer LM | 7 | `training/sft_generator.py`, E6 |
| 8 | Guardrails with ≥ 2 techniques + impact | 7 | `services/safety`, `models/safety_classifier.py`, E7 |
| 9 | Multi-stage ML pipeline | 7 | §12.5, `services/api/app/jobs/generation_worker.py`, `ml/src/sidequest_ml/generation/` |
| 10 | Quantitative comparison of approaches (controlled) | 7 | `eval/compare.py`, E1 |
| 11 | Ablation of ≥ 2 design choices | 7 | `eval/ablation.py`, E2 |
| 12 | Error analysis with visualization | 7 | `notebooks/07_error_analysis.ipynb`, E8 |
| 13 | Custom neural architecture (PyTorch) | 5 | `models/two_tower.py` |
| 14 | ≥ 2 documented eval-driven iterations | 5 | `docs/ITERATIONS.md` |
| 15 | PEFT (LoRA), stacked on #7 | 3 | LoRA config + adapters |

**Backups** (substitute if a claim looks weak at submission time): contextual bandit / online personalization 7 (strong only if real users interact; ⚠A2) · hyperparameter tuning 5 · regularization (dropout + weight decay + early stopping) 5 · interpretable explanations 7 (S12 faithful attributions) · SFT on instruction data +3 · design decision LoRA vs API 3 · ATTRIBUTION AI account 3 · train/val/test split 3 · training curves 3 · baseline 3 · LR schedule 3 · GPU 3 · LayerNorm 3 · ≥ 3 metrics 3 · inference latency 3 · prompt engineering with 3 designs 3.

**Overlap guards (one piece of work, one item):** E1 ≠ E2 (model families vs within-model components). E4 simulation is claimed once; the bandit is not separately claimed unless real-user evidence exists. The safety classifier fine-tune counts only as evidence for #8, not as a second "fine-tuned LM" item. Embeddings are claimed only via #5 (no standalone sentence-embeddings item).

**Following Directions (15 cap; 17 available solo):** self-assessment 3 · reflection 3 · demo video 2 · walkthrough 2 · SETUP 1 · ATTRIBUTION 1 · requirements 1 · README What it Does 1 · Quick Start 1 · Video Links 1 · Evaluation 1.

**Cohesion (15 cap; 21 available):** unified goal 3 · demo explains why it matters 3 · real problem tied to papers (§13.1) 3 · walkthrough shows synergy 2 · problem→approach→solution→evaluation 2 · justified design choices (DESIGN_DECISIONS.md) 2 · metrics measure objectives 2 · no superfluous components 2 · clean codebase 2.

**Projected total: 73 + 15 + 15 = 103.**
