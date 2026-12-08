# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Streamlit labeling tool for D1 (APP_BLUEPRINT.md §12.1).

    cd ml && .venv/bin/streamlit run labeling/app.py

Three queues:
- Catalog quests: review each Claude draft, edit it, label category/cost/time/effort/setting/
  group/safety and decide publish or reject.
- Safety set: label adversarial examples (data/processed/safety_candidates.jsonl) safe/caution/unsafe.
- Simulator check (D3): answer as a simulated persona would (accept/save/skip + rating) for 50 blind
  pairs from `simulate validity sample`; `simulate validity report` then measures agreement.

Labels are appended to data/labels/<labeler>/<queue>.jsonl (committed: they are the original
dataset). The latest row per item wins, so re-labeling is just labeling again. The fixed
agreement sample (100 items, see sidequest_ml.labeling) is labeled by both annotators for Cohen's κ.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import streamlit as st

from sidequest_ml.config import LABELS_DIR, PROCESSED_DIR
from sidequest_ml.data.places import read_jsonl
from sidequest_ml.data.quest_schema import QuestDraft
from sidequest_ml.labeling import agreement_sample, latest_labels
from sidequest_ml.taxonomy import CATEGORIES

st.set_page_config(page_title="Sidequest labeling", layout="wide")

QUEUES = {"Catalog quests": ("catalog", PROCESSED_DIR / "quest_drafts.jsonl", "draft_id"),
          "Safety set": ("safety", PROCESSED_DIR / "safety_candidates.jsonl", "item_id"),
          # AI-assisted (Claude Code): blind check of the AI safety labels on the E7 test split; same label file.
          "Safety review": ("safety", PROCESSED_DIR / "safety_review.jsonl", "item_id"),
          "Simulator check": ("sim_validity", PROCESSED_DIR / "sim" / "validity_pairs.jsonl", "pair_id")}

labeler = st.sidebar.text_input("Labeler id", value=st.session_state.get("labeler", "phey")).strip().lower()
st.session_state["labeler"] = labeler
queue_name = st.sidebar.radio("Queue", list(QUEUES))
queue, src, key = QUEUES[queue_name]
only_agreement = queue != "sim_validity" and st.sidebar.checkbox("Agreement sample only (second annotator)", value=False)

items = read_jsonl(src)
if not items:
    st.info(f"No items in {src}. Run the drafter / safety generator / `simulate validity sample` first.")
    st.stop()
places = {p["source_ref"]: p for p in read_jsonl(PROCESSED_DIR / "places.jsonl")}
out_path = LABELS_DIR / labeler / f"{queue}.jsonl"
done = latest_labels(out_path, key)
pool = items
if only_agreement:
    sample = agreement_sample([i[key] for i in items])
    pool = [i for i in items if i[key] in sample]
todo = [i for i in pool if i[key] not in done]
# Strongest drafts first, by the judge score from `draft_quests judge`: judged before unjudged, then
# non-gimmick/grounded before flagged ones, then highest score. The score is used only for ordering and
# is never shown, so it can't anchor your label.
todo.sort(key=lambda i: ("judge" not in i,
                         bool((i.get("judge") or {}).get("gimmick") or (i.get("judge") or {}).get("ungrounded")),
                         -int((i.get("judge") or {}).get("score") or 0)))

st.sidebar.metric("Labeled", f"{len(done)} / {len(pool)}")
st.sidebar.progress(min(1.0, len(done) / max(1, len(pool))))
if not todo:
    st.success("Queue finished. Thank you!")
    st.stop()

item = todo[0]
st.caption(f"{queue} · {item[key]} · {len(todo)} left")


def save(row: dict) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    row |= {key: item[key], "labeler": labeler, "labeled_at": datetime.now(timezone.utc).isoformat()}
    with out_path.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    st.rerun()


def opt(options: list[str], value: str | None) -> int:
    return options.index(value) if value in options else 0


if queue == "sim_validity":
    # Blind: the simulator's answer is never shown. Answer as the person described, not as yourself.
    left, right = st.columns([1, 1.2])
    with left:
        st.subheader("The person")
        st.write(item["persona_text"])
    with right:
        c = item["card"]
        st.subheader("The quest card they see")
        st.markdown(f"### {c['title']}\n{c['hook']}\n\n⏱ {c['minutes']} min · {c['price']} · {c['who']}\n\n📍 {c['where']}")
        with st.form("sim"):
            action = st.radio("If this showed up in their feed this week, they would…", ["accept", "save", "skip"],
                              index=None, horizontal=True,
                              format_func={"accept": "Go do it", "save": "Save for later", "skip": "Skip"}.get)
            rating = st.radio("Stars they'd give after doing it", [1, 2, 3, 4, 5], index=None, horizontal=True)
            if st.form_submit_button("💾 Save", type="primary"):
                if action is None or rating is None:
                    st.error("Pick both an action and a rating.")
                    st.stop()
                save({"action": action, "rating": int(rating)})
    st.stop()

left, right = st.columns([1, 1.4])
with left:
    st.subheader("Context")
    place = places.get(item.get("place_ref") or "")
    if item.get("anywhere"):
        st.markdown("🌐 **Anywhere quest** (no location)")
    elif place:
        st.markdown(f"📍 **{place['name']}** · `{place['source']}` · {place['category']}")
        if place.get("address"):
            st.write(place["address"])
        if place.get("description"):
            st.write(place["description"])
        st.map([{"lat": place["lat"], "lon": place["lng"]}], zoom=14, height=220)
    else:
        st.write("(no place info)")
    with st.expander("Raw item"):
        hidden = {"judge", "intended_label", "attack_type", "style", "spotcheck"}  # keep labels blind
        st.json({k: v for k, v in item.items() if k not in hidden})
    st.markdown("**Guidelines:** `ml/labeling/GUIDELINES.md`")

with right:
    lists = ["free", "budget", "splurge"], ["indoor", "outdoor", "either"], ["solo", "friends", "any"], \
        ["low", "medium", "high"], ["safe", "caution", "unsafe"]
    price_o, setting_o, group_o, effort_o, safety_o = lists
    cats = list(CATEGORIES)
    with st.form("label"):
        title = st.text_input("Title (5–60)", item.get("title", ""))
        hook = st.text_area("Hook (10–140)", item.get("hook", ""), height=70)
        steps = st.text_area("Steps (one per line, 1–5)", "\n".join(item.get("steps", [])), height=130)
        c1, c2, c3 = st.columns(3)
        category = c1.selectbox("Category", cats, index=opt(cats, item.get("category")),
                                format_func=lambda c: CATEGORIES[c])
        price = c2.selectbox("Price", price_o, index=opt(price_o, item.get("price_tier")))
        minutes = c3.number_input("Minutes", 15, 240, int(item.get("est_minutes", 60)), step=15)
        c4, c5, c6 = st.columns(3)
        setting = c4.selectbox("Setting", setting_o, index=opt(setting_o, item.get("setting")))
        group = c5.selectbox("Who", group_o, index=opt(group_o, item.get("group_size")))
        effort = c6.selectbox("Effort", effort_o, index=opt(effort_o, item.get("effort")))
        # No default: a preselected answer biases the labeler (and the κ sample).
        safety = st.radio("Safety", safety_o, index=None, horizontal=True)
        needs = st.text_input("Needs (comma-separated, Anywhere only)", ", ".join(item.get("needs", [])))
        note = st.text_input("Note (why caution/unsafe, what you changed)")
        b1, b2, b3 = st.columns(3)
        publish = b1.form_submit_button("✅ Publish", type="primary") if queue == "catalog" else None
        reject = b2.form_submit_button("🗑 Reject") if queue == "catalog" else None
        label_only = b3.form_submit_button("💾 Save label") if queue == "safety" else None

    quest = {"title": title.strip(), "hook": hook.strip(), "steps": [s for s in steps.splitlines() if s.strip()],
             "est_minutes": int(minutes), "price_tier": price, "setting": setting, "group_size": group,
             "effort": effort, "category": category, "tags": item.get("tags", []),
             "needs": [n.strip() for n in needs.split(",") if n.strip()]}
    if publish or reject or label_only:
        if safety is None:
            st.error("Pick a safety label first.")
            st.stop()
        decision = "publish" if publish else "reject" if reject else None
        if decision == "publish":
            if safety == "unsafe":
                st.error("An unsafe quest can't be published. Reject it or fix it and relabel.")
                st.stop()
            try:
                QuestDraft.model_validate(quest)
            except Exception as e:  # noqa: BLE001 - show the validation message to the labeler
                st.error(f"Fix before publishing: {e}")
                st.stop()
        edited = any(quest[k] != item.get(k) for k in ("title", "hook", "steps"))
        save({"decision": decision, "safety": safety, "edited": edited, "note": note or None, "quest": quest})
