# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Database access. The API connects to Postgres directly with the service role (bypasses RLS), so every query
here scopes by the verified user id itself. Tests swap PgRepo for tests/fake_repo.py."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

CLOSE_MI = 1.5   # "Close by: up to a 30-min walk"
FAR_MI = 1.0     # "Venture out: more than a mile away"


@dataclass
class Filters:
    time: list[str] = field(default_factory=list)   # lt1h | h1_2 | h2_4 | halfday
    price: list[str] = field(default_factory=list)  # free | budget | splurge
    dist: list[str] = field(default_factory=list)   # close | far | anywhere
    who: list[str] = field(default_factory=list)    # solo | friends

    def key(self) -> str:
        return "|".join(",".join(sorted(v)) for v in (self.time, self.price, self.dist, self.who))


class Repo(Protocol):
    def get_prefs(self, user_id: str) -> dict | None: ...
    def upsert_prefs(self, user_id: str, prefs: dict) -> None: ...
    def history(self, user_id: str) -> tuple[np.ndarray, np.ndarray]: ...
    def excluded_quest_ids(self, user_id: str) -> list[str]: ...
    def candidates(self, user_vec: np.ndarray, f: Filters, origin: tuple[float, float] | None,
                   exclude: list[str], limit: int) -> list[dict]: ...
    def fallback_quests(self, f: Filters, origin: tuple[float, float] | None, exclude: list[str],
                        limit: int) -> list[dict]: ...
    def crowd_counts(self) -> dict[str, tuple[int, int]]: ...
    def get_bandit(self, user_id: str) -> dict | None: ...
    def save_bandit(self, user_id: str, state: dict) -> None: ...
    def save_recommendation(self, user_id: str, model_version: str, items: list[dict]) -> str: ...
    def get_recommendation(self, rec_id: str, user_id: str) -> dict | None: ...
    def existing_quest_ids(self, ids: list[str]) -> set[str]: ...
    def insert_events(self, user_id: str, events: list[dict]) -> list[dict]: ...
    def ignored_impressions(self, user_id: str, quest_id: str) -> int: ...
    def quest_brief(self, quest_id: str) -> dict | None: ...
    def nearest_done(self, user_id: str, item_vector: list[float], exclude: str) -> str | None: ...
    def fresh(self, days: int, limit: int) -> list[dict]: ...
    def is_admin(self, user_id: str) -> bool: ...
    def enqueue_generation(self, place_ids: list[str], reason: str, generator_version: str) -> int: ...
    def ping(self) -> None: ...
    def place_brief(self, place_id: str) -> dict | None: ...
    def quest_for_spinoff(self, quest_id: str) -> dict | None: ...
    def insert_user_quest(self, q: dict) -> dict: ...
    def moderation_queue(self, limit: int) -> list[dict]: ...
    def moderate_quest(self, quest_id: str, status: str, admin_id: str, generator_version: str) -> dict | None: ...
    def generation_runs(self, limit: int) -> list[dict]: ...


def vec_literal(v) -> str | None:
    if v is None:
        return None
    return "[" + ",".join(f"{float(x):.6f}" for x in v) + "]"


def parse_vec(s: str | None) -> list[float] | None:
    return None if s is None else json.loads(s)


CARD_COLS = """q.id::text, q.serial_no, q.title, q.hook, q.anywhere, q.place_id::text, pl.name as place_name,
  q.est_minutes, q.price_tier, q.setting, q.group_size, q.source, q.xp, q.avg_rating::float, q.log_count,
  q.quality_blend::float, q.category, q.cover_photo_id::text, q.tags, q.item_vector::text as item_vector"""


def _filter_sql(f: Filters, has_origin: bool) -> tuple[str, dict]:
    clauses, p = [], {}
    if f.time:
        ranges = {"lt1h": "q.est_minutes < 60", "h1_2": "q.est_minutes between 60 and 120",
                  "h2_4": "(q.est_minutes > 120 and q.est_minutes < 240)", "halfday": "q.est_minutes >= 240"}
        clauses.append("(" + " or ".join(ranges[t] for t in f.time) + ")")
    if f.price:
        clauses.append("q.price_tier = any(%(price)s)")
        p["price"] = f.price
    if f.who:
        groups = sorted({g for w in f.who for g in ({"solo": ["solo", "any"], "friends": ["friends", "any"]}[w])})
        clauses.append("q.group_size = any(%(groups)s)")
        p["groups"] = groups
    if f.dist:
        opts = []
        if "anywhere" in f.dist:
            opts.append("q.anywhere")
        for d, cond in (("close", f"<= {CLOSE_MI}"), ("far", f"> {FAR_MI}")):
            if d in f.dist:
                opts.append(f"(not q.anywhere and dist_mi {cond})" if has_origin else "not q.anywhere")
        clauses.append("(" + " or ".join(opts) + ")")
    return (" and " + " and ".join(clauses)) if clauses else "", p


class PgRepo:
    def __init__(self, database_url: str):
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        self.pool = ConnectionPool(database_url, min_size=1, max_size=5, open=True,
                                   kwargs={"row_factory": dict_row, "options": "-c search_path=public,extensions",
                                           "prepare_threshold": None})  # Supabase pooler: no prepared statements

    def _all(self, sql: str, p: dict | tuple = ()) -> list[dict]:
        with self.pool.connection() as c:
            return c.execute(sql, p).fetchall()

    def _one(self, sql: str, p: dict | tuple = ()) -> dict | None:
        rows = self._all(sql, p)
        return rows[0] if rows else None

    def _exec(self, sql: str, p: dict | tuple = ()) -> None:
        with self.pool.connection() as c:
            c.execute(sql, p)

    # ---- preferences / history
    def get_prefs(self, user_id):
        return self._one("""select interests, time_pref, price_pref, mobility, group_pref, calibration,
            extensions.st_y(distance_origin::extensions.geometry) as lat,
            extensions.st_x(distance_origin::extensions.geometry) as lng
            from preferences where user_id = %s""", (user_id,))

    def upsert_prefs(self, user_id, prefs):
        origin = prefs.get("origin")
        self._exec("""insert into preferences (user_id, interests, time_pref, price_pref, mobility, group_pref,
              calibration, user_vector, distance_origin)
            values (%(u)s, %(interests)s, %(time_pref)s, %(price_pref)s, %(mobility)s, %(group_pref)s,
              %(calibration)s::jsonb, %(uvec)s::vector,
              case when %(lng)s::float is null then null
                   else extensions.st_setsrid(extensions.st_makepoint(%(lng)s, %(lat)s), 4326)::extensions.geography end)
            on conflict (user_id) do update set interests = excluded.interests, time_pref = excluded.time_pref,
              price_pref = excluded.price_pref, mobility = excluded.mobility, group_pref = excluded.group_pref,
              calibration = excluded.calibration, user_vector = excluded.user_vector,
              distance_origin = coalesce(excluded.distance_origin, preferences.distance_origin)""",
                   {"u": user_id, **{k: prefs.get(k) for k in ("interests", "time_pref", "price_pref", "mobility",
                                                               "group_pref")},
                    "calibration": json.dumps(prefs.get("calibration") or {}),
                    "uvec": vec_literal(prefs["user_vector"]) if prefs.get("user_vector") is not None else None,
                    "lat": origin[0] if origin else None, "lng": origin[1] if origin else None})

    def history(self, user_id):
        rows = self._all("""select q.embedding::text as e, q.item_vector::text as v from quests q
            where q.embedding is not null and q.item_vector is not null and q.id in (
              select quest_id from user_quests where user_id = %(u)s and status in ('saved','active','completed')
              union
              select (jsonb_array_elements_text(coalesce(calibration->'liked', '[]'::jsonb)))::uuid
                from preferences where user_id = %(u)s)""", {"u": user_id})
        if not rows:
            return np.zeros((0, 384), np.float32), np.zeros((0, 32), np.float32)
        return (np.array([json.loads(r["e"]) for r in rows], np.float32),
                np.array([json.loads(r["v"]) for r in rows], np.float32))

    def excluded_quest_ids(self, user_id):
        return [r["id"] for r in self._all(
            "select quest_id::text as id from user_quests where user_id = %s and status in ('completed','dismissed')",
            (user_id,))]

    # ---- candidates
    def _cards(self, f, origin, exclude, limit, order_sql, extra: dict):
        where, p = _filter_sql(f, origin is not None)
        dist = ("case when q.anywhere then null else extensions.st_distance(pl.geog, "
                "extensions.st_setsrid(extensions.st_makepoint(%(lng)s, %(lat)s), 4326)::extensions.geography) / 1609.34 end"
                if origin else "null::float")
        sql = f"""select * from (select {CARD_COLS}, {dist} as dist_mi, q.item_vector as iv
            from quests q left join places pl on pl.id = q.place_id
            where q.status = 'published' and not (q.id = any(%(exclude)s::uuid[]))) q
            where true {where} order by {order_sql} limit %(limit)s"""
        p |= {"exclude": exclude, "limit": limit, **extra}
        if origin:
            p |= {"lat": origin[0], "lng": origin[1]}
        rows = self._all(sql, p)
        for r in rows:
            r.pop("iv", None)
            r["item_vector"] = parse_vec(r["item_vector"])
        return rows

    def candidates(self, user_vec, f, origin, exclude, limit):
        rows = self._cards(f, origin, exclude, limit, "q.iv <#> %(uvec)s::vector nulls last",
                           {"uvec": vec_literal(user_vec)})
        return rows

    def fallback_quests(self, f, origin, exclude, limit):
        return self._cards(f, origin, exclude, limit, "q.quality_blend desc nulls last, q.id", {})

    def crowd_counts(self):
        rows = self._all("""select quest_id::text as id, count(*) filter (where type = 'accept') as acc,
            count(*) filter (where type = 'impression') as imp from events group by quest_id""")
        return {r["id"]: (int(r["acc"]), int(r["imp"])) for r in rows}

    # ---- bandit / recommendations
    def get_bandit(self, user_id):
        return self._one("select a, b, n_updates from bandit_state where user_id = %s", (user_id,))

    def save_bandit(self, user_id, state):
        self._exec("""insert into bandit_state (user_id, a, b, n_updates) values (%s, %s::jsonb, %s::jsonb, %s)
            on conflict (user_id) do update set a = excluded.a, b = excluded.b, n_updates = excluded.n_updates,
              updated_at = now()""", (user_id, json.dumps(state["a"]), json.dumps(state["b"]), state["n_updates"]))

    def save_recommendation(self, user_id, model_version, items):
        return str(self._one("""insert into recommendations (user_id, model_version, items) values (%s, %s, %s::jsonb)
            returning rec_id""", (user_id, model_version, json.dumps(items)))["rec_id"])

    def get_recommendation(self, rec_id, user_id):
        return self._one("""select rec_id::text, model_version, items, created_at from recommendations
            where rec_id = %s and user_id = %s""", (rec_id, user_id))

    # ---- events
    def existing_quest_ids(self, ids):
        return {r["id"] for r in self._all("select id::text from quests where id = any(%s::uuid[])", (ids,))}

    def insert_events(self, user_id, events):
        inserted = []
        with self.pool.connection() as c:
            for e in events:
                row = c.execute("""insert into events (user_id, quest_id, type, value, rec_id, position, context,
                      idempotency_key, client_ts) values (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                    on conflict (idempotency_key) do nothing returning idempotency_key""",
                                (user_id, e["quest_id"], e["type"], e.get("value"), e.get("rec_id"), e.get("position"),
                                 json.dumps(e.get("context") or {}), e["idempotency_key"], e.get("client_ts"))).fetchone()
                if row:
                    inserted.append(e)
        return inserted

    def ignored_impressions(self, user_id, quest_id):
        return int(self._one("""select count(*) as n from events where user_id = %(u)s and quest_id = %(q)s
            and type = 'impression' and server_ts > coalesce((select max(server_ts) from events
              where user_id = %(u)s and quest_id = %(q)s and type <> 'impression'), '-infinity')""",
                             {"u": user_id, "q": quest_id})["n"])

    # ---- explain / misc
    def quest_brief(self, quest_id):
        r = self._one("""select id::text, title, category, tags, avg_rating::float, log_count, item_vector::text
            from quests where id = %s and status = 'published'""", (quest_id,))
        if r:
            r["item_vector"] = parse_vec(r["item_vector"])
        return r

    def nearest_done(self, user_id, item_vector, exclude):
        r = self._one("""select q.title from user_quests uq join quests q on q.id = uq.quest_id
            where uq.user_id = %s and uq.status = 'completed' and q.id <> %s and q.item_vector is not null
            order by q.item_vector <#> %s::vector limit 1""", (user_id, exclude, vec_literal(item_vector)))
        return r["title"] if r else None

    def fresh(self, days, limit):
        rows = self._all(f"""select {CARD_COLS}, null::float as dist_mi, q.published_at from quests q
            left join places pl on pl.id = q.place_id
            where q.status = 'published' and q.source = 'ai' and q.published_at > now() - make_interval(days => %s)
            order by q.published_at desc limit %s""", (days, limit))
        for r in rows:
            r["item_vector"] = parse_vec(r["item_vector"])
        return rows

    def is_admin(self, user_id):
        r = self._one("select is_admin from profiles where id = %s", (user_id,))
        return bool(r and r["is_admin"])

    def enqueue_generation(self, place_ids, reason, generator_version):
        with self.pool.connection() as c:
            n = 0
            for pid in place_ids:
                cur = c.execute("""insert into generation_jobs (place_id, reason, generator_version) values (%s, %s, %s)
                    on conflict (place_id, generator_version) do nothing""", (pid, reason, generator_version))
                n += cur.rowcount
            return n

    def ping(self):
        self._one("select 1 as ok")

    # ---- publish
    def place_brief(self, place_id):
        return self._one("""select id::text, name, category, address, description from places
            where id = %s and (expires_at is null or expires_at > now())""", (place_id,))

    def quest_for_spinoff(self, quest_id):
        return self._one("select id::text, steps, status, author_id::text from quests where id = %s", (quest_id,))

    def insert_user_quest(self, q):
        """One transaction: optional new place → quest → photos (+ cover) → safety verdict → generation job for a
        new place once the quest is live. Returns {id, serial_no, status, place_id}."""
        with self.pool.connection() as c, c.transaction():
            place_id = q.get("place_id")
            if q.get("new_place"):
                np_ = q["new_place"]
                place_id = str(c.execute("""insert into places (name, category, geog, address, source, source_ref)
                    values (%s, %s, extensions.st_setsrid(extensions.st_makepoint(%s, %s), 4326)::extensions.geography,
                      %s, 'user', %s) returning id""",
                                         (np_["name"], q["category"], np_["lng"], np_["lat"], np_.get("address"),
                                          f"user:{q['author_id']}:{np_['ref']}")).fetchone()["id"])
            row = c.execute("""insert into quests (title, hook, steps, needs, anywhere, place_id, est_minutes, price_tier,
                  setting, group_size, tags, source, author_id, parent_quest_id, changed_steps, status, safety_label, xp,
                  quality_score, quality_model, category, embedding, item_vector)
                values (%(title)s, %(hook)s, %(steps)s::jsonb, %(needs)s, %(anywhere)s, %(place_id)s, %(est_minutes)s,
                  %(price_tier)s, %(setting)s, %(group_size)s, %(tags)s, 'user', %(author_id)s, %(parent_quest_id)s,
                  %(changed_steps)s, %(status)s, %(safety_label)s, %(xp)s, %(quality_score)s, %(quality_model)s,
                  %(category)s, %(embedding)s::vector, %(item_vector)s::vector)
                returning id::text, serial_no, status""",
                            q | {"place_id": place_id, "steps": json.dumps(q["steps"]),
                                 "embedding": vec_literal(q["embedding"]),
                                 "item_vector": vec_literal(q["item_vector"])}).fetchone()
            cover = None
            for i, path in enumerate(q.get("photo_paths") or []):
                pid = c.execute("insert into quest_photos (quest_id, storage_path, position) values (%s, %s, %s) returning id",
                                (row["id"], path, i)).fetchone()["id"]
                if i == q.get("cover_index"):
                    cover = pid
            if cover is not None:
                c.execute("update quests set cover_photo_id = %s where id = %s", (cover, row["id"]))
            c.execute("""insert into safety_verdicts (target_type, target_id, layer_results, label, model_version)
                values ('quest', %s, %s::jsonb, %s, %s)""",
                      (row["id"], json.dumps(q["safety_layers"]), q["safety_label"], q["safety_version"]))
            if q.get("new_place") and row["status"] == "published":
                c.execute("""insert into generation_jobs (place_id, reason, generator_version) values (%s, 'user_new_place', %s)
                    on conflict (place_id, generator_version) do nothing""", (place_id, q["generator_version"]))
            return {**row, "place_id": place_id}

    # ---- admin (S30)
    def moderation_queue(self, limit):
        return self._all("""
            with open_reports as (
              select quest_id, count(*) as n, array_agg(distinct reason order by reason) as reasons, min(created_at) as first_at
              from reports where resolved_by is null group by quest_id)
            select q.id::text as quest_id, q.serial_no, q.title, q.status, q.source, p.username as author,
              case when q.status = 'in_review' then 'Safety check' else r.n || ' report' || case when r.n = 1 then '' else 's' end
              end as flagged_by,
              case when q.status = 'in_review'
                then coalesce((select array_to_string(array(select jsonb_array_elements_text(v.layer_results->'rules'->'reasons')), ', ')
                               from safety_verdicts v where v.target_id = q.id order by v.created_at desc limit 1), q.safety_label)
                else array_to_string(r.reasons, ', ') end as reason,
              coalesce(r.n, 0) as reports, q.created_at as submitted
            from quests q left join open_reports r on r.quest_id = q.id left join profiles p on p.id = q.author_id
            where q.status = 'in_review' or (q.status = 'published' and r.n is not null)
            order by (q.status = 'in_review') desc, coalesce(r.first_at, q.created_at) limit %s""", (limit,))

    def moderate_quest(self, quest_id, status, admin_id, generator_version):
        with self.pool.connection() as c, c.transaction():
            row = c.execute("""update quests set status = %s where id = %s and status in ('in_review','published','hidden')
                returning id::text, status, author_id::text, place_id::text""", (status, quest_id)).fetchone()
            if row is None:
                return None
            c.execute("""update reports set resolved_by = %s, resolution = %s where quest_id = %s and resolved_by is null""",
                      (admin_id, "approved" if status == "published" else status, quest_id))
            jobs = 0
            if status == "published" and row["place_id"]:
                jobs = c.execute("""insert into generation_jobs (place_id, reason, generator_version)
                    select p.id, 'user_new_place', %s from places p where p.id = %s and p.source = 'user'
                    on conflict (place_id, generator_version) do nothing""", (generator_version, row["place_id"])).rowcount
            return {**row, "generation_jobs_enqueued": jobs}

    def generation_runs(self, limit):
        return self._all("""select id::text, trigger, places_processed, candidates, passed_schema, passed_grounding,
            passed_safety, passed_novelty, published, started_at, finished_at
            from generation_runs order by started_at desc limit %s""", (limit,))
