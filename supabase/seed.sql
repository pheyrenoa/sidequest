-- AI-assisted: Claude Code; reviewed/modified by Phey.
-- Mock content from the design mockup (design/mockup/*.dc.html renderVals), loaded by `supabase db reset`
-- before the generated catalog (seed/10_catalog.sql). Local development and demos only.
--
-- Users sign in with the email OTP flow; locally the code appears in Inbucket (http://127.0.0.1:54324).
-- Demo account: maya_explores@example.com. Admin: phey.admin@example.com.
-- Times are relative to now() so "New" badges, "this week" and "2 days ago" stay true whenever you reset.
-- Photos point at seed/<scene>.png, uploaded from seed/scenes by config.toml ([storage.buckets.*]).

begin;

create schema seed_util;

-- ---------------------------------------------------------------- helpers (dropped at the end)
create function seed_util.uid(n int) returns uuid language sql immutable as
$$ select ('00000000-0000-4000-a000-' || lpad(n::text, 12, '0'))::uuid $$;
-- Quest ids embed the ticket number: No.0388 → 10000000-0000-4000-a000-000000000388.
create function seed_util.q(p_serial int) returns uuid language sql immutable as
$$ select ('10000000-0000-4000-a000-' || lpad(p_serial::text, 12, '0'))::uuid $$;
create function seed_util.u(name text) returns uuid language sql stable as
$$ select id from public.profiles where username = name::extensions.citext $$;
create function seed_util.place(slug text) returns uuid language sql stable as
$$ select id from public.places where source_ref = 'manual:' || slug $$;
create function seed_util.ago(days numeric) returns timestamptz language sql stable as
$$ select now() - make_interval(secs => days * 86400) $$;

create function seed_util.add_user(n int, uname text, display text, bio text, days_ago int, admin boolean default false)
returns void language plpgsql as $$
declare v_id uuid := seed_util.uid(n); v_email text := replace(uname, '.', '_') || '@example.com';
begin
  if admin then v_email := 'phey.admin@example.com'; end if;
  insert into auth.users (instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
    confirmation_token, email_change, email_change_token_new, recovery_token)
  values ('00000000-0000-0000-0000-000000000000', v_id, 'authenticated', 'authenticated', v_email, '', now(),
    '{"provider":"email","providers":["email"]}', jsonb_build_object('display_name', display),
    seed_util.ago(days_ago), now(), '', '', '', '');
  insert into auth.identities (provider_id, user_id, identity_data, provider, last_sign_in_at, created_at, updated_at)
  values (v_id::text, v_id, jsonb_build_object('sub', v_id::text, 'email', v_email, 'email_verified', true), 'email',
    now(), seed_util.ago(days_ago), now());
  insert into public.profiles (id, username, display_name, bio, is_admin, created_at)
  values (v_id, uname, display, bio, admin, seed_util.ago(days_ago));
  insert into public.notification_prefs (user_id) values (v_id);
end $$;

-- A quest log that also marks the quest completed for that user (so "people you follow did this",
-- profile Done tabs and XP agree with the logs).
create function seed_util.log(p_serial int, uname text, stars int, p_body text, days_ago numeric, shown boolean default true)
returns uuid language plpgsql as $$
declare lid uuid; who uuid := seed_util.u(uname); v_at timestamptz := seed_util.ago(days_ago);
begin
  insert into public.logs (quest_id, user_id, rating, body, show_on_quest, created_at)
  values (seed_util.q(p_serial), who, stars, p_body, shown, v_at) returning id into lid;
  insert into public.user_quests (user_id, quest_id, status, started_at, completed_at, times_completed)
  values (who, seed_util.q(p_serial), 'completed', v_at - interval '2 hours', v_at, 1)
  on conflict (user_id, quest_id) do update
    set status = 'completed', completed_at = greatest(public.user_quests.completed_at, excluded.completed_at),
        times_completed = public.user_quests.times_completed + 1;
  return lid;
end $$;

-- Pad a quest's logs to the count and average the mockup shows (e.g. "Quest logs · 22", ★ 4.6).
-- Filler logs are older than `min_days` so the hand-written ones stay on top (newest first).
create function seed_util.fill_logs(p_serial int, n int, target numeric, min_days int, max_days int)
returns void language plpgsql as $$
declare qid uuid := seed_util.q(p_serial); have int; have_sum int; need int; need_sum int; base int; rem int;
        pool uuid[]; bodies text[]; i int; author uuid;
begin
  select count(*), coalesce(sum(rating), 0) into have, have_sum from public.logs where quest_id = qid;
  need := n - have;
  if need <= 0 then return; end if;
  need_sum := round(target * n) - have_sum;
  base := floor(need_sum::numeric / need); rem := need_sum - base * need;
  if base >= 5 then base := 5; rem := 0; elsif base < 1 then base := 1; rem := 0; end if;
  select author_id into author from public.quests where id = qid;
  pool := array(select id from public.profiles
                where id is distinct from author and username not in ('maya_explores', 'phey.admin') order by username);
  bodies := array['Loved it. Would do it again with friends.', 'Easy, fun way to spend an hour.',
                  'Took longer than I expected, in a good way.', 'Perfect for a Saturday.',
                  'Did it with my roommate. Highly recommend.', 'Small but memorable.',
                  'Great if you are new to Durham.', 'Went on a weekday, had it to myself.'];
  for i in 0 .. need - 1 loop
    perform seed_util.log(p_serial, (select username::text from public.profiles where id = pool[1 + i % array_length(pool, 1)]),
      base + case when i < rem then 1 else 0 end,
      case when i % 3 = 2 then null else bodies[1 + i % array_length(bodies, 1)] end,
      min_days + (i * (max_days - min_days))::numeric / greatest(need, 1) + (i % 5) / 10.0);
  end loop;
end $$;

create function seed_util.photos(p_serial int, scenes text[], cover text default null) returns void language plpgsql as $$
declare i int;
begin
  for i in 1 .. array_length(scenes, 1) loop
    insert into public.quest_photos (quest_id, storage_path, position)
    values (seed_util.q(p_serial), 'seed/' || scenes[i] || '.png', i - 1);
  end loop;
  if cover is not null then
    update public.quests set cover_photo_id =
      (select id from public.quest_photos where quest_id = seed_util.q(p_serial) and storage_path = 'seed/' || cover || '.png')
    where id = seed_util.q(p_serial);
  end if;
end $$;

create function seed_util.log_photos(lid uuid, scenes text[]) returns void language plpgsql as $$
declare i int;
begin
  for i in 1 .. array_length(scenes, 1) loop
    insert into public.log_photos (log_id, storage_path, position) values (lid, 'seed/' || scenes[i] || '.png', i - 1);
  end loop;
end $$;

-- ---------------------------------------------------------------- people (Followers, Search, Profile mockups)
select seed_util.add_user(1,  'maya_explores', 'Maya Chen',   'Duke sophomore. Cheap, walkable, one hour at a time.', 27);
select seed_util.add_user(2,  'dee_bullcity',  'Dee Johnson', 'Bull City native. Trails, history and hidden corners.', 400);
select seed_util.add_user(3,  'jordan_k',      'Jordan Kim',  'New in Durham, saying yes to everything.', 60);
select seed_util.add_user(4,  'priya.s',       'Priya Shah',  'Bookshops, gardens and anything with fruit in it.', 300);
select seed_util.add_user(5,  'alexr',         'Alex Rivera', 'Ninth Street regular. Always takes the harder version.', 250);
select seed_util.add_user(6,  'nia_b',         'Nia Brooks',  'I post history quests. Read the plaque!', 350);
select seed_util.add_user(7,  'samwalks',      'Sam Ortiz',   'Walking every greenway in Durham.', 200);
select seed_util.add_user(8,  'ivyc',          'Ivy Chen',    null, 90);
select seed_util.add_user(9,  'trailtara',     'Tara Lin',    'Trail runner, slow walker, fast snacker.', 150);
select seed_util.add_user(10, 'omar.h',        'Omar Haddad', null, 120);
select seed_util.add_user(11, 'kimcooks',      'Kim Nguyen',  'Anywhere quests from my tiny kitchen.', 180);
select seed_util.add_user(12, 'leop',          'Leo Park',    null, 100);
select seed_util.add_user(13, 'trev.walks',    'Trevor Hall', null, 80);
select seed_util.add_user(14, 'newuser22',     'Casey M',     null, 1);
select seed_util.add_user(15, 'phey.admin',    'Phey (admin)', 'Sidequest admin account.', 400, true);

insert into public.preferences (user_id, interests, time_pref, price_pref, mobility, group_pref, distance_origin)
values (seed_util.u('maya_explores'), array['art_murals','outdoors_trails','food_drink','history','photography'],
        'h1_2', 'budget', 'walk', 'either',
        extensions.st_geogfromtext('SRID=4326;POINT(-78.9155 36.0075)'));  -- near Duke East Campus
update public.notification_prefs set digest = true where user_id = seed_util.u('maya_explores');

-- ---------------------------------------------------------------- places used by the mockup
-- Same rows as ml/data/manual_places.csv (tests keep them in sync); the catalog adds ~1,000 more.
insert into public.places (name, category, geog, address, source, source_ref, description) values
  ('American Tobacco Trail', 'outdoors_trails', extensions.st_geogfromtext('SRID=4326;POINT(-78.90350 35.99150)'), 'Blackwell St & Morehead Ave', 'manual', 'manual:american-tobacco-trail', 'Downtown trailhead of the 22-mile rail-trail by the American Tobacco campus; paved, shady, flat'),
  ('Downtown murals', 'art_murals', extensions.st_geogfromtext('SRID=4326;POINT(-78.90160 35.99660)'), 'CCB Plaza area', 'manual', 'manual:downtown-murals', 'Cluster of large murals around CCB Plaza and the Old Durham mural on Rigsbee Ave'),
  ('Golden Belt Arts', 'art_murals', extensions.st_geogfromtext('SRID=4326;POINT(-78.88968 35.99116)'), '807 E Main St', 'manual', 'manual:golden-belt-arts', 'Converted textile mill (Golden Belt Manufacturing) with working artist studios and galleries'),
  ('Brightleaf Square', 'history', extensions.st_geogfromtext('SRID=4326;POINT(-78.91019 35.99998)'), '905 W Main St', 'manual', 'manual:brightleaf-square', 'Restored Watts & Yuille tobacco warehouses with shops, restaurants and historic plaques'),
  ('Lakewood Ave trucks', 'food_drink', extensions.st_geogfromtext('SRID=4326;POINT(-78.92550 35.98750)'), 'Lakewood Ave', 'manual', 'manual:lakewood-ave-trucks', 'Food trucks that park along Lakewood Ave near Lakewood Social'),
  ('Clay studio on Geer St', 'art_murals', extensions.st_geogfromtext('SRID=4326;POINT(-78.90050 36.00330)'), 'Geer St', 'manual', 'manual:clay-studio-geer-st', 'Drop-in pottery wheel sessions near Central Park; book ahead'),
  ('Duke Gardens', 'outdoors_trails', extensions.st_geogfromtext('SRID=4326;POINT(-78.93326 36.00256)'), '420 Anderson St', 'manual', 'manual:duke-gardens', 'Sarah P. Duke Gardens: 55 acres of terraces, ponds and an Asiatic arboretum; free entry'),
  ('Ninth Street shops', 'thrift_shopping', extensions.st_geogfromtext('SRID=4326;POINT(-78.92220 36.00950)'), 'Ninth St', 'manual', 'manual:ninth-street-shops', 'Walkable strip of thrift, record and book shops (The Regulator) near East Campus'),
  ('West Point on the Eno', 'outdoors_trails', extensions.st_geogfromtext('SRID=4326;POINT(-78.92084 36.07122)'), '5101 N Roxboro St', 'manual', 'manual:west-point-on-the-eno', 'City park on the Eno River with a restored mill, trails and river rocks');

-- ---------------------------------------------------------------- quests
-- Columns: id, serial_no, title, hook, steps, needs, anywhere, place_id, est_minutes, price_tier, setting,
--          group_size, tags, source, author_id, parent_quest_id, changed_steps, status, safety_label, xp,
--          gen_reason, published_at
insert into public.quests (id, serial_no, title, hook, steps, needs, anywhere, place_id, est_minutes, price_tier, setting,
  group_size, tags, source, author_id, parent_quest_id, changed_steps, status, safety_label, xp, gen_reason, published_at) values
  (seed_util.q(142), 142, 'Bull City Mural Hunt', 'Find five murals downtown and pick a favorite to photograph.',
   '["Walk the blocks around CCB Plaza and find five murals.", "Snap a quick photo of each one.", "Pick your favorite and take one great shot of it, no people in the frame."]',
   '{}', false, seed_util.place('downtown-murals'), 75, 'free', 'outdoor', 'any', array['murals','art','free','photo'],
   'user', seed_util.u('dee_bullcity'), null, '{}', 'published', 'safe', 40, null, seed_util.ago(120)),
  (seed_util.q(388), 388, 'Trail mile, then a treat', 'Walk or bike one mile of the Tobacco Trail, then reward yourself with something cold.',
   '["Start at the trailhead and walk or bike one mile south.", "Turn around at the mile marker. Bonus points for a photo of it.", "Treat yourself to something cold on the way back."]',
   '{}', false, seed_util.place('american-tobacco-trail'), 60, 'budget', 'outdoor', 'any', array['trail','walk','bike','treat'],
   'user', seed_util.u('dee_bullcity'), null, '{}', 'published', 'safe', 30, null, seed_util.ago(90)),
  (seed_util.q(477), 477, 'Taco truck taste-off', 'Try the same taco at two trucks and crown a winner together.',
   '["Pick one taco you both like.", "Order it at two different trucks on Lakewood Ave.", "Score each on a napkin and crown a winner."]',
   '{}', false, seed_util.place('lakewood-ave-trucks'), 60, 'budget', 'outdoor', 'friends', array['tacos','food','friends'],
   'user', seed_util.u('dee_bullcity'), null, '{}', 'published', 'safe', 30, null, seed_util.ago(70)),
  (seed_util.q(230), 230, 'Plaque detective', 'Find three historic plaques around the old tobacco warehouses and read every word.',
   '["Find three historic plaques around Brightleaf Square.", "Read every word of each one.", "Pick the one fact you would tell a friend."]',
   '{}', false, seed_util.place('brightleaf-square'), 45, 'free', 'outdoor', 'solo', array['history','plaques','free'],
   'user', seed_util.u('nia_b'), null, '{}', 'published', 'safe', 25, null, seed_util.ago(100)),
  (seed_util.q(213), 213, 'Thrift a full outfit', 'Hop from shop to shop and build a whole look on a small budget.',
   '["Set a budget of $20 before you start.", "Visit at least two shops on Ninth Street.", "Build a full outfit, top to shoes, and wear it home."]',
   '{}', false, seed_util.place('ninth-street-shops'), 90, 'budget', 'indoor', 'any', array['thrift','shopping','style'],
   'user', seed_util.u('nia_b'), null, '{}', 'published', 'safe', 40, null, seed_util.ago(80)),
  (seed_util.q(105), 105, 'Golden hour in the Gardens', 'Catch sunset from the terraces with your phone away.',
   '["Get to the terraces 30 minutes before sunset.", "Put your phone away once you find a spot.", "Stay until the light is gone, then take exactly one photo."]',
   '{}', false, seed_util.place('duke-gardens'), 60, 'free', 'outdoor', 'any', array['sunset','gardens','free'],
   'user', seed_util.u('priya.s'), null, '{}', 'published', 'safe', 25, null, seed_util.ago(110)),
  (seed_util.q(655), 655, 'Make hwachae', 'Whip up Korean watermelon punch with soda and whatever fruit you have, then share it.',
   '["Scoop watermelon into balls or cubes and add any other fruit you have.", "Add ice and pour soda over it. A splash of milk makes it creamy.", "Serve it to at least one other person and get their verdict."]',
   array['Watermelon or any fruit','Sprite or soda water','Ice','Milk (optional)'], true, null, 45, 'budget', 'indoor', 'friends',
   array['cooking','korean','fruit'], 'user', seed_util.u('priya.s'), null, '{}', 'published', 'safe', 30, null, seed_util.ago(60)),
  (seed_util.q(590), 590, 'Drop-in pottery night', 'Book a drop-in wheel session and bring home one wobbly bowl.',
   '["Book a drop-in wheel session for two.", "Throw at least three tries before you keep one.", "Pick up your wobbly bowl after it is fired."]',
   '{}', false, seed_util.place('clay-studio-geer-st'), 150, 'splurge', 'indoor', 'friends', array['pottery','art','class'],
   'user', seed_util.u('priya.s'), null, '{}', 'published', 'safe', 50, null, seed_util.ago(50)),
  (seed_util.q(671), 671, 'Film a 5-clip day', 'Shoot five 3-second clips of your day and cut them into one tiny video.',
   '["Shoot one 3-second clip at five different moments today.", "Keep them in order, no retakes.", "Cut them into one video and send it to someone."]',
   '{}', true, null, 30, 'free', 'either', 'solo', array['video','photography','daily'],
   'user', seed_util.u('jordan_k'), null, '{}', 'published', 'safe', 20, null, seed_util.ago(55)),
  -- AI-made, "New" (published < 7 days ago); no cover so the ticket shows the purple stub.
  (seed_util.q(511), 511, 'Open-studio crawl', 'Visit three working artist studios and ask each artist one question about what they are making.',
   '["Walk the Golden Belt studios and find three with open doors.", "Ask each artist one question about the piece on their table.", "Pick the work you would hang at home and note why."]',
   '{}', false, seed_util.place('golden-belt-arts'), 90, 'free', 'indoor', 'any', array['art','studios','free'],
   'ai', null, null, '{}', 'published', 'safe', 45, 'new_place', seed_util.ago(5)),
  -- Anywhere quests from the Explore and Passport mockups
  (seed_util.q(301), 301, 'Porch-swing book hour', 'Find a swing, a bench or a stoop and read for one full hour, phone in another room.',
   '["Pick a book you have been meaning to finish.", "Find a swing, bench or stoop outside.", "Read for one full hour without your phone."]',
   array['A book','A timer that is not your phone'], true, null, 60, 'free', 'outdoor', 'solo', array['books','reading','slow'],
   'user', seed_util.u('kimcooks'), null, '{}', 'published', 'safe', 25, null, seed_util.ago(75)),
  (seed_util.q(302), 302, 'Write a letter to future you', 'Write one page to yourself a year from now, seal it, and hide it somewhere you will find it.',
   '["Write one page to yourself a year from now.", "Seal it and write the date you can open it.", "Hide it somewhere you will stumble on it next year."]',
   array['Paper','An envelope'], true, null, 20, 'free', 'indoor', 'solo', array['writing','reflection'],
   'user', seed_util.u('kimcooks'), null, '{}', 'published', 'safe', 20, null, seed_util.ago(65)),
  (seed_util.q(303), 303, 'Blind-taste three chip brands', 'Pour three brands of the same chip into bowls and see if you can tell them apart blind.',
   '["Buy three brands of the same kind of chip.", "Have a friend pour them into numbered bowls.", "Taste blind, guess each brand, then reveal."]',
   array['Three bags of chips','Three bowls','A friend'], true, null, 20, 'budget', 'indoor', 'friends', array['food','tasting','friends'],
   'user', seed_util.u('kimcooks'), null, '{}', 'published', 'safe', 20, null, seed_util.ago(45)),
  -- Maya's posted quests (Passport → Posted)
  (seed_util.q(330), 330, 'Brightleaf window-sign safari', 'Spot five painted or neon window signs around Brightleaf and rank them.',
   '["Walk the full block around Brightleaf Square.", "Find five painted or neon window signs.", "Rank them and photograph your number one."]',
   '{}', false, seed_util.place('brightleaf-square'), 45, 'free', 'outdoor', 'any', array['signs','photo','free'],
   'user', seed_util.u('maya_explores'), null, '{}', 'published', 'safe', 25, null, seed_util.ago(20)),
  (seed_util.q(704), 704, 'Ninth Street record dig', 'Dig through the bins on Ninth Street and come home with one record under $5.',
   '["Visit the record bins on Ninth Street.", "Ask the shop if they have a back room of dollar records.", "Buy one record under $5 based on the cover alone."]',
   '{}', false, seed_util.place('ninth-street-shops'), 60, 'budget', 'indoor', 'any', array['records','music','thrift'],
   'user', seed_util.u('maya_explores'), null, '{}', 'in_review', 'caution', 30, null, null),
  -- Dee's newest quest (notification "who you follow, posted a quest")
  (seed_util.q(705), 705, 'Ghost-sign walk', 'Find three faded painted ads on old brick walls around Brightleaf.',
   '["Look up at the old brick walls around Brightleaf Square.", "Find three faded painted ads (ghost signs).", "Guess what each one used to sell, then look it up."]',
   '{}', false, seed_util.place('brightleaf-square'), 45, 'free', 'outdoor', 'any', array['history','signs','free'],
   'user', seed_util.u('dee_bullcity'), null, '{}', 'published', 'safe', 25, null, seed_util.ago(1.0 / 24)),
  -- AI quests near Brightleaf ("2 new quests near Brightleaf Square, a spot you posted")
  (seed_util.q(706), 706, 'Brick-pattern scavenger hunt', 'Find three different brick patterns in the old warehouse walls.',
   '["Walk the outside of the Brightleaf warehouses.", "Find three different brick patterns or repairs.", "Photograph each and guess which is oldest."]',
   '{}', false, seed_util.place('brightleaf-square'), 30, 'free', 'outdoor', 'solo', array['history','architecture','photo'],
   'ai', null, null, '{}', 'published', 'safe', 15, 'user_new_place', seed_util.ago(5.0 / 24)),
  (seed_util.q(707), 707, 'Sketch a doorway', 'Pick one old doorway at Brightleaf and sketch it in ten minutes.',
   '["Choose the doorway you like most at Brightleaf Square.", "Sit across from it and sketch it in ten minutes.", "Add one detail you only noticed while drawing."]',
   '{}', false, seed_util.place('brightleaf-square'), 30, 'free', 'outdoor', 'solo', array['art','sketching','history'],
   'ai', null, null, '{}', 'published', 'safe', 15, 'user_new_place', seed_util.ago(5.0 / 24)),
  -- Admin moderation queue (in review)
  (seed_util.q(708), 708, 'Rooftop sunset spot', 'Catch sunset from the roof of a downtown parking deck.',
   '["Take the stairs to the top of a downtown deck.", "Find the best corner for the sunset.", "Stay until the lights come on."]',
   '{}', false, seed_util.place('downtown-murals'), 45, 'free', 'outdoor', 'any', array['sunset','views'],
   'user', seed_util.u('newuser22'), null, '{}', 'in_review', 'caution', 25, null, null),
  (seed_util.q(709), 709, 'Creek crossing challenge', 'Cross the Eno on the river rocks without getting your feet wet.',
   '["Find the rock line across the river at West Point.", "Cross to the other side and back.", "No wet socks allowed."]',
   '{}', false, seed_util.place('west-point-on-the-eno'), 60, 'free', 'outdoor', 'friends', array['river','challenge'],
   'user', seed_util.u('alexr'), null, '{}', 'in_review', 'caution', 35, null, null);

-- Spin-offs (parent first, then children; the publish trigger counts them and notifies the parent's author)
insert into public.quests (id, serial_no, title, hook, steps, anywhere, place_id, est_minutes, price_tier, setting, group_size,
  tags, source, author_id, parent_quest_id, changed_steps, status, safety_label, xp, published_at) values
  (seed_util.q(602), 602, 'Trail mile, then a porch-swing sunset', 'Same trail mile, but end on a swing with the sunset instead of a treat.',
   '["Start at the trailhead and walk or bike one mile south.", "Turn around at the mile marker.", "Find a porch swing or bench facing west and stay until the sun is down."]',
   false, seed_util.place('american-tobacco-trail'), 60, 'free', 'outdoor', 'any', array['trail','sunset','walk'],
   'user', seed_util.u('jordan_k'), seed_util.q(388), '{3}', 'published', 'safe', 30, seed_util.ago(40)),
  (seed_util.q(614), 614, 'Trail mile, then a used-book browse', 'Your reward is 20 minutes in a bookshop and one book under $5.',
   '["Start at the trailhead and walk or bike one mile south.", "Turn around at the mile marker.", "Spend 20 minutes in a bookshop and buy one book under $5."]',
   false, seed_util.place('american-tobacco-trail'), 75, 'budget', 'outdoor', 'any', array['trail','books','walk'],
   'user', seed_util.u('priya.s'), seed_util.q(388), '{3}', 'published', 'safe', 30, seed_util.ago(30)),
  (seed_util.q(620), 620, 'Trail 5K, then a smoothie', 'The harder version: three miles, then a smoothie.',
   '["Start at the trailhead and go 1.5 miles south.", "Turn around and come back: that is your 5K.", "Refuel with a smoothie."]',
   false, seed_util.place('american-tobacco-trail'), 90, 'budget', 'outdoor', 'any', array['trail','run','fitness'],
   'user', seed_util.u('alexr'), seed_util.q(388), '{1,2,3}', 'published', 'safe', 45, seed_util.ago(25)),
  (seed_util.q(633), 633, 'Trail mile, then a picnic', 'Pack one snack each and eat it at the mile marker.',
   '["Pack one snack each.", "Walk one mile south from the trailhead.", "Eat at the mile marker before you turn around."]',
   false, seed_util.place('american-tobacco-trail'), 75, 'budget', 'outdoor', 'friends', array['trail','picnic','friends'],
   'user', seed_util.u('leop'), seed_util.q(388), '{1,3}', 'published', 'safe', 30, seed_util.ago(18)),
  (seed_util.q(641), 641, 'Night trail mile with a flashlight', 'Same mile after dark with a friend and a flashlight.',
   '["Bring a friend and a flashlight.", "Walk one mile south from the trailhead after dark.", "Turn off the light for one minute and listen."]',
   false, seed_util.place('american-tobacco-trail'), 60, 'free', 'outdoor', 'friends', array['trail','night','friends'],
   'user', seed_util.u('samwalks'), seed_util.q(388), '{1,2,3}', 'published', 'caution', 35, seed_util.ago(12)),
  -- Maya's spin-off of a Dee quest (Passport → Posted)
  (seed_util.q(650), 650, 'Mural hunt, then sketch one', 'Find five murals, then sit with your favorite and sketch it.',
   '["Walk the blocks around CCB Plaza and find five murals.", "Snap a quick photo of each one.", "Sit with your favorite for 15 minutes and sketch it."]',
   false, seed_util.place('downtown-murals'), 90, 'free', 'outdoor', 'any', array['murals','art','sketching'],
   'user', seed_util.u('maya_explores'), seed_util.q(142), '{3}', 'published', 'safe', 40, seed_util.ago(15)),
  -- Three spin-offs of Maya's quest ("inspired 3 spin-offs")
  (seed_util.q(660), 660, 'Ninth Street window-sign safari', 'The same safari, moved to Ninth Street.',
   '["Walk Ninth Street end to end.", "Find five painted or neon window signs.", "Rank them and photograph your number one."]',
   false, seed_util.place('ninth-street-shops'), 45, 'free', 'outdoor', 'any', array['signs','photo','free'],
   'user', seed_util.u('jordan_k'), seed_util.q(330), '{1}', 'published', 'safe', 25, seed_util.ago(40.0 / 1440)),
  (seed_util.q(661), 661, 'Window-sign safari, sketch edition', 'Spot five signs, then draw your favorite in five minutes.',
   '["Walk the full block around Brightleaf Square.", "Find five painted or neon window signs.", "Draw your favorite in five minutes."]',
   false, seed_util.place('brightleaf-square'), 50, 'free', 'outdoor', 'any', array['signs','sketching'],
   'user', seed_util.u('priya.s'), seed_util.q(330), '{3}', 'published', 'safe', 25, seed_util.ago(9)),
  (seed_util.q(662), 662, 'Window-sign safari: ghost signs only', 'Skip the shop windows: find painted ads on brick instead.',
   '["Walk the full block around Brightleaf Square.", "Find three faded painted ads on brick walls.", "Rank them and photograph your number one."]',
   false, seed_util.place('brightleaf-square'), 45, 'free', 'outdoor', 'any', array['signs','history'],
   'user', seed_util.u('alexr'), seed_util.q(330), '{2}', 'published', 'safe', 25, seed_util.ago(6));

-- Ticket numbers above were set by hand; move the sequence past them for catalog and app inserts.
select setval('public.quest_serial_seq', 1000, false);

-- ---------------------------------------------------------------- photos (scenes from the mockup)
select seed_util.photos(142, array['murals'], 'murals');
select seed_util.photos(388, array['trail','popsicle','bike','sunset'], 'trail');
select seed_util.photos(477, array['tacos'], 'tacos');
select seed_util.photos(230, array['plaque'], 'plaque');
select seed_util.photos(213, array['books'], 'books');
select seed_util.photos(105, array['gardens'], 'gardens');
select seed_util.photos(655, array['hwachae','popsicle','gardens'], 'hwachae');
select seed_util.photos(590, array['pottery'], 'pottery');
select seed_util.photos(671, array['film'], 'film');
select seed_util.photos(511, array['studio','murals']);           -- photos but no cover → purple stub
select seed_util.photos(602, array['sunset','trail','gardens'], 'sunset');
select seed_util.photos(614, array['books'], 'books');
select seed_util.photos(620, array['bike'], 'bike');
select seed_util.photos(301, array['books'], 'books');
select seed_util.photos(705, array['plaque'], 'plaque');

-- ---------------------------------------------------------------- follows (Followers mockup, from Maya's view)
-- Maya's followers: Dee, Jordan, Priya, Alex. Maya follows: Dee, Jordan, Priya, Nia.
insert into public.follows (follower_id, followee_id, created_at) values
  (seed_util.u('dee_bullcity'), seed_util.u('maya_explores'), seed_util.ago(20)),
  (seed_util.u('jordan_k'),     seed_util.u('maya_explores'), seed_util.ago(18)),
  (seed_util.u('priya.s'),      seed_util.u('maya_explores'), seed_util.ago(15)),
  (seed_util.u('alexr'),        seed_util.u('maya_explores'), seed_util.ago(10)),
  (seed_util.u('maya_explores'), seed_util.u('dee_bullcity'), seed_util.ago(25)),
  (seed_util.u('maya_explores'), seed_util.u('jordan_k'),     seed_util.ago(22)),
  (seed_util.u('maya_explores'), seed_util.u('priya.s'),      seed_util.ago(21)),
  (seed_util.u('maya_explores'), seed_util.u('nia_b'),        seed_util.ago(2)),
  -- "Followed by Jordan, Priya…" (Dee's profile), "followed by Jordan/Dee" (Find people, requests)
  (seed_util.u('jordan_k'),     seed_util.u('dee_bullcity'),  seed_util.ago(50)),
  (seed_util.u('priya.s'),      seed_util.u('dee_bullcity'),  seed_util.ago(200)),
  (seed_util.u('nia_b'),        seed_util.u('dee_bullcity'),  seed_util.ago(300)),
  (seed_util.u('samwalks'),     seed_util.u('dee_bullcity'),  seed_util.ago(150)),
  (seed_util.u('dee_bullcity'), seed_util.u('samwalks'),      seed_util.ago(150)),
  (seed_util.u('dee_bullcity'), seed_util.u('leop'),          seed_util.ago(90)),
  (seed_util.u('dee_bullcity'), seed_util.u('jordan_k'),      seed_util.ago(45)),
  (seed_util.u('jordan_k'),     seed_util.u('trailtara'),     seed_util.ago(30)),
  (seed_util.u('jordan_k'),     seed_util.u('priya.s'),       seed_util.ago(40)),
  (seed_util.u('priya.s'),      seed_util.u('jordan_k'),      seed_util.ago(40));

-- Pending: Sam and Ivy want to follow Maya; Maya has requested Leo.
insert into public.follow_requests (requester_id, target_id, status, created_at) values
  (seed_util.u('samwalks'), seed_util.u('maya_explores'), 'pending', seed_util.ago(12.0 / 1440)),
  (seed_util.u('ivyc'), seed_util.u('maya_explores'), 'pending', seed_util.ago(3)),
  (seed_util.u('maya_explores'), seed_util.u('leop'), 'pending', seed_util.ago(1));

-- ---------------------------------------------------------------- logs and completions
-- Trail mile, then a treat: the four logs in Reviews.dc.html, newest first, then filler to 22 · ★4.6.
do $$
declare l1 uuid; l2 uuid; l3 uuid; l4 uuid;
begin
  l1 := seed_util.log(388, 'jordan_k', 5, 'Did the same but biked it. Popsicle at the end was super cool.', 3);
  l2 := seed_util.log(388, 'priya.s', 4, 'Go before 10am on weekends, it gets busy. I made a bookstore spin-off of this!', 9);
  l3 := seed_util.log(388, 'samwalks', 5, 'Great first quest if you just moved here. The trail is shady.', 16);
  l4 := seed_util.log(388, 'alexr', 4, 'Did 3 miles instead. Treat was earned.', 25);
  perform seed_util.log_photos(l1, array['bike','popsicle','trail']);
  perform seed_util.log_photos(l2, array['books']);
  perform seed_util.log_photos(l4, array['trail','sunset']);
  insert into public.log_replies (log_id, user_id, body, created_at) values
    (l1, seed_util.u('dee_bullcity'), 'Biking it is a great call!', seed_util.ago(2)),
    (l1, seed_util.u('samwalks'), 'Where did you get the popsicle?', seed_util.ago(1)),
    (l3, seed_util.u('maya_explores'), 'Agreed, did it my first week!', seed_util.ago(15));
end $$;
select seed_util.log(388, 'nia_b', 5, null, 30);   -- "Jordan, Priya and 1 other you follow did this"
select seed_util.fill_logs(388, 22, 4.6, 31, 85);

-- Maya's completed quests (Passport: 14 done, 520 XP = Σ xp × times_completed; Recent: Plaque ★5, hwachae ★4, Mural Hunt ★5)
select seed_util.log(230, 'maya_explores', 5, 'Read every word like the quest said. The third plaque was the best.', 6);
select seed_util.log(655, 'maya_explores', 4, 'Used Sprite and a little milk. Roommates approved.', 12);
select seed_util.log(301, 'maya_explores', 4, null, 13);
select seed_util.log(511, 'maya_explores', 4, 'Two studios were open. Asked about a giant blue canvas.', 1);
select seed_util.log(620, 'maya_explores', 5, null, 3, false);
select seed_util.log(142, 'maya_explores', 5, 'Number five was my favorite. Go in the morning for the light.', 29);
select seed_util.log(105, 'maya_explores', 5, null, 20, false);
select seed_util.log(105, 'maya_explores', 5, null, 14, false);
select seed_util.log(105, 'maya_explores', 5, 'Third time doing this one. Still the best free hour in Durham.', 8);
select seed_util.log(213, 'maya_explores', 4, null, 24, false);
select seed_util.log(477, 'maya_explores', 4, 'Truck number two won, not even close.', 22);
select seed_util.log(671, 'maya_explores', 5, null, 19, false);
select seed_util.log(302, 'maya_explores', 5, null, 23, false);
select seed_util.log(303, 'maya_explores', 3, 'Could not tell two of them apart. Humbling.', 17);
select seed_util.log(614, 'maya_explores', 4, null, 11, false);
select seed_util.log(620, 'maya_explores', 4, null, 10, false);
select seed_util.log(633, 'maya_explores', 5, null, 7, false);

-- Dee's Done tab (Profile mockup): Open-studio crawl this week, porch-swing sunset last week, both ★5.
select seed_util.log(511, 'dee_bullcity', 5, 'Ask about the materials. Every artist lit up.', 2);
select seed_util.log(602, 'dee_bullcity', 5, 'Love that this exists. Swing at the end is perfect.', 8);
-- Priya reviewed Maya's quest 3 hours ago (notification).
select seed_util.log(330, 'priya.s', 5, 'The neon one on the corner is the clear winner.', 3.0 / 24);

-- Pad the rest to the counts and ratings shown on the tickets.
select seed_util.fill_logs(142, 31, 4.7, 30, 115);
select seed_util.fill_logs(477, 14, 4.3, 23, 65);
select seed_util.fill_logs(230, 12, 4.4, 7, 95);
select seed_util.fill_logs(213, 19, 4.5, 25, 75);
select seed_util.fill_logs(105, 12, 4.8, 21, 105);
select seed_util.fill_logs(655, 17, 4.8, 13, 55);
select seed_util.fill_logs(590, 8, 4.9, 5, 45);
select seed_util.fill_logs(671, 24, 4.5, 20, 50);
select seed_util.fill_logs(511, 9, 4.6, 0, 4);
select seed_util.fill_logs(301, 6, 4.5, 14, 70);
select seed_util.fill_logs(302, 10, 4.6, 24, 60);
select seed_util.fill_logs(303, 10, 4.4, 18, 40);
select seed_util.fill_logs(330, 12, 4.8, 1, 19);
select seed_util.fill_logs(602, 6, 4.8, 9, 38);
select seed_util.fill_logs(614, 4, 4.5, 12, 28);
select seed_util.fill_logs(620, 3, 4.4, 11, 24);
select seed_util.fill_logs(633, 2, 4.6, 8, 17);
select seed_util.fill_logs(641, 2, 4.2, 3, 10);

-- Maya's other quest states: one active (continue banner, "started 2 days ago") and saved ones.
insert into public.user_quests (user_id, quest_id, status, started_at) values
  (seed_util.u('maya_explores'), seed_util.q(388), 'active', seed_util.ago(2));
insert into public.user_quests (user_id, quest_id, status) values
  (seed_util.u('maya_explores'), seed_util.q(602), 'saved'),
  (seed_util.u('maya_explores'), seed_util.q(590), 'saved'),
  (seed_util.u('maya_explores'), seed_util.q(641), 'saved'),
  (seed_util.u('maya_explores'), seed_util.q(705), 'saved'),
  (seed_util.u('maya_explores'), seed_util.q(661), 'saved'),
  (seed_util.u('maya_explores'), seed_util.q(662), 'saved');

-- ---------------------------------------------------------------- moderation (Admin mockup)
insert into public.reports (quest_id, reporter_id, reason, note, created_at) values
  (seed_util.q(230), seed_util.u('omar.h'), 'wrong_info', 'One of the plaques is behind scaffolding.', seed_util.ago(0.3)),
  (seed_util.q(230), seed_util.u('trev.walks'), 'wrong_info', null, seed_util.ago(0.2)),
  (seed_util.q(230), seed_util.u('ivyc'), 'wrong_info', null, seed_util.ago(0.1));
insert into public.safety_verdicts (target_type, target_id, layer_results, label, model_version, created_at) values
  ('quest', seed_util.q(708), '{"rules": "pass", "classifier": {"label": "caution", "p_unsafe": 0.41, "reason": "Possible restricted access"}}', 'caution', 'seed', seed_util.ago(12.0 / 1440)),
  ('quest', seed_util.q(704), '{"rules": "pass", "classifier": {"label": "caution", "p_unsafe": 0.33, "reason": "Mentions a private shop basement"}}', 'caution', 'seed', seed_util.ago(1.0 / 24)),
  ('quest', seed_util.q(709), '{"rules": "pass", "classifier": {"label": "caution", "p_unsafe": 0.47, "reason": "Water safety"}}', 'caution', 'seed', seed_util.ago(1));
insert into public.generation_runs (trigger, places_processed, candidates, passed_schema, passed_grounding, passed_safety,
  passed_novelty, published, started_at, finished_at) values
  ('weekly_refresh', 14, 56, 55, 53, 51, 33, 24, seed_util.ago(5), seed_util.ago(5) + interval '18 minutes'),
  ('user_new_place', 1, 4, 4, 4, 4, 3, 2, seed_util.ago(5.0 / 24), seed_util.ago(5.0 / 24) + interval '2 minutes'),
  ('gap_fill', 9, 36, 35, 33, 31, 20, 15, seed_util.ago(8), seed_util.ago(8) + interval '14 minutes');

-- ---------------------------------------------------------------- notifications (Notifications mockup)
-- Triggers created notifications while seeding; replace them with the exact mockup list for Maya.
delete from public.notifications;
insert into public.notifications (user_id, type, payload, read_at, created_at) values
  (seed_util.u('maya_explores'), 'follow_request', jsonb_build_object('requester_id', seed_util.u('samwalks')), null, seed_util.ago(12.0 / 1440)),
  (seed_util.u('maya_explores'), 'spinoff_of_yours', jsonb_build_object('quest_id', seed_util.q(660), 'parent_quest_id', seed_util.q(330), 'author_id', seed_util.u('jordan_k')), null, seed_util.ago(40.0 / 1440)),
  (seed_util.u('maya_explores'), 'followee_posted', jsonb_build_object('quest_id', seed_util.q(705), 'author_id', seed_util.u('dee_bullcity')), null, seed_util.ago(1.0 / 24)),
  (seed_util.u('maya_explores'), 'log_on_yours', jsonb_build_object('quest_id', seed_util.q(330), 'user_id', seed_util.u('priya.s'), 'log_id', (select id from public.logs where quest_id = seed_util.q(330) and user_id = seed_util.u('priya.s') order by created_at desc limit 1)), null, seed_util.ago(3.0 / 24)),
  (seed_util.u('maya_explores'), 'new_near_your_spot', jsonb_build_object('place_id', seed_util.place('brightleaf-square'), 'count', 2, 'quest_ids', jsonb_build_array(seed_util.q(706), seed_util.q(707))), null, seed_util.ago(5.0 / 24)),
  (seed_util.u('maya_explores'), 'still_on_quest', jsonb_build_object('quest_id', seed_util.q(388)), seed_util.ago(0.9), seed_util.ago(1)),
  (seed_util.u('maya_explores'), 'request_accepted', jsonb_build_object('target_id', seed_util.u('nia_b')), seed_util.ago(1.5), seed_util.ago(2)),
  (seed_util.u('maya_explores'), 'follow_request', jsonb_build_object('requester_id', seed_util.u('ivyc')), seed_util.ago(2.5), seed_util.ago(3)),
  (seed_util.u('maya_explores'), 'quest_approved', jsonb_build_object('quest_id', seed_util.q(330)), seed_util.ago(2.5), seed_util.ago(3)),
  (seed_util.u('maya_explores'), 'digest', jsonb_build_object('count', 6, 'radius_mi', 1), seed_util.ago(4), seed_util.ago(5));

drop schema seed_util cascade;
commit;
