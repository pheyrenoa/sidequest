# AI-assisted: Claude Code; reviewed/modified by Phey.
"""E4 simulation-based evaluation (APP_BLUEPRINT.md §12.1 D3, §12.6 E4) on the Durham catalog.

Cost-efficient design: Claude role-plays each persona ONCE per quest (p_accept, p_save, rating), cached on disk;
the 20-session runs for every policy then replay offline from that cache, so adding policies or α values is free.
Trade-off (documented in results): no within-session effects such as fatigue or novelty.

    python -m sidequest_ml.simulation.simulate judge submit        # Message Batches (~2,000 requests)
    python -m sidequest_ml.simulation.simulate judge collect
    python -m sidequest_ml.simulation.simulate judge sync --limit 3   # smoke test (a few cents)
    python -m sidequest_ml.simulation.simulate run                 # offline sessions → docs/results/e4_simulation.json
    python -m sidequest_ml.simulation.simulate validity sample     # 50 blind pairs for the labeling tool (D3 check)
    python -m sidequest_ml.simulation.simulate validity report     # human vs simulator agreement

Policies: popularity (global accept counts, judge-score tiebreak), two-tower (user vector updated after accepts),
two-tower + LinUCB (per persona; α sweep; with/without the quality prior; with/without the crowd feature, i.e. the
quest's smoothed accept rate over the personas simulated before this one — the E4 follow-up iteration). Rewards follow §12.2: accept =
1 + 0.1·(rating − 3), save = 0.6, an ignored quest counts as 0 only from its 3rd impression. All policies share the
same random draws (common random numbers), so differences come from the policies, not luck."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import time

import anthropic
import numpy as np
import torch
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

from ..config import LABELS_DIR, PROCESSED_DIR
from ..labeling import cohen_kappa, latest_labels
from ..data.places import haversine_m, read_jsonl, write_jsonl
from ..recsys.bandit import Candidate, LinUCB, crowd_score, rerank, reward
from ..recsys.data import CATS, UNKNOWN, load_yelp, to_device
from ..recsys.embed import embed_texts
from ..recsys.experiments import FIGURES, _write
from ..recsys.replay import load_model
from ..recsys.train import device
from ..taxonomy import CATEGORIES
from .personas import load_or_build

SIM = PROCESSED_DIR / "sim"
JUDGMENTS = SIM / "judgments.jsonl"
BATCH_STATE = SIM / "judge_batch.json"
VALIDITY_PAIRS = SIM / "validity_pairs.jsonl"
VALIDITY_N = 50
MODEL = "claude-haiku-5-5"  # owner choice: cheapest model for the simulator (pinned, per blueprint D3)
PROMPT_VERSION = "sim-v2"  # v2: published catalog only
CHUNK = 20
SESSIONS, SHOWN = 20, 10
PRICE_TEXT = {"free": "Free", "budget": "Under $20", "splurge": "Splurge"}
GROUP_TEXT = {"solo": "Solo", "friends": "With friends", "any": "Any"}

SYSTEM = """You simulate how one specific person in Durham, NC reacts to quest cards in a local-adventure app.
Stay in character: judge each card only by this person's interests, time, budget, group habits and how far it is.
Be realistic and selective. Most cards in a feed get skipped; a typical person accepts only 1 or 2 of 20 and saves
a couple more. For every card give:
- p_accept: probability (0–1) they'd actually go do it this week if shown it
- p_save: probability (0–1) they'd save it for later instead (p_accept + p_save ≤ 1)
- rating: the 1–5 stars they'd give after doing it
Return one judgment per card, using the card's id."""

SCHEMA = {
    "type": "object",
    "properties": {"judgments": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "p_accept": {"type": "number"}, "p_save": {"type": "number"},
                       "rating": {"type": "integer", "enum": [1, 2, 3, 4, 5]}},
        "required": ["id", "p_accept", "p_save", "rating"], "additionalProperties": False}}},
    "required": ["judgments"], "additionalProperties": False,
}


# ---------------------------------------------------------------- catalog
def load_catalog(labeler: str = "phey") -> tuple[list[dict], dict]:
    """The published catalog: drafts labeled publish + safe, with the labeler's edits, one per title
    (the same rule as export_seed, so E4 runs on exactly what users would see)."""
    drafts = {d["draft_id"]: d for d in read_jsonl(PROCESSED_DIR / "quest_drafts.jsonl")}
    places = {p["source_ref"]: p for p in read_jsonl(PROCESSED_DIR / "places.jsonl")}
    labels = latest_labels(LABELS_DIR / labeler / "catalog.jsonl", "draft_id")
    quests, titles = [], set()
    for did, lab in sorted(labels.items()):
        d = drafts.get(did)
        if not d or lab.get("decision") != "publish" or lab.get("safety") != "safe" or lab["quest"]["title"] in titles:
            continue
        pl = places.get(d["place_ref"]) if d["place_ref"] else None
        if not d["anywhere"] and not pl:
            continue
        titles.add(lab["quest"]["title"])
        quests.append({**d, **lab["quest"], "qid": did, "place_name": pl["name"] if pl else None,
                       "lat": pl["lat"] if pl else None, "lng": pl["lng"] if pl else None,
                       "quality": (d.get("judge") or {}).get("score")})
    return quests, places


def home_location(persona_id: str) -> tuple[float, float]:
    """Deterministic home point between Duke East/West campus and downtown."""
    h = int(hashlib.sha1(persona_id.encode()).hexdigest(), 16)
    return 35.995 + (h % 1000) / 1000 * 0.015, -78.94 + ((h // 1000) % 1000) / 1000 * 0.05


def distance_mi(persona_id: str, q: dict) -> float | None:
    if q["anywhere"]:
        return None
    lat, lng = home_location(persona_id)
    return haversine_m(lat, lng, q["lat"], q["lng"]) / 1609.34


def card(persona_id: str, q: dict) -> dict:
    d = distance_mi(persona_id, q)
    # What the feed ticket shows (no steps: those are only on the quest page).
    return {"id": q["qid"], "title": q["title"], "hook": q["hook"], "minutes": q["est_minutes"],
            "price": PRICE_TEXT[q["price_tier"]], "who": GROUP_TEXT[q["group_size"]],
            "where": "Anywhere (no location needed)" if d is None else f"{q['place_name']} · {d:.1f} mi away"}


# ---------------------------------------------------------------- judging (LLM, once per persona × quest)
def _persona_text(p: dict) -> str:
    interests = ", ".join(CATEGORIES[c] for c in p["interests"])
    return (f"Person: {p.get('name', 'Durham student')}. {p['bio']}\nInterests: {interests}. Typical time: {p['time_pref']}. "
            f"Budget: {p['price_pref']}. Usually: {p['group_pref']}. Gets around by: {p['mobility']}.")


def _requests(personas: list[dict], quests: list[dict]) -> list[tuple[str, dict]]:
    done = {(j["persona"], j["quest"]) for j in read_jsonl(JUDGMENTS)}
    out = []
    for p in personas:
        todo = [q for q in quests if (p["id"], q["qid"]) not in done]
        for k in range(0, len(todo), CHUNK):
            chunk = todo[k:k + CHUNK]
            prompt = (f"<persona>\n{_persona_text(p)}\n</persona>\n<cards>\n"
                      f"{json.dumps([card(p['id'], q) for q in chunk], ensure_ascii=False)}\n</cards>")
            out.append((f"{p['id']}--{k // CHUNK}", {
                "model": MODEL, "max_tokens": 8000,  # MODEL read at call time (--model overrides it)
                "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                "messages": [{"role": "user", "content": prompt}],
                "_meta": {"persona": p["id"], "quests": [q["qid"] for q in chunk]}}))
    return out


def _parse(meta: dict, message) -> list[dict]:
    if message.stop_reason != "end_turn":
        return []
    text = next((b.text for b in message.content if b.type == "text"), "{}")
    rows = []
    valid = set(meta["quests"])
    for j in json.loads(text).get("judgments", []):
        if j["id"] not in valid:
            continue
        pa = min(1.0, max(0.0, float(j["p_accept"])))
        ps = min(1.0 - pa, max(0.0, float(j["p_save"])))
        rows.append({"persona": meta["persona"], "quest": j["id"], "p_accept": pa, "p_save": ps,
                     "rating": int(j["rating"]), "model": message.model, "prompt_version": PROMPT_VERSION})
    return rows


def _append(rows: list[dict]) -> None:
    existing = read_jsonl(JUDGMENTS)
    write_jsonl(JUDGMENTS, existing + rows)
    print(f"{len(rows)} new judgments ({len(existing) + len(rows)} total)")


def judge(cmd: str, limit: int | None) -> None:
    client = anthropic.Anthropic()
    personas, (quests, _) = load_or_build(), load_catalog()
    if cmd == "collect":
        st = json.loads(BATCH_STATE.read_text())
        while (b := client.messages.batches.retrieve(st["batch_id"])).processing_status != "ended":
            print(f"{b.processing_status}: {b.request_counts.processing} processing, {b.request_counts.succeeded} done")
            time.sleep(60)
        rows = []
        for res in client.messages.batches.results(st["batch_id"]):
            if res.result.type == "succeeded":
                rows += _parse(st["meta"][res.custom_id], res.result.message)
        _append(rows)
        return
    reqs = _requests(personas, quests)[: limit or None]
    print(f"{len(personas)} personas × {len(quests)} quests → {len(reqs)} requests")
    if cmd == "submit":
        if BATCH_STATE.exists():
            st = json.loads(BATCH_STATE.read_text())
            if client.messages.batches.retrieve(st["batch_id"]).processing_status != "ended":
                raise SystemExit(f"batch {st['batch_id']} is still running; run `judge collect` instead of submitting again")
        batch = client.messages.batches.create(requests=[
            Request(custom_id=cid, params=MessageCreateParamsNonStreaming(**{k: v for k, v in p.items() if k != "_meta"}))
            for cid, p in reqs])
        SIM.mkdir(parents=True, exist_ok=True)
        BATCH_STATE.write_text(json.dumps({"batch_id": batch.id, "meta": {cid: p["_meta"] for cid, p in reqs}}))
        print(f"submitted {batch.id}; run `judge collect` later")
    else:  # sync smoke test, with server-side fallback on refusals
        rows = []
        for cid, p in reqs:
            params = {k: v for k, v in p.items() if k != "_meta"}
            if "haiku" in MODEL:  # no server-side refusal fallback on Haiku
                msg = client.messages.create(**params)
            else:
                msg = client.beta.messages.create(**params, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
            rows += _parse(p["_meta"], msg)
            print(f"{cid}: {msg.usage.input_tokens} in / {msg.usage.output_tokens} out")
        _append(rows)


# ---------------------------------------------------------------- offline sessions
def _uniform(*key) -> float:
    return int(hashlib.sha1("|".join(map(str, key)).encode()).hexdigest()[:12], 16) / 16 ** 12


def run(alphas=(0.1, 0.5, 1.0)) -> None:
    personas, (quests, _) = load_or_build(), load_catalog()
    J = {(j["persona"], j["quest"]): j for j in read_jsonl(JUDGMENTS)}
    personas = [p for p in personas if all((p["id"], q["qid"]) in J for q in quests)]
    if not personas:
        raise SystemExit("no persona has judgments for every quest yet; run `judge` first")
    data = to_device(load_yelp(), device())
    model = load_model(data)
    dev = data.text_emb.device
    texts = [f"{q['title']}. {q['hook']} " + " ".join(q["steps"]) for q in quests]
    temb = torch.from_numpy(embed_texts(texts, SIM)).float().to(dev)
    n = len(quests)
    feats = {"cat": torch.tensor([CATS.index(q["category"]) for q in quests], device=dev),
             "cost": torch.tensor([{"free": 0, "budget": 1, "splurge": 2}[q["price_tier"]] for q in quests], device=dev)}
    for k in ("setting", "group", "minutes", "effort"):  # unseen in Yelp training → keep "unknown" (see module doc)
        feats[k] = torch.full((n,), UNKNOWN[k], device=dev)
    with torch.no_grad():
        ivec = model.item_vectors(torch.arange(n, device=dev), feats, temb)
    cat_oh = torch.zeros(n, 12, device=dev)
    cat_oh[torch.arange(n), feats["cat"]] = 1

    def user_vec(p, hist):
        static = torch.zeros(1, 28, device=dev)
        for c in p["interests"]:
            static[0, CATS.index(c)] = 1 / len(p["interests"])
        static[0, 12 + {"free": 0, "budget": 1, "splurge": 2}[p["price_pref"]]] = 1.0
        if hist:
            idx = torch.tensor(hist, device=dev)
            text, iv = temb[idx].mean(0, keepdim=True), ivec[idx].mean(0, keepdim=True)
        else:
            text, iv = torch.zeros(1, temb.shape[1], device=dev), torch.zeros(1, ivec.shape[1], device=dev)
        with torch.no_grad():
            return (model.user_vectors(static, text, iv) @ ivec.T).squeeze(0).cpu().numpy()

    vecs = ivec.cpu().numpy()
    # (alpha, beta, crowd feature on, crowd prior weight)
    policies = ({"popularity": None, "two_tower": None} | {f"linucb_a{a}_b0.3": (a, 0.3, False, 0.0) for a in alphas}
                | {"linucb_a0.1_b0.0": (0.1, 0.0, False, 0.0)}
                | {f"linucb_crowd_a0.1_b0.3_p{w}": (0.1, 0.3, True, w) for w in (0.0, 0.5, 1.0, 2.0)})
    results, curves = {}, {}
    for name, ab in policies.items():
        pop = np.zeros(n)   # accepts so far, across personas (the crowd signal)
        imps = np.zeros(n)  # impressions so far, across personas
        cum = np.zeros(SESSIONS)
        totals = {"reward": 0.0, "oracle": 0.0, "accepts": 0, "shown": 0}
        cats_per_persona = []
        for p in personas:
            exp_r = np.array([J[(p["id"], q["qid"])]["p_accept"] * (1 + 0.1 * (J[(p["id"], q["qid"])]["rating"] - 3))
                              + 0.6 * J[(p["id"], q["qid"])]["p_save"] for q in quests])
            pool = np.ones(n, dtype=bool)
            hist, impressions, accepted_cats = [], np.zeros(n, dtype=int), set()
            bandit = LinUCB(alpha=ab[0], prior_crowd=ab[3]) if ab else None
            for s in range(SESSIONS):
                live = np.flatnonzero(pool)
                h = _uniform(p["id"], s, "hour")
                hour, weekend = (10 + 8 * h, True) if s % 3 == 2 else (17 + 5 * h, False)
                if name == "popularity":
                    order = live[np.lexsort((-np.array([quests[i]["quality"] or 3 for i in live]), -pop[live]))]
                    shown = list(order[:SHOWN])
                    ctx = None
                else:
                    tt = user_vec(p, hist)
                    if ab is None:
                        shown = list(live[np.argsort(-tt[live])][:SHOWN])
                        ctx = None
                    else:
                        g = pop.sum() / imps.sum() if imps.sum() >= 100 else 0.1
                        crowd = [crowd_score(pop[i], imps[i], g) if ab[2] else 0.0 for i in range(n)]
                        cands = [Candidate(quest_id=str(i), tt_score=float(tt[i]), category=quests[i]["category"],
                                           price_tier=quests[i]["price_tier"], effort=quests[i]["effort"],
                                           est_minutes=quests[i]["est_minutes"], distance_mi=distance_mi(p["id"], quests[i]),
                                           quality_blend=quests[i]["quality"], anywhere=quests[i]["anywhere"],
                                           item_vec=vecs[i], crowd=crowd[i]) for i in live]
                        picked = rerank(cands, bandit, hour, weekend, k=SHOWN, beta=ab[1])
                        shown = [int(c.quest_id) for c, _, _ in picked]
                        ctx = {int(c.quest_id): x for c, x, _ in picked}
                totals["oracle"] += float(np.sort(exp_r[live])[::-1][:SHOWN].sum())
                sess_r = 0.0
                for i in shown:
                    j = J[(p["id"], quests[i]["qid"])]
                    u = _uniform(p["id"], s, quests[i]["qid"])
                    sess_r += exp_r[i]
                    impressions[i] += 1
                    imps[i] += 1
                    if u < j["p_accept"]:
                        event, r = "complete", reward("complete", j["rating"])
                        pool[i] = False
                        hist.append(i)
                        pop[i] += 1
                        totals["accepts"] += 1
                        accepted_cats.add(quests[i]["category"])
                    elif u < j["p_accept"] + j["p_save"]:
                        event, r = "save", reward("save")
                    else:
                        event, r = ("ignored", 0.0) if impressions[i] >= 3 else (None, None)
                    if bandit is not None and event is not None:
                        bandit.update(ctx[i], r)
                totals["reward"] += sess_r
                totals["shown"] += len(shown)
                cum[s] += sess_r
            cats_per_persona.append(len(accepted_cats))
        P = len(personas)
        results[name] = {
            "avg_cumulative_reward": totals["reward"] / P, "avg_regret_vs_oracle": (totals["oracle"] - totals["reward"]) / P,
            "acceptance_rate": totals["accepts"] / max(totals["shown"], 1),
            "avg_categories_accepted": float(np.mean(cats_per_persona)),
        }
        curves[name] = (np.cumsum(cum) / P).tolist()
        print(f"{name:20s} reward={results[name]['avg_cumulative_reward']:.2f} regret={results[name]['avg_regret_vs_oracle']:.2f} "
              f"accept={results[name]['acceptance_rate']:.3f} cats={results[name]['avg_categories_accepted']:.2f}")
    _plot(curves)
    _write("e4_simulation.json", {"personas": len(personas), "quests": n, "sessions": SESSIONS, "shown_per_session": SHOWN,
                                  "simulator_model": sorted({j["model"] for j in J.values()}), "prompt_version": PROMPT_VERSION,
                                  "results": results, "cumulative_reward_curves": curves,
                                  "limitations": "Judgments are cached per persona × quest, so there are no within-session "
                                                 "effects (fatigue, novelty). Simulator validity check vs human judgments: pending."})


# ---------------------------------------------------------------- D3 validity check (human vs simulator)
def sim_action(j: dict) -> str:
    """The simulator's most likely action for a judgment."""
    probs = {"accept": j["p_accept"], "save": j["p_save"], "skip": 1.0 - j["p_accept"] - j["p_save"]}
    return max(probs, key=probs.get)


def validity_sample(n: int = VALIDITY_N, seed: int = 7) -> None:
    """Blind pairs for the labeling tool's "Simulator check" queue, stratified by the simulator's action so the
    sample isn't almost all skips (≈ n/3 each where possible). Deterministic for a given seed."""
    personas = {p["id"]: p for p in load_or_build()}
    quests = {q["qid"]: q for q in load_catalog()[0]}
    J = [j for j in read_jsonl(JUDGMENTS) if j["persona"] in personas and j["quest"] in quests]
    rng = np.random.default_rng(seed)
    buckets = {a: [j for j in J if sim_action(j) == a] for a in ("accept", "save", "skip")}
    picked, per = [], n // 3
    for a in ("accept", "save"):
        idx = rng.permutation(len(buckets[a]))[:per]
        picked += [buckets[a][i] for i in idx]
    rest = [j for j in J if j not in picked]  # skips fill the remainder (and any shortfall above)
    rest_skip = [j for j in rest if sim_action(j) == "skip"]
    picked += [rest_skip[i] for i in rng.permutation(len(rest_skip))[: n - len(picked)]]
    picked = [picked[i] for i in rng.permutation(len(picked))]
    rows = [{"pair_id": f"{j['persona']}|{j['quest']}", "persona": j["persona"], "quest": j["quest"],
             "persona_text": _persona_text(personas[j["persona"]]), "card": card(j["persona"], quests[j["quest"]])}
            for j in picked]
    write_jsonl(VALIDITY_PAIRS, rows)
    print(f"wrote {len(rows)} pairs to {VALIDITY_PAIRS} "
          f"(simulator actions: { {a: sum(sim_action(j) == a for j in picked) for a in buckets} })")


def validity_report(labeler: str = "phey") -> dict:
    J = {(j["persona"], j["quest"]): j for j in read_jsonl(JUDGMENTS)}
    labels = latest_labels(LABELS_DIR / labeler / "sim_validity.jsonl", "pair_id")
    if not labels:
        raise SystemExit("no human labels yet: label the 'Simulator check' queue in the labeling tool first")
    human, sim, h_ord, s_score, r_err = [], [], [], [], []
    for pid, lab in labels.items():
        j = J[tuple(pid.split("|", 1))]
        human.append(lab["action"]); sim.append(sim_action(j))
        h_ord.append({"skip": 0, "save": 1, "accept": 2}[lab["action"]])
        s_score.append(j["p_save"] + 2 * j["p_accept"])
        if lab.get("rating"):
            r_err.append(abs(lab["rating"] - j["rating"]))
    interested = lambda a: "yes" if a != "skip" else "no"  # noqa: E731
    from scipy.stats import spearmanr
    out = {"labeler": labeler, "pairs": len(human),
           "action_agreement": float(np.mean([a == b for a, b in zip(human, sim)])),
           "action_kappa": cohen_kappa(human, sim),
           "interest_agreement": float(np.mean([interested(a) == interested(b) for a, b in zip(human, sim)])),
           "interest_kappa": cohen_kappa([interested(a) for a in human], [interested(b) for b in sim]),
           "spearman_human_vs_sim_score": float(spearmanr(h_ord, s_score).statistic),
           "rating_mae": float(np.mean(r_err)) if r_err else None, "rating_pairs": len(r_err),
           "confusion_human_by_sim": {h: {s: sum(1 for a, b in zip(human, sim) if a == h and b == s)
                                          for s in ("accept", "save", "skip")} for h in ("accept", "save", "skip")}}
    _write("e4_simulator_validity.json", out)
    print(json.dumps(out, indent=2))
    return out


def _plot(curves: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6, 3.6))
    for name, ys in curves.items():
        ax.plot(range(1, len(ys) + 1), ys, label=name)
    ax.set_xlabel("session")
    ax.set_ylabel("cumulative expected reward (avg per persona)")
    ax.set_title("E4: simulated personas on the Durham catalog")
    ax.legend(fontsize=7)
    fig.tight_layout()
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / "e4_cumulative_reward.png", dpi=160)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    j = sub.add_parser("judge")
    j.add_argument("action", choices=["submit", "collect", "sync"])
    j.add_argument("--limit", type=int, default=None)
    j.add_argument("--model", default=MODEL)
    sub.add_parser("run")
    v = sub.add_parser("validity")
    v.add_argument("action", choices=["sample", "report"])
    v.add_argument("--labeler", default="phey")
    args = ap.parse_args()
    if args.cmd == "judge":
        globals()["MODEL"] = args.model
        judge(args.action, args.limit)
    elif args.cmd == "validity":
        validity_sample() if args.action == "sample" else validity_report(args.labeler)
    else:
        run()


if __name__ == "__main__":
    main()
