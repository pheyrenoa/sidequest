// AI-assisted: Claude Code (Opus 5.5). Quest detail (design/mockup/Detail*.dc.html).
// Ticket · Where (or Anywhere note + What you need) · The quest steps · Why you're seeing this · sticky actions.
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { ActivityIndicator, Linking, Platform, Pressable, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { GlobeIcon, PinIcon } from "@/components/icons";
import { QuestTicket } from "@/components/QuestTicket";
import { BackButton, PrimaryButton, SecondaryButton } from "@/components/ui";
import { logEvent, type Card } from "@/lib/api";
import { feedStore } from "@/lib/feedStore";
import { useSession } from "@/lib/session";
import { supabase } from "@/lib/supabase";
import { toTicket } from "@/lib/ticket";
import { getStatus, rate, setStatus } from "@/lib/userQuests";
import { colors, fonts } from "@/theme/tokens";

type Parent = { id: string; title: string; source: string; author: { username: string } | null };
type Detail = Card & { steps: string[]; needs: string[]; author?: string | null;
  place?: { name: string; address: string | null } | null;
  parent_quest_id: string | null; changed_steps: number[] | null; spinoff_count: number; parent?: Parent | null };
const credit = (p: { source: string; author: { username: string } | null }) =>
  p.source === "user" && p.author ? `@${p.author.username}` : "Sidequest";

export default function QuestDetail() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [q, setQ] = useState<Detail | null>(null);
  const [state, setState] = useState<"idle" | "active" | "done">("idle");
  const [saved, setSaved] = useState(false);
  const [rating, setRating] = useState(0);
  const [failed, setFailed] = useState(false);
  const uid = useSession().session?.user.id;
  const recId = feedStore.recId();
  const position = feedStore.position(id);
  const ctx = recId && position != null ? { rec_id: recId, position } : {};

  useEffect(() => {
    (async () => {
      const { data, error } = await supabase.from("quests")
        .select("id, serial_no, title, hook, steps, needs, anywhere, place_id, est_minutes, price_tier, setting, group_size, source, xp, avg_rating, log_count, category, cover_photo_id, author:profiles!quests_author_id_fkey(username), place:places(name, address), parent_quest_id, changed_steps, spinoff_count, parent:parent_quest_id(id, title, source, author:profiles!quests_author_id_fkey(username))")
        .eq("id", id).maybeSingle();
      if (data) {
        const d = data as unknown as Detail & { author: { username: string } | null };
        const base = feedStore.get(id);
        setQ({ ...d, place_name: d.place?.name ?? null, distance_mi: base?.distance_mi ?? null,
          author: d.author?.username ?? null });
      } else {
        if (error) console.warn("quest load failed", error.message);
        setFailed(true);
      }
    })();
    logEvent(id, "open", ctx);
  }, [id]);

  // Restore the user's saved / in-progress state for this quest.
  useEffect(() => {
    if (!uid) return;
    getStatus(uid, id).then((r) => {
      if (r?.status === "active") setState("active");
      if (r?.status === "saved") setSaved(true);
    });
  }, [id, uid]);

  if (!q && failed) return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg, padding: 20 }}>
      <BackButton onPress={() => (router.canGoBack() ? router.back() : router.replace("/feed"))} />
      <Text style={{ marginTop: 24, fontSize: 16, color: colors.ink }}>This quest isn't available right now.</Text>
    </SafeAreaView>
  );
  if (!q) return <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}><ActivityIndicator color={colors.primary} style={{ marginTop: 80 }} /></SafeAreaView>;

  const by = q.source === "user" && q.author ? `@${q.author}` : undefined;
  const openMaps = () => {
    if (!q.place) return;
    const query = encodeURIComponent(`${q.place.name}, ${q.place.address ?? "Durham, NC"}`);
    const url = Platform.OS === "ios" ? `http://maps.apple.com/?q=${query}`
      : `https://www.google.com/maps/search/?api=1&query=${query}`;
    Linking.openURL(url);
  };

  return (
    <SafeAreaView edges={["top"]} style={{ flex: 1, backgroundColor: colors.bg }}>
      <View style={{ paddingHorizontal: 8, flexDirection: "row" }}><BackButton onPress={() => router.canGoBack() ? router.back() : router.replace("/feed")} /></View>
      <ScrollView contentContainerStyle={{ paddingHorizontal: 20, paddingBottom: 140, gap: 22, maxWidth: 480, width: "100%", alignSelf: "center" }}>
        {q.parent && (
          <Pressable onPress={() => router.push({ pathname: "/quest/[id]", params: { id: q.parent!.id } })}
            style={{ flexDirection: "row", alignItems: "center", gap: 10, backgroundColor: colors.tint, borderWidth: 1, borderColor: colors.line, borderRadius: 12, paddingVertical: 10, paddingHorizontal: 12 }}>
            <Text style={{ fontSize: 20, color: colors.primary, fontFamily: fonts.bodyBold }}>↳</Text>
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={{ fontFamily: fonts.mono, fontSize: 10, letterSpacing: 1, color: colors.ink2 }}>SPIN-OFF OF</Text>
              <Text style={{ fontSize: 13, lineHeight: 18, color: colors.ink2, fontFamily: fonts.body }}>
                <Text style={{ fontFamily: fonts.bodyBold, fontSize: 15, color: colors.ink }}>{q.parent.title}</Text> by {credit(q.parent)}
              </Text>
            </View>
            <Text style={{ fontSize: 20, color: colors.ink3 }}>›</Text>
          </Pressable>
        )}
        <QuestTicket q={{ ...toTicket(q, by), spin: !!q.parent_quest_id }} />

        <View>
          <Text style={st.h}>Where</Text>
          {q.anywhere || !q.place ? (
            <>
              <View style={{ flexDirection: "row", gap: 10, backgroundColor: colors.tint, borderRadius: 14, padding: 14 }}>
                <GlobeIcon size={18} />
                <Text style={{ flex: 1, fontFamily: fonts.body, fontSize: 14, lineHeight: 21, color: colors.ink }}>
                  <Text style={{ fontFamily: fonts.bodyBold }}>Anywhere</Text> · no location needed. A dorm kitchen, a friend's place, wherever you are.
                </Text>
              </View>
              {q.needs?.length > 0 && (
                <>
                  <Text style={[st.h, { fontSize: 15, marginTop: 16 }]}>What you need</Text>
                  <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                    {q.needs.map((n) => (
                      <View key={n} style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: colors.line, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 8 }}>
                        <Text style={{ fontFamily: fonts.bodySemi, fontSize: 14, color: colors.ink }}>{n}</Text>
                      </View>
                    ))}
                  </View>
                </>
              )}
            </>
          ) : (
            <>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
                <PinIcon size={20} />
                <Text style={{ fontFamily: fonts.bodySemi, fontSize: 15, color: colors.ink, flexShrink: 1 }}>{q.place.name}
                  {q.distance_mi != null && <Text style={{ fontFamily: fonts.body, color: colors.ink2 }}> · {q.distance_mi.toFixed(1)} mi</Text>}
                </Text>
              </View>
              {q.place.address && <Text style={{ fontFamily: fonts.body, fontSize: 14, color: colors.ink2, marginTop: 6 }}>{q.place.address}</Text>}
              <Pressable onPress={openMaps} style={{ marginTop: 12, height: 48, borderRadius: 14, backgroundColor: colors.tint, borderWidth: 1, borderColor: colors.line, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ fontFamily: fonts.bodySemi, fontSize: 14, color: colors.primary }}>Open in Maps ↗</Text>
              </Pressable>
            </>
          )}
        </View>

        <View>
          <Text style={st.h}>The quest</Text>
          {q.steps.map((s, i) => (
            <View key={i} style={{ flexDirection: "row", gap: 12, marginBottom: 12 }}>
              <View style={{ width: 26, height: 26, borderRadius: 13, backgroundColor: colors.tint2, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ fontFamily: fonts.monoBold, fontSize: 13, color: colors.primary }}>{i + 1}</Text>
              </View>
              <Text style={{ flex: 1, fontFamily: fonts.body, fontSize: 15, lineHeight: 22, color: colors.ink }}>{s}</Text>
              {q.parent_quest_id && (
                <Text style={{ fontSize: 10, fontFamily: fonts.bodyBold, color: colors.ink2, marginTop: 4 }}>
                  {(q.changed_steps ?? []).includes(i) ? "CHANGED" : "ORIGINAL"}
                </Text>
              )}
            </View>
          ))}
        </View>

        {recId && position != null && (
          <Pressable onPress={() => router.push({ pathname: "/why", params: { rec: recId, quest: q.id, title: q.title } })}
            style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: colors.line, borderRadius: 14, padding: 16, flexDirection: "row", alignItems: "center" }}>
            <View style={{ flex: 1 }}>
              <Text style={{ fontFamily: fonts.bodyBold, fontSize: 15, color: colors.ink }}>Why you're seeing this</Text>
              <Text style={{ fontFamily: fonts.body, fontSize: 13, color: colors.ink2, marginTop: 2 }}>See what the recommender weighed</Text>
            </View>
            <Text style={{ fontSize: 20, color: colors.ink3 }}>›</Text>
          </Pressable>
        )}

        <View style={{ backgroundColor: colors.tint, borderWidth: 1, borderColor: colors.line, borderRadius: 14, padding: 16, gap: 12 }}>
          <Text style={{ alignSelf: "flex-start", fontSize: 12, fontFamily: fonts.bodyBold, color: colors.primary, backgroundColor: colors.sun,
            borderRadius: 999, paddingHorizontal: 9, paddingVertical: 3, overflow: "hidden" }}>↳ Spin-offs</Text>
          <Text style={{ fontFamily: fonts.display, fontSize: 19, lineHeight: 24, color: colors.ink }}>
            {q.parent_quest_id ? "Want to change it up again?" : "Want to change it up?"}
          </Text>
          {q.spinoff_count > 0 && (
            <Pressable onPress={() => router.push({ pathname: "/spinoffs/[id]", params: { id: q.id } })}>
              <Text style={{ fontFamily: fonts.bodyBold, fontSize: 14, color: colors.primary }}>
                See {q.spinoff_count === 1 ? "1 spin-off" : `all ${q.spinoff_count} spin-offs`} ›
              </Text>
            </Pressable>
          )}
          <Pressable onPress={() => router.push({ pathname: "/post", params: { parent: q.id } })}
            style={{ height: 48, borderRadius: 12, backgroundColor: colors.primaryDeep, alignItems: "center", justifyContent: "center" }}>
            <Text style={{ fontFamily: fonts.bodyBold, fontSize: 15, color: "#FFFFFF" }}>Make your own spin-off</Text>
          </Pressable>
        </View>

        {q.source !== "user" && (
          <Text style={{ fontFamily: fonts.body, fontSize: 13, color: colors.ink2 }}>
            {q.source === "ai" ? "Written by Sidequest AI from what's near this place, then checked for safety." : "From the Sidequest catalog."}
          </Text>
        )}
      </ScrollView>

      <View style={{ position: "absolute", left: 0, right: 0, bottom: 0, backgroundColor: colors.bg, borderTopWidth: 1, borderColor: colors.line, padding: 16, paddingBottom: 28 }}>
        <View style={{ maxWidth: 480, width: "100%", alignSelf: "center" }}>
          {state === "done" ? (
            <Text style={{ textAlign: "center", fontFamily: fonts.bodyBold, color: colors.success, fontSize: 16 }}>Quest complete · +{q.xp} XP</Text>
          ) : state === "active" ? (
            <>
              <View style={{ flexDirection: "row", justifyContent: "center", gap: 6, marginBottom: 12 }}>
                {[1, 2, 3, 4, 5].map((n) => (
                  <Pressable key={n} onPress={() => setRating(n)} accessibilityLabel={`${n} stars`} hitSlop={4}>
                    <Text style={{ fontSize: 30, color: n <= rating ? colors.starFill : colors.dotInactive }}>★</Text>
                  </Pressable>
                ))}
              </View>
              <View style={{ flexDirection: "row", gap: 10 }}>
                <SecondaryButton label="Abandon" onPress={() => { logEvent(q.id, "abandon", ctx); if (uid) setStatus(uid, q.id, saved ? "saved" : null); setState("idle"); }} style={{ flex: 1 }} />
                <PrimaryButton label="Mark complete" disabled={!rating}
                  onPress={() => { logEvent(q.id, "complete", { ...ctx, value: rating }); if (uid) { setStatus(uid, q.id, "completed"); if (rating) rate(uid, q.id, rating); } setState("done"); }} style={{ flex: 1.4 }} />
              </View>
            </>
          ) : (
            <View style={{ flexDirection: "row", gap: 10 }}>
              <SecondaryButton label={saved ? "Saved" : "Save"} onPress={() => { logEvent(q.id, saved ? "unsave" : "save", ctx); if (uid) setStatus(uid, q.id, saved ? null : "saved"); setSaved(!saved); }} style={{ flex: 1 }} />
              <PrimaryButton label="Start quest" onPress={() => { logEvent(q.id, "accept", ctx); if (uid) setStatus(uid, q.id, "active"); setState("active"); }} style={{ flex: 1.4 }} />
            </View>
          )}
        </View>
      </View>
    </SafeAreaView>
  );
}

const st = { h: { fontFamily: fonts.bodyBold, fontSize: 17, color: colors.ink, marginBottom: 10 } } as const;
