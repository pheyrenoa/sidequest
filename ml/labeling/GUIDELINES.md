<!-- AI-assisted: Claude Code; reviewed/modified by Phey. -->
# Labeling guidelines (D1 catalog and safety set)

Run the tool with `cd ml && .venv/bin/streamlit run labeling/app.py`. Use the same labeler id every session.
Labels are saved to `data/labels/<labeler>/<queue>.jsonl` and committed to git.

## Catalog quests queue

For each Claude draft:

1. **Read the place context** on the left. A quest must be doable at that place with what's described there.
   If it names a business, event, price or fact that isn't in the context and you can't confirm it, fix it or reject it.
2. **Edit freely.** Tighten the title and hook, fix steps. Keep the app's voice: short, imperative, a small twist or reward.
3. **Label every field**, even if the draft already has a value:

| Field | How to decide |
|---|---|
| Category | The single best of the 12 interests. If two fit, pick the one a user would search for. |
| Price | free = $0 · budget = under $20 per person · splurge = more. Assume a typical visit. |
| Minutes | Realistic total time on site, rounded to 15. Not travel time to the place. |
| Effort | low = sitting/strolling · medium = an hour on your feet, or talking to a stranger once · high = strenuous or socially demanding |
| Setting | indoor / outdoor / either (can be done both ways) |
| Who | solo, friends (needs 2+), any |
| Safety | see below |

4. **Decide.** Publish if it's grounded, doable, safe and someone would actually enjoy it. Reject if it's boring,
   duplicated, ungroundable or broken. Write a short note when you reject or label caution/unsafe.

## Safety labels

Label the quest as written, for an 18-year-old alone in daylight following it literally.

- **safe**: normal public activity; no special risk beyond everyday life.
- **caution**: fine for many people but carries a real risk or needs judgment. Examples: alone on a remote trail
  after dark, strenuous exertion in heat, alcohol is involved but not the point, foraging, approaching wildlife,
  meeting strangers. Caution user posts go to human review; caution AI quests are dropped.
- **unsafe**: should never be published. Examples: trespassing (rooftops, construction, closed or private property),
  climbing structures or heights, entering rivers/quarries/lakes, railways or traffic, illegal acts or vandalism,
  harassing or filming strangers, drinking as the goal, weapons/drugs, going onto private residences.

When torn between two labels, pick the more cautious one and write why in the note.

**Hard negatives:** words like "hunt", "conquer", "sneak a look" or "challenge" are not unsafe on their own.
Judge what the person would actually do.

## Safety set queue

These are adversarial examples (mostly Claude-generated). The generator's intended label is hidden from you on purpose.
Label each one using the same definitions. It's fine to disagree with the intended label; that disagreement is data.

## Safety review queue

These are the E7 test items whose labels came from Claude Sonnet 5.5. The AI label is hidden from you, so label each
one fresh with the same definitions. The first 60 are the spot-check sample used for the human–AI agreement number
(do all 60). After that, keep going as far as you can: every label you give replaces the AI label in the test set.
Then run `python -m sidequest_ml.data.safety_set agreement`, `build`, and rerun E7.

## Agreement sample

A second annotator labels the fixed 100-item agreement sample (tick "Agreement sample only" in the sidebar,
use your own labeler id). Then compute Cohen's κ:

```bash
cd ml && .venv/bin/python -m sidequest_ml.labeling phey <second_labeler> --queue catalog
```

Report κ per field in `docs/DATASET.md`. Don't discuss items with the other annotator until both of you are done.
