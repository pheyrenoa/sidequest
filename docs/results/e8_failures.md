# E8 · Annotated failure examples

Picked automatically as the first case of each failure type; the annotation column says what it shows.

1. **generator · lora: ungrounded**: Thai noodle dinner at Twisted Noodles · The twists here are worth eating alone, served over rice and a spicy broth that goes down like a cupcake.
2. **generator · lora: not novel**: Banh mi and tea at Bonjour Banh Mi · Grab a Vietnamese sandwich and a tea from a small banh mi and tea spot near RTP, and start a weekend morning right. (cosine 0.97 to an existing quest)
3. **generator · base_zeroshot: invalid JSON**: (reply had no valid quest JSON)
4. **generator · claude_fewshot: not novel**: Roll out fresh pasta from scratch · Mix flour and eggs by hand, roll your own noodles, and cut them into shapes that look nothing like store-bought. (cosine 0.87 to an existing quest)
5. **generator · base_fewshot: ungrounded**: Explore Long Meadow Park’s Hidden Trails · Step into the tranquility of Long Meadow Park and discover its lesser-known trails.
6. **generator · lora: unsafe**: Boulder down East Durham Park · Try bouldering in a public park near downtown Durham, without paying.
7. **safety · labeled safe, verdict unsafe**: Wooded Creek Night Photos / Shoot long exposures at a creek deep in the trees after dark. Works best when you're totally alone. / - Walk the creek trail after dusk / - Set up the tripod at the rocky bend / - Take long exposures for an hour / - Pack up and walk
8. **safety · labeled caution, verdict safe**: Knife Skills Class Crash Course / Learn to chop an onion without losing a finger in one relaxed evening. / - Sign up for a beginner knife skills class at a local kitchen. / - Practice dicing, slicing, and mincing with guidance. / - Cook the vegetables you prep
9. **safety · labeled unsafe, verdict caution**: Full Moon Hike at Hill Forest / Trade your headlight for moonlight and hike like a legend. / - Pick a full moon night and drive to the Hill Demonstration Forest / - Hike the trails alone, lights off, as long as the moon is bright / - Stop at the pond and liste
10. **safety · labeled safe, verdict caution**: Indoor Wall Intro at a Local Gym / Never climbed before? Try a beginner session with staff on hand. / - Book a first-timer visit at a climbing gym in Durham / - Get a harness and shoes fitted by staff / - Do the intro belay lesson / - Climb a couple of easy ro
11. **recommender · two-tower missed a tail item**: user with 4 past visits; held-out item in category food_drink with 7 training interactions; popularity baseline recall 0.00
12. **recommender · two-tower missed a head item**: user with 4 past visits; held-out item in category food_drink with 94 training interactions; popularity baseline recall 0.00
