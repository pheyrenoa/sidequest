// AI-assisted: Claude Code (Opus 5.5). Post a quest (design/mockup/Post.dc.html), simplified
// for the deadline: no photos. POST /v1/quests/publish runs the safety layers and the quality judge server-side.
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { BackButton, Chip, Field, PrimaryButton, ui } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { supabase } from "@/lib/supabase";
import { searchDurhamMap, searchKnownPlaces, type KnownPlace, type NewPlace, type PlaceHit } from "@/lib/placeSearch";
import { colors, fonts } from "@/theme/tokens";

type Result = { quest_id: string; status: string; safety: { label: string; reasons: string[] } };
const MINUTES = [30, 60, 90, 120, 180];
const PRICES = [["free", "Free"], ["budget", "Under $20"], ["splurge", "Splurge"]] as const;
const WHO = [["any", "Any"], ["solo", "Solo"], ["friends", "With friends"]] as const;
type ParentQuest = { id: string; title: string; steps: string[]; needs: string[]; anywhere: boolean; est_minutes: number;
  price_tier: "free" | "budget" | "splurge"; group_size: "any" | "solo" | "friends"; source: string;
  place: { id: string; name: string; address: string | null } | null; author: { username: string } | null };

export default function Post() {
  const [title, setTitle] = useState("");
  const [hook, setHook] = useState("");
  const [steps, setSteps] = useState(["", ""]);
  const [stepH, setStepH] = useState<number[]>([]); // text height per step, so long steps wrap onto more lines
  const [anywhere, setAnywhere] = useState(false);
  const [query, setQuery] = useState("");
  const params = useLocalSearchParams<{ place_id?: string; place_name?: string; place_address?: string; parent?: string }>();
  const [parent, setParent] = useState<ParentQuest | null>(null);
  // Spin-off step editing: one step at a time, kept only on Save.
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [draftH, setDraftH] = useState(22);
  const [matches, setMatches] = useState<KnownPlace[]>([]);
  const [mapHits, setMapHits] = useState<NewPlace[]>([]);
  const [searching, setSearching] = useState(false);
  const [place, setPlace] = useState<PlaceHit | null>(params.place_id && params.place_name
    ? { kind: "known", id: params.place_id, name: params.place_name, address: params.place_address ?? null } : null);
  const [needs, setNeeds] = useState("");
  const [minutes, setMinutes] = useState(60);
  const [price, setPrice] = useState<"free" | "budget" | "splurge">("free");
  const [who, setWho] = useState<"any" | "solo" | "friends">("any");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);

  // Spin-off: start from the original's steps, place and settings; the original's author gets credit.
  useEffect(() => {
    if (!params.parent) return;
    supabase.from("quests").select("id, title, steps, needs, anywhere, est_minutes, price_tier, group_size, source, " +
      "place:places(id, name, address), author:profiles!quests_author_id_fkey(username)").eq("id", params.parent).maybeSingle()
      .then(({ data }) => {
        const p = data as unknown as ParentQuest | null;
        if (!p) return;
        setParent(p);
        setSteps([...p.steps]);
        setAnywhere(p.anywhere);
        setNeeds((p.needs ?? []).join(", "));
        if (p.place) setPlace({ kind: "known", ...p.place });
        setMinutes(MINUTES.reduce((a, b) => (Math.abs(b - p.est_minutes) < Math.abs(a - p.est_minutes) ? b : a)));
        setPrice(p.price_tier);
        setWho(p.group_size);
      });
  }, [params.parent]);
  const credit = parent ? (parent.source === "user" && parent.author ? `@${parent.author.username}` : "Sidequest") : "";
  const isChanged = (i: number) => !parent || (steps[i] ?? "").trim() !== (parent.steps[i] ?? "").trim();
  const anyChange = !parent || steps.map((x) => x.trim()).filter(Boolean).length !== parent.steps.length ||
    steps.some((_, i) => isChanged(i));

  useEffect(() => {
    if (anywhere || place || query.trim().length < 2) { setMatches([]); setMapHits([]); return; }
    let live = true;
    const t = setTimeout(async () => {
      setSearching(true);
      const known = await searchKnownPlaces(query);
      if (!live) return;
      setMatches(known);
      // Also look up the address on the map (OpenStreetMap), skipping places we already have.
      const fromMap = await searchDurhamMap(query);
      if (!live) return;
      const have = new Set(known.map((k) => k.name.toLowerCase()));
      setMapHits(fromMap.filter((m) => !have.has(m.name.toLowerCase())));
      setSearching(false);
    }, 450);
    return () => { live = false; clearTimeout(t); };
    return () => clearTimeout(t);
  }, [query, anywhere, place]);

  const cleanSteps = steps.map((s) => s.trim()).filter(Boolean);
  // What still blocks publishing, in plain words (shown under the button).
  const missing = [
    title.trim().length < 5 && "a title (5+ characters)",
    hook.trim().length < 10 && "a hook (10+ characters)",
    (cleanSteps.length < 1 || !cleanSteps.every((s) => s.length >= 3)) && "steps of 3+ characters",
    !anywhere && !place && "a place (or choose Anywhere)",
    !anyChange && "at least one changed step",
    editing !== null && "save or cancel your step edit",
  ].filter(Boolean) as string[];
  const valid = missing.length === 0;

  async function publish() {
    setBusy(true);
    setError(null);
    try {
      const r = await api<Result>("/v1/quests/publish", { method: "POST", body: JSON.stringify({
        title: title.trim(), hook: hook.trim(), steps: cleanSteps, anywhere, parent_quest_id: parent?.id ?? null,
        place_id: !anywhere && place?.kind === "known" ? place.id : null,
        new_place: !anywhere && place?.kind === "new" ? { name: place.name, address: place.address, lat: place.lat, lng: place.lng } : null,
        needs: anywhere ? needs.split(",").map((n) => n.trim()).filter(Boolean) : [],
        est_minutes: minutes, price_tier: price, group_size: who, setting: "either", tags: [],
      }) });
      setResult(r);
    } catch (e) {
      if (e instanceof ApiError && e.code === "spinoff_unchanged") {
        setError("Change at least one step to make it your own spin-off.");
      } else if (e instanceof ApiError && e.code === "unsafe_content") {
        setError("This quest can't be posted: our safety check found something risky (like trespassing, climbing, or drinking as the goal). Change those steps and try again.");
      } else setError(e instanceof Error ? e.message : "Couldn't post the quest.");
    } finally {
      setBusy(false);
    }
  }

  if (result) {
    const review = result.status === "in_review";
    return (
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg, padding: 20 }}>
        <View style={{ maxWidth: 480, width: "100%", alignSelf: "center", flex: 1, justifyContent: "center" }}>
          <Text style={ui.h1}>{review ? "Sent for a quick review" : parent ? "Your spin-off is live" : "Your quest is live"}</Text>
          {parent && !review && <Text style={[ui.sub, { marginTop: 6 }]}>Credited to {credit} as a spin-off of "{parent.title}".</Text>}
          <Text style={ui.sub}>{review
            ? "Our safety check wants a person to look at it first. It goes live once a moderator approves it."
            : "It passed the safety check and is now in people's feeds."}</Text>
          <PrimaryButton label={review ? "Back to feed" : "See your quest"} style={{ marginTop: 28 }}
            onPress={() => review ? router.replace("/feed") : router.replace({ pathname: "/quest/[id]", params: { id: result.quest_id } })} />
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
        <ScrollView keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ paddingHorizontal: 20, paddingBottom: 48, maxWidth: 480, width: "100%", alignSelf: "center" }}>
          <View style={{ marginLeft: -12, marginTop: 8 }}><BackButton onPress={() => router.canGoBack() ? router.back() : router.replace("/feed")} /></View>
          <Text style={[ui.h1, { marginTop: 8 }]}>{params.parent ? "Make a spin-off" : "Post a quest"}</Text>
          {parent ? (
            <View style={{ marginTop: 14, borderRadius: 14, backgroundColor: colors.primary, padding: 14, flexDirection: "row", gap: 12, alignItems: "flex-start" }}>
              <View style={{ width: 40, height: 40, borderRadius: 10, backgroundColor: colors.tint2, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ fontSize: 22, fontFamily: fonts.bodyBold, color: colors.primary }}>↳</Text>
              </View>
              <View style={{ flex: 1 }}>
                <Text style={{ fontFamily: fonts.mono, fontSize: 10, letterSpacing: 1, color: colors.line }}>SPINNING OFF</Text>
                <Text style={{ fontFamily: fonts.display, fontSize: 18, lineHeight: 23, color: "#FFFFFF" }}>{parent.title}</Text>
                <Text style={{ fontFamily: fonts.body, fontSize: 13, color: colors.line, marginTop: 4 }}>
                  {credit === "Sidequest" ? 'From Sidequest · your quest shows "Spin-off of" this one.' : `by ${credit} · ${credit} gets credit, and your quest shows "Spin-off of" this one.`}
                </Text>
              </View>
            </View>
          ) : <Text style={ui.sub}>Share something worth going out for.</Text>}

          <Field label={parent ? "Your title" : "Title"} value={title} onChangeText={setTitle} maxLength={60} placeholder="Sunset cones at Maple View" />
          <Field label="Hook" value={hook} onChangeText={setHook} maxLength={140} placeholder="One sentence that sells it" />

          <Text style={[ui.lbl, { marginTop: 18 }]}>Where</Text>
          <View style={{ flexDirection: "row", gap: 8 }}>
            <Chip label="A place" on={!anywhere} onPress={() => setAnywhere(false)} />
            <Chip label="Anywhere" on={anywhere} onPress={() => { setAnywhere(true); setPlace(null); }} />
          </View>
          {anywhere ? (
            <Field label="What you need (comma-separated)" value={needs} onChangeText={setNeeds} placeholder="Watermelon, ice, a friend" />
          ) : place ? (
            <Pressable onPress={() => { setPlace(null); setQuery(""); }} style={{ marginTop: 12, backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: colors.line, borderRadius: 14, padding: 14 }}>
              <Text style={{ fontFamily: fonts.bodySemi, fontSize: 15, color: colors.ink }}>{place.name}</Text>
              <Text style={{ fontFamily: fonts.body, fontSize: 13, color: colors.ink2, marginTop: 2 }}>{place.address ?? "Durham"} · tap to change</Text>
              {place.kind === "new" && <Text style={{ fontFamily: fonts.body, fontSize: 12, color: colors.primary, marginTop: 6 }}>New to Sidequest: you'll be the first to post a quest here.</Text>}
            </Pressable>
          ) : (
            <>
              <Field label="" value={query} onChangeText={setQuery} placeholder="Search Durham places" />
              {matches.map((m) => (
                <Pressable key={m.id} onPress={() => setPlace(m)} style={{ paddingVertical: 12, borderBottomWidth: 1, borderColor: colors.line }}>
                  <Text style={{ fontFamily: fonts.bodySemi, fontSize: 15, color: colors.ink }}>{m.name}</Text>
                  {m.address && <Text style={{ fontFamily: fonts.body, fontSize: 13, color: colors.ink2 }}>{m.address}</Text>}
                </Pressable>
              ))}
              {mapHits.length > 0 && (
                <Text style={{ fontFamily: fonts.bodyBold, fontSize: 12, color: colors.ink2, marginTop: 14, marginBottom: 2 }}>MORE IN DURHAM (FROM THE MAP)</Text>
              )}
              {mapHits.map((m, i) => (
                <Pressable key={`${m.lat},${m.lng},${i}`} onPress={() => setPlace(m)} style={{ paddingVertical: 12, borderBottomWidth: 1, borderColor: colors.line }}>
                  <Text style={{ fontFamily: fonts.bodySemi, fontSize: 15, color: colors.ink }}>{m.name}</Text>
                  <Text style={{ fontFamily: fonts.body, fontSize: 13, color: colors.ink2 }}>{m.address} · new place</Text>
                </Pressable>
              ))}
              {query.trim().length >= 3 && !searching && matches.length === 0 && mapHits.length === 0 && (
                <Text style={{ fontFamily: fonts.body, fontSize: 13, color: colors.ink2, marginTop: 10 }}>
                  No Durham place found. Try the street address, like "123 W Main St".
                </Text>
              )}
            </>
          )}

          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "baseline", marginTop: 22 }}>
            <Text style={ui.lbl}>Steps</Text>
            {parent && <Text style={{ fontFamily: fonts.body, fontSize: 12, color: anyChange ? colors.ink2 : colors.danger }}>Change at least one</Text>}
          </View>
          {parent && steps.map((s, i) => {
            const changed = isChanged(i);
            const added = i >= parent.steps.length;
            const startEdit = () => { setEditing(i); setDraft(s); setDraftH(22); };
            const cancel = () => {
              if (added && !s.trim()) setSteps(steps.filter((_, j) => j !== i)); // drop a new step that was never saved
              setEditing(null);
            };
            const save = () => {
              const t = draft.trim();
              setSteps(added && !t ? steps.filter((_, j) => j !== i) : steps.map((x, j) => (j === i ? t || x : x)));
              setEditing(null);
            };
            return (
              <View key={i} style={{ flexDirection: "row", alignItems: "flex-start", gap: 10, marginBottom: 10 }}>
                <View style={{ width: 26, height: 26, marginTop: 13, borderRadius: 13, backgroundColor: colors.tint2, alignItems: "center", justifyContent: "center" }}>
                  <Text style={{ fontFamily: fonts.monoBold, fontSize: 13, color: colors.primary }}>{i + 1}</Text>
                </View>
                <View style={{ flex: 1, borderRadius: 10, backgroundColor: colors.tint, padding: 14, gap: 10,
                  borderWidth: editing === i ? 2 : changed ? 1.5 : 0, borderColor: editing === i ? colors.primary : colors.perforation }}>
                  {editing === i ? (
                    <>
                      <TextInput value={draft} onChangeText={setDraft} maxLength={300} multiline scrollEnabled={false} autoFocus
                        onContentSizeChange={(e) => setDraftH(e.nativeEvent.contentSize.height)}
                        placeholder="Describe this step" placeholderTextColor={colors.ink3}
                        style={[ui.in, { height: Math.max(22, draftH), lineHeight: 22, paddingTop: 0, paddingBottom: 0, textAlignVertical: "top" }]} />
                      <View style={{ flexDirection: "row", gap: 8, justifyContent: "flex-end" }}>
                        <Pressable onPress={cancel} accessibilityRole="button" style={{ height: 36, paddingHorizontal: 14, borderRadius: 10, borderWidth: 1.5, borderColor: colors.primary, backgroundColor: "#FFFFFF", alignItems: "center", justifyContent: "center" }}>
                          <Text style={{ fontFamily: fonts.bodySemi, fontSize: 14, color: colors.primary }}>Cancel</Text>
                        </Pressable>
                        <Pressable onPress={save} accessibilityRole="button" disabled={!added && draft.trim().length < 3}
                          style={{ height: 36, paddingHorizontal: 16, borderRadius: 10, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center", opacity: !added && draft.trim().length < 3 ? 0.45 : 1 }}>
                          <Text style={{ fontFamily: fonts.bodySemi, fontSize: 14, color: "#FFFFFF" }}>Save</Text>
                        </Pressable>
                      </View>
                    </>
                  ) : (
                    <>
                      <View style={{ flexDirection: "row", gap: 8, alignItems: "flex-start" }}>
                        <Text style={{ flex: 1, fontFamily: fonts.body, fontSize: 15, lineHeight: 22, color: colors.ink }}>{s}</Text>
                        <Text style={{ fontSize: 11, fontFamily: fonts.bodyBold, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 2, overflow: "hidden",
                          backgroundColor: changed ? colors.primary : "#FFFFFF", color: changed ? "#FFFFFF" : colors.ink2 }}>
                          {added ? "New step" : changed ? "Your change" : "Original"}
                        </Text>
                      </View>
                      {editing === null && (
                        <View style={{ flexDirection: "row", gap: 16 }}>
                          <Pressable onPress={startEdit} hitSlop={6}><Text style={{ fontFamily: fonts.bodyBold, fontSize: 13, color: colors.primary }}>Edit</Text></Pressable>
                          {changed && !added && (
                            <Pressable onPress={() => setSteps(steps.map((x, j) => (j === i ? parent.steps[i] : x)))} hitSlop={6}>
                              <Text style={{ fontFamily: fonts.bodyBold, fontSize: 13, color: colors.ink2 }}>Restore original</Text>
                            </Pressable>
                          )}
                          {added && (
                            <Pressable onPress={() => setSteps(steps.filter((_, j) => j !== i))} hitSlop={6}>
                              <Text style={{ fontFamily: fonts.bodyBold, fontSize: 13, color: colors.danger }}>Remove</Text>
                            </Pressable>
                          )}
                        </View>
                      )}
                    </>
                  )}
                </View>
              </View>
            );
          })}
          {!parent && steps.map((s, i) => (
            <View key={i} style={{ flexDirection: "row", alignItems: "flex-start", gap: 10, marginBottom: 10 }}>
              <View style={{ width: 26, height: 26, marginTop: 13, borderRadius: 13, backgroundColor: colors.tint2, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ fontFamily: fonts.monoBold, fontSize: 13, color: colors.primary }}>{i + 1}</Text>
              </View>
              <View style={[ui.inWrap, { flex: 1, height: "auto", minHeight: 52, paddingVertical: 14, alignItems: "flex-start" }]}>
                <TextInput value={s} onChangeText={(t) => setSteps(steps.map((x, j) => (j === i ? t : x)))} maxLength={300}
                  multiline scrollEnabled={false} blurOnSubmit
                  onContentSizeChange={(e) => { const h = e.nativeEvent.contentSize.height; setStepH((prev) => { const n = [...prev]; n[i] = h; return n; }); }}
                  placeholder={i === 0 ? "Get there and get set up" : "The payoff"} placeholderTextColor={colors.ink3}
                  style={[ui.in, { height: Math.max(22, stepH[i] ?? 22), lineHeight: 22, paddingTop: 0, paddingBottom: 0, textAlignVertical: "top" }]} />
              </View>
            </View>
          ))}
          {steps.length < 5 && editing === null && (
            <Pressable onPress={() => { setSteps([...steps, ""]); if (parent) { setEditing(steps.length); setDraft(""); setDraftH(22); } }}
              style={{ height: 40, justifyContent: "center" }}>
              <Text style={{ fontFamily: fonts.bodyBold, color: colors.primary, fontSize: 14 }}>＋ Add a step</Text>
            </Pressable>
          )}

          <Text style={[ui.lbl, { marginTop: 18 }]}>Time</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {MINUTES.map((m) => <Chip key={m} label={m < 60 ? `${m} min` : `${m / 60} hr`} on={minutes === m} onPress={() => setMinutes(m)} />)}
          </View>
          <Text style={[ui.lbl, { marginTop: 18 }]}>Cost</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {PRICES.map(([k, l]) => <Chip key={k} label={l} on={price === k} onPress={() => setPrice(k)} />)}
          </View>
          <Text style={[ui.lbl, { marginTop: 18 }]}>Who</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {WHO.map(([k, l]) => <Chip key={k} label={l} on={who === k} onPress={() => setWho(k)} />)}
          </View>

          {error && <Text style={[ui.err, { marginTop: 20, fontSize: 14, lineHeight: 20 }]}>{error}</Text>}
          <PrimaryButton label={parent ? "Publish spin-off" : "Post quest"} onPress={publish} disabled={!valid} busy={busy} style={{ marginTop: 24 }} />
          {!valid && <Text style={[ui.hint, { textAlign: "center" }]}>To {parent ? "publish" : "post"}, add {missing.join(", ")}.</Text>}
          <Text style={{ fontFamily: fonts.body, fontSize: 12, color: colors.ink2, marginTop: 10, textAlign: "center" }}>
            Every quest goes through a safety check before it's posted.
          </Text>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
