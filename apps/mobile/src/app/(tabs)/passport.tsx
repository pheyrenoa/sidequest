// AI-assisted: Claude Code (Opus 5.5). Passport (design/mockup/Passport.dc.html).
// Profile header + stats (profile_stats) · recent completed quests · Active | Saved | Done | Posted lists.
// Shows only the signed-in user's real data.
import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Circle, Path } from "react-native-svg";

import { useSession } from "@/lib/session";
import { supabase } from "@/lib/supabase";
import { colors, fonts } from "@/theme/tokens";

type Q = { id: string; title: string; anywhere: boolean; price_tier: string; source: string; status?: string;
  avg_rating: number | null; log_count: number; xp: number; created_at?: string; place: { name: string } | null };
type UQ = { status: "saved" | "active" | "completed"; started_at: string | null; completed_at: string | null; quest: Q };
type Stats = { followers: number; following: number; quests_done: number; xp: number; spinoffs_inspired: number };
type Seg = "Active" | "Saved" | "Done" | "Posted";

const COST: Record<string, string> = { free: "Free", budget: "Under $20", splurge: "Splurge" };
const QF = "id, title, anywhere, price_tier, source, status, avg_rating, log_count, xp, created_at, place:places(name)";
const day = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" }) : "";
const ago = (iso: string | null) => {
  if (!iso) return "";
  const d = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000);
  return d <= 0 ? "started today" : d === 1 ? "started yesterday" : `started ${d} days ago`;
};
const where = (q: Q) => (q.anywhere ? "Anywhere" : q.place?.name ?? "Durham");
const open = (id: string) => router.push({ pathname: "/quest/[id]", params: { id } });

export default function PassportScreen() {
  const { profile, session } = useSession();
  const uid = session?.user.id;
  const top = useSafeAreaInsets().top;
  const [seg, setSeg] = useState<Seg>("Active");
  const [stats, setStats] = useState<Stats | null>(null);
  const [mine, setMine] = useState<UQ[]>([]);
  const [posted, setPosted] = useState<Q[]>([]);
  const [myRatings, setMyRatings] = useState<Map<string, number>>(new Map());
  const [loading, setLoading] = useState(true);

  useFocusEffect(useCallback(() => {
    if (!uid) return;
    (async () => {
      const [st, uq, po, lg] = await Promise.all([
        supabase.rpc("profile_stats", { p_user: uid }),
        supabase.from("user_quests").select(`status, started_at, completed_at, quest:quests(${QF})`)
          .eq("user_id", uid).in("status", ["saved", "active", "completed"]).order("updated_at", { ascending: false }),
        supabase.from("quests").select(QF).eq("author_id", uid).order("created_at", { ascending: false }),
        supabase.from("logs").select("quest_id, rating, created_at").eq("user_id", uid).order("created_at", { ascending: true }),
      ]);
      const s = (st.data as Stats[] | null)?.[0];
      setStats(s ? { followers: Number(s.followers), following: Number(s.following), quests_done: Number(s.quests_done),
        xp: Number(s.xp), spinoffs_inspired: Number(s.spinoffs_inspired) } : null);
      setMine(((uq.data ?? []) as unknown as UQ[]).filter((r) => r.quest));
      setPosted((po.data ?? []) as unknown as Q[]);
      setMyRatings(new Map(((lg.data ?? []) as { quest_id: string; rating: number }[]).map((l) => [l.quest_id, l.rating])));
      setLoading(false);
    })();
  }, [uid]));

  const active = mine.filter((r) => r.status === "active");
  const saved = mine.filter((r) => r.status === "saved");
  const done = mine.filter((r) => r.status === "completed")
    .sort((a, b) => (b.completed_at ?? "").localeCompare(a.completed_at ?? ""));
  const counts: Record<Seg, number> = { Active: active.length, Saved: saved.length, Done: done.length, Posted: posted.length };
  const name = profile?.display_name ?? profile?.username ?? "";
  const since = session?.user.created_at
    ? new Date(session.user.created_at).toLocaleDateString("en-US", { month: "short", year: "numeric" }) : "";

  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <ScrollView stickyHeaderIndices={[1]} contentContainerStyle={{ paddingBottom: 26, paddingTop: top }}
        showsVerticalScrollIndicator={false}>
        <View style={{ paddingTop: 16, paddingHorizontal: 16, gap: 16 }}>
          {/* Header */}
          <View style={{ flexDirection: "row", alignItems: "flex-start", gap: 14 }}>
            <View style={{ width: 64, height: 64, borderRadius: 32, backgroundColor: colors.primary, alignItems: "center",
              justifyContent: "center", borderWidth: 3, borderColor: colors.tint2 }}>
              <Text style={{ color: "#FFFFFF", fontFamily: fonts.bodyBold, fontSize: 24 }}>{(name[0] ?? "?").toUpperCase()}</Text>
            </View>
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={{ fontFamily: fonts.display, fontSize: 22, lineHeight: 28, color: colors.ink }}>{name}</Text>
              <Text style={{ fontFamily: fonts.body, fontSize: 13, color: colors.ink2 }}>
                @{profile?.username}{since ? ` · since ${since}` : ""}
              </Text>
              <View style={{ flexDirection: "row", gap: 16, marginTop: 6 }}>
                {([["followers", stats?.followers], ["following", stats?.following]] as const).map(([k, v]) => (
                  <Text key={k} style={{ minHeight: 32, lineHeight: 32, fontSize: 14, fontFamily: fonts.body, color: colors.ink2 }}>
                    <Text style={{ fontFamily: fonts.bodyBold, color: colors.ink }}>{v ?? 0}</Text> {k}
                  </Text>
                ))}
              </View>
            </View>
            <Pressable onPress={() => router.push("/account")} accessibilityLabel="Settings"
              style={{ width: 44, height: 44, alignItems: "center", justifyContent: "center", marginTop: -8, marginRight: -8 }}>
              <Svg width={22} height={22} viewBox="0 0 24 24" fill="none" stroke={colors.ink} strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round">
                <Circle cx={12} cy={12} r={3} />
                <Path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
              </Svg>
            </Pressable>
          </View>

          {/* Stats */}
          <View style={{ flexDirection: "row", gap: 8 }}>
            {([["Quests done", stats?.quests_done, false], ["XP", stats?.xp, true], ["Spin-offs inspired", stats?.spinoffs_inspired, false]] as const)
              .map(([label, v, hi]) => (
                <View key={label} style={{ flex: 1, height: 64, borderRadius: 12, borderWidth: 1, borderColor: colors.line,
                  backgroundColor: hi ? colors.tint2 : "#FFFFFF", alignItems: "center", justifyContent: "center", gap: 2 }}>
                  <Text style={{ fontFamily: fonts.display, fontSize: 20, color: hi ? colors.primary : colors.ink }}>{v ?? 0}</Text>
                  <Text style={{ fontFamily: fonts.body, fontSize: 12, color: hi ? colors.primary : colors.ink2 }}>{label}</Text>
                </View>
              ))}
          </View>

          {/* Recent quests */}
          <View>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "baseline", marginBottom: 8 }}>
              <Text style={{ fontFamily: fonts.bodyBold, fontSize: 15, color: colors.ink }}>Recent quests</Text>
              <Text style={{ fontFamily: fonts.bodyBold, fontSize: 13, color: colors.primary }}>{done.length} done</Text>
            </View>
            {done.length === 0 ? (
              <Text style={{ fontFamily: fonts.body, fontSize: 14, color: colors.ink2 }}>Quests you complete show up here.</Text>
            ) : (
              <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginHorizontal: -16 }}
                contentContainerStyle={{ paddingHorizontal: 16, paddingTop: 2, paddingBottom: 6, gap: 10 }}>
                {done.slice(0, 10).map((r) => {
                  const mr = myRatings.get(r.quest.id);
                  return (
                    <Pressable key={r.quest.id} onPress={() => open(r.quest.id)} style={{ width: 128, backgroundColor: "#FFFFFF",
                      borderWidth: 1, borderColor: colors.line, borderRadius: 12, overflow: "hidden" }}>
                      <View accessibilityLabel="Quest photo" style={{ height: 96, backgroundColor: r.quest.anywhere ? "#9A6E9A" : colors.stubPlain }} />
                      <View style={{ paddingVertical: 8, paddingHorizontal: 10, gap: 2 }}>
                        <Text numberOfLines={2} style={{ fontFamily: fonts.bodyBold, fontSize: 13, lineHeight: 17, color: colors.ink }}>{r.quest.title}</Text>
                        <Text style={{ fontFamily: fonts.body, fontSize: 11, color: colors.ink2 }}>{day(r.completed_at)}{mr ? ` · ★${mr}` : ""}</Text>
                      </View>
                    </Pressable>
                  );
                })}
              </ScrollView>
            )}
          </View>
        </View>

        {/* Segments (sticky) */}
        <View style={{ backgroundColor: colors.bg, paddingTop: 16, paddingHorizontal: 16, paddingBottom: 12 }}>
          <View style={{ flexDirection: "row", gap: 3, backgroundColor: colors.tint, borderRadius: 10, padding: 3 }}>
            {(["Active", "Saved", "Done", "Posted"] as Seg[]).map((k) => (
              <Pressable key={k} onPress={() => setSeg(k)} accessibilityRole="tab" accessibilityState={{ selected: seg === k }}
                style={{ flex: 1, height: 36, borderRadius: 8, alignItems: "center", justifyContent: "center",
                  backgroundColor: seg === k ? "#FFFFFF" : "transparent" }}>
                <Text style={{ fontFamily: fonts.bodyBold, fontSize: 12, color: colors.ink }}>{k} {counts[k]}</Text>
              </Pressable>
            ))}
          </View>
        </View>

        <View style={{ paddingHorizontal: 16, gap: 10 }}>
          {loading ? <ActivityIndicator color={colors.primary} style={{ marginTop: 16 }} /> : (
            <>
              {seg === "Active" && active.map((r) => (
                <View key={r.quest.id} style={[st.row, { flexDirection: "column", alignItems: "stretch", gap: 10, borderColor: colors.primary, borderWidth: 1.5 }]}>
                  <Pressable onPress={() => open(r.quest.id)} style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
                    <View style={[st.icon, { backgroundColor: colors.tint2 }]}>
                      <Svg width={18} height={18} viewBox="0 0 24 24" fill={colors.primary}><Path d="M8 5v14l11-7z" /></Svg>
                    </View>
                    <View style={{ flex: 1 }}>
                      <Text style={st.title}>{r.quest.title}</Text>
                      <Text style={st.sub}>{where(r.quest)} · {ago(r.started_at)}</Text>
                    </View>
                  </Pressable>
                  <View style={{ flexDirection: "row", gap: 8 }}>
                    <Pressable onPress={() => open(r.quest.id)} style={[st.btn, { backgroundColor: "#FFFFFF", borderWidth: 1.5, borderColor: colors.primary }]}>
                      <Text style={{ fontFamily: fonts.bodySemi, fontSize: 14, color: colors.primary }}>View quest</Text>
                    </Pressable>
                    <Pressable onPress={() => open(r.quest.id)} style={[st.btn, { backgroundColor: colors.primary }]}>
                      <Text style={{ fontFamily: fonts.bodySemi, fontSize: 14, color: "#FFFFFF" }}>Mark complete</Text>
                    </Pressable>
                  </View>
                </View>
              ))}

              {seg === "Posted" && (
                <Pressable onPress={() => router.push("/post")} style={[st.row, { borderStyle: "dashed", borderColor: colors.perforation, justifyContent: "center" }]}>
                  <Text style={{ fontFamily: fonts.bodyBold, fontSize: 14, color: colors.primary }}>{posted.length ? "+ Post another" : "+ Post a quest"}</Text>
                </Pressable>
              )}

              {seg === "Saved" && saved.map((r) => (
                <Item key={r.quest.id} id={r.quest.id} icon="★" title={r.quest.title}
                  sub={`${where(r.quest)} · ${COST[r.quest.price_tier] ?? r.quest.price_tier}${r.quest.source === "ai" ? " · AI-made" : ""}`}
                  tag={r.quest.log_count >= 1 && r.quest.avg_rating != null ? Number(r.quest.avg_rating).toFixed(1) : ""} tc={colors.ink2} />
              ))}
              {seg === "Done" && done.map((r) => {
                const mr = myRatings.get(r.quest.id);
                return <Item key={r.quest.id} id={r.quest.id} icon="✓" bg={colors.tint2} title={r.quest.title}
                  sub={`${where(r.quest)} · ${day(r.completed_at)}`} tag={mr ? `You ★${mr}` : `+${r.quest.xp} XP`} tc={colors.success} />;
              })}
              {seg === "Posted" && posted.map((q) => {
                const live = q.status === "published";
                const sub = live
                  ? (q.log_count >= 1 ? `★ ${Number(q.avg_rating).toFixed(1)} · ${q.log_count} completion${q.log_count === 1 ? "" : "s"}` : `${where(q)} · no completions yet`)
                  : `Submitted ${day(q.created_at)}`;
                const tag = live ? "Live" : q.status === "in_review" ? "In review" : q.status === "rejected" ? "Not approved" : (q.status ?? "");
                return <Item key={q.id} id={q.id} icon="Q" bg={colors.primary} fc="#FFFFFF" title={q.title} sub={sub} tag={tag}
                  tc={live ? colors.success : q.status === "in_review" ? "#8A6D00" : colors.ink2} />;
              })}

              {counts[seg] === 0 && seg !== "Posted" && (
                <Text style={{ fontFamily: fonts.body, fontSize: 14, color: colors.ink2, paddingVertical: 8 }}>
                  {seg === "Active" ? "No quest in progress. Start one from your feed." : seg === "Saved" ? "Quests you save show up here." : "Nothing completed yet."}
                </Text>
              )}
            </>
          )}
        </View>
      </ScrollView>
    </View>
  );
}

function Item({ id, icon, bg = colors.tint, fc, title, sub, tag, tc }:
  { id: string; icon: string; bg?: string; fc?: string; title: string; sub: string; tag: string; tc: string }) {
  return (
    <Pressable onPress={() => open(id)} style={st.row}>
      <View style={[st.icon, { backgroundColor: bg }]}>
        <Text style={{ fontFamily: fonts.bodyBold, fontSize: 16, color: fc ?? colors.primary }}>{icon}</Text>
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={st.title}>{title}</Text>
        <Text style={[st.sub, { marginTop: 2 }]}>{sub}</Text>
      </View>
      {!!tag && <Text style={{ fontFamily: fonts.bodyBold, fontSize: 12, color: tc }}>{tag}</Text>}
    </Pressable>
  );
}

const st = {
  row: { backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: colors.line, borderRadius: 12, paddingVertical: 12,
    paddingHorizontal: 14, flexDirection: "row", alignItems: "center", gap: 12 },
  icon: { width: 40, height: 40, borderRadius: 10, alignItems: "center", justifyContent: "center" },
  title: { fontFamily: fonts.display, fontSize: 16, lineHeight: 21, color: colors.ink },
  sub: { fontFamily: fonts.body, fontSize: 12, color: colors.ink2 },
  btn: { flex: 1, height: 42, borderRadius: 12, alignItems: "center", justifyContent: "center" },
} as const;
