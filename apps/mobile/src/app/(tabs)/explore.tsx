// AI-assisted: Claude Code (Opus 5.5). Explore (design/mockup/Explore.dc.html).
// Stylized map with numbered pins (quests grouped by area) · search · locate · post FAB ·
// bottom sheet with "On the map" | "Anywhere" lists. Real published quests only.
import { router, useFocusEffect } from "expo-router";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Text, TextInput, View, type LayoutChangeEvent } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Circle, G, Path } from "react-native-svg";

import { searchKnownPlaces, type KnownPlace } from "@/lib/placeSearch";
import { supabase } from "@/lib/supabase";
import { colors, fonts } from "@/theme/tokens";

type Row = {
  id: string; title: string; anywhere: boolean; est_minutes: number; price_tier: string; source: string;
  avg_rating: number | null; log_count: number; place_id: string | null; place_name: string | null; lng?: number; lat?: number;
};
const COST: Record<string, string> = { free: "Free", budget: "Under $20", splurge: "Splurge" };
const SHEET = 356;
const CELL = 64; // pin grouping grid, px

export default function ExploreScreen() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [tab, setTab] = useState<"map" | "any">("map");
  const [query, setQuery] = useState("");
  const [cluster, setCluster] = useState<string | null>(null);
  const [size, setSize] = useState({ w: 390, h: 760 });
  const insetTop = useSafeAreaInsets().top;

  useFocusEffect(useCallback(() => {
    (async () => {
      const [qs, pts] = await Promise.all([
        supabase.from("quests")
          .select("id, title, anywhere, est_minutes, price_tier, source, avg_rating, log_count, place_id, place:places(name)")
          .eq("status", "published").order("quality_blend", { ascending: false }).limit(300),
        supabase.rpc("quests_in_bbox", { min_lng: -79.3, min_lat: 35.8, max_lng: -78.6, max_lat: 36.3, lim: 500 }),
      ]);
      const where = new Map<string, { lng: number; lat: number }>(
        ((pts.data ?? []) as { id: string; lng: number; lat: number }[]).map((p) => [p.id, p]));
      setRows(((qs.data ?? []) as unknown as (Row & { place: { name: string } | null })[]).map((r) => ({
        ...r, place_name: r.place?.name ?? null, ...where.get(r.id),
      })));
    })();
  }, []));

  const q = query.trim().toLowerCase();
  // While searching, also offer Durham places that have no quest yet, so people can post the first one.
  const [openPlaces, setOpenPlaces] = useState<KnownPlace[]>([]);
  useEffect(() => {
    if (q.length < 2) { setOpenPlaces([]); return; }
    let live = true;
    const t = setTimeout(async () => {
      const hits = await searchKnownPlaces(q, 12);
      const withQuest = new Set((rows ?? []).map((r) => r.place_id));
      if (live) setOpenPlaces(hits.filter((p) => !withQuest.has(p.id)).slice(0, 8));
    }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [q, rows]);
  const match = (r: Row) => !q || r.title.toLowerCase().includes(q) || (r.place_name ?? "").toLowerCase().includes(q);
  const mapped = (rows ?? []).filter((r) => !r.anywhere && r.lng != null && match(r));
  const anywhere = (rows ?? []).filter((r) => r.anywhere && match(r));

  // Project quests onto the visible map area (between the search bar and the sheet) and group nearby ones.
  const pins = useMemo(() => {
    if (!mapped.length) return [];
    const lngs = mapped.map((r) => r.lng!), lats = mapped.map((r) => r.lat!);
    const [x0, x1, y0, y1] = [Math.min(...lngs), Math.max(...lngs), Math.min(...lats), Math.max(...lats)];
    const top = 90 + insetTop, bottom = size.h - SHEET - 40, left = 30, right = size.w - 90;
    const groups = new Map<string, { x: number; y: number; ids: string[] }>();
    for (const r of mapped) {
      const x = left + ((r.lng! - x0) / (x1 - x0 || 1)) * (right - left);
      const y = top + ((y1 - r.lat!) / (y1 - y0 || 1)) * (bottom - top);
      const key = `${Math.round(x / CELL)}:${Math.round(y / CELL)}`;
      const g = groups.get(key) ?? { x: 0, y: 0, ids: [] };
      g.x += x; g.y += y; g.ids.push(r.id);
      groups.set(key, g);
    }
    return [...groups].map(([key, g]) => ({ key, x: g.x / g.ids.length, y: g.y / g.ids.length, ids: g.ids }));
  }, [mapped, size, insetTop]);

  const inCluster = cluster ? new Set(pins.find((p) => p.key === cluster)?.ids ?? []) : null;
  const list = tab === "map" ? mapped.filter((r) => !inCluster || inCluster.has(r.id)) : anywhere;
  const onLayout = (e: LayoutChangeEvent) => setSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height });

  return (
    <View onLayout={onLayout} style={{ flex: 1, backgroundColor: "#F4EEE2", overflow: "hidden" }}>
      <Svg width="100%" height="100%" viewBox="0 0 390 844" preserveAspectRatio="xMidYMid slice" style={{ position: "absolute" }}>
        <G stroke="#FFFFFF" strokeWidth={7} fill="none" strokeLinecap="round">
          <Path d="M-10 300 L400 250" /><Path d="M-10 420 C120 400 260 440 400 410" /><Path d="M180 -10 L210 860" />
          <Path d="M60 -10 C90 300 40 600 110 860" /><Path d="M300 -10 C280 300 340 520 310 860" />
        </G>
        <G stroke="#FFFFFF" strokeWidth={3} fill="none">
          <Path d="M-10 180 L400 150" /><Path d="M-10 540 L400 520" /><Path d="M130 -10 L150 860" /><Path d="M250 -10 L240 860" />
        </G>
      </Svg>

      {pins.map((p) => (
        <Pressable key={p.key} accessibilityLabel={`${p.ids.length} quests here`}
          onPress={() => { setTab("map"); setCluster(cluster === p.key ? null : p.key); }}
          style={{ position: "absolute", left: p.x - 15, top: p.y - 15, width: 30, height: 30, borderRadius: 15,
            backgroundColor: cluster === p.key ? colors.primaryDeep : colors.primary, borderWidth: 2, borderColor: "#FFFFFF",
            alignItems: "center", justifyContent: "center", shadowColor: colors.ink, shadowOpacity: 0.25, shadowRadius: 6,
            shadowOffset: { width: 0, height: 2 }, transform: [{ scale: cluster === p.key ? 1.15 : 1 }] }}>
          <Text style={{ color: "#FFFFFF", fontFamily: fonts.bodyBold, fontSize: 12 }}>{p.ids.length}</Text>
        </Pressable>
      ))}

      <View style={{ position: "absolute", left: 16, right: 16, top: 16 + insetTop, height: 48, borderRadius: 999, backgroundColor: "#FFFFFF",
        shadowColor: colors.ink, shadowOpacity: 0.16, shadowRadius: 24, shadowOffset: { width: 0, height: 8 },
        flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 16 }}>
        <Svg width={20} height={20} viewBox="0 0 24 24" fill="none" stroke={colors.ink2} strokeWidth={2} strokeLinecap="round">
          <Circle cx={11} cy={11} r={7} /><Path d="m21 21-4.3-4.3" />
        </Svg>
        <TextInput value={query} onChangeText={(t) => { setQuery(t); setCluster(null); }} placeholder="Search quests in Durham"
          placeholderTextColor={colors.ink2} returnKeyType="search"
          style={{ flex: 1, height: "100%", fontFamily: fonts.body, fontSize: 15, color: colors.ink, outlineStyle: "none" } as never} />
      </View>

      <View style={{ position: "absolute", right: 16, bottom: SHEET + 12, gap: 12, alignItems: "center" }}>
        <Pressable accessibilityLabel="Show all quests" onPress={() => { setCluster(null); setQuery(""); }}
          style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: "#FFFFFF", alignItems: "center", justifyContent: "center",
            shadowColor: colors.ink, shadowOpacity: 0.16, shadowRadius: 8, shadowOffset: { width: 0, height: 2 } }}>
          <Svg width={20} height={20} viewBox="0 0 24 24" fill="none" stroke={colors.ink} strokeWidth={2} strokeLinecap="round">
            <Circle cx={12} cy={12} r={4} /><Path d="M12 2v3M12 19v3M2 12h3M19 12h3" />
          </Svg>
        </Pressable>
        <Pressable accessibilityLabel="Post a quest" onPress={() => router.push("/post")}
          style={{ width: 56, height: 56, borderRadius: 28, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center",
            shadowColor: colors.ink, shadowOpacity: 0.22, shadowRadius: 24, shadowOffset: { width: 0, height: 8 } }}>
          <Svg width={26} height={26} viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" strokeWidth={2.5} strokeLinecap="round">
            <Path d="M12 5v14M5 12h14" />
          </Svg>
        </Pressable>
      </View>

      <View style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: SHEET, backgroundColor: "#FFFFFF",
        borderTopLeftRadius: 24, borderTopRightRadius: 24, shadowColor: colors.ink, shadowOpacity: 0.12, shadowRadius: 24,
        shadowOffset: { width: 0, height: -4 }, paddingTop: 8, paddingHorizontal: 16, gap: 12 }}>
        <View style={{ alignSelf: "center", width: 36, height: 4, borderRadius: 2, backgroundColor: colors.line }} />
        <View style={{ flexDirection: "row", gap: 4, backgroundColor: colors.tint, borderRadius: 10, padding: 3 }}>
          {([["map", "On the map"], ["any", "Anywhere"]] as const).map(([k, label]) => (
            <Pressable key={k} onPress={() => setTab(k)} accessibilityRole="tab" accessibilityState={{ selected: tab === k }}
              style={{ flex: 1, height: 36, borderRadius: 8, alignItems: "center", justifyContent: "center",
                backgroundColor: tab === k ? "#FFFFFF" : "transparent" }}>
              <Text style={{ fontFamily: fonts.bodyBold, fontSize: 13, color: colors.ink }}>{label}</Text>
            </Pressable>
          ))}
        </View>
        {rows === null ? <ActivityIndicator color={colors.primary} style={{ marginTop: 24 }} /> : (
          <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={{ paddingBottom: 16 }}>
            {list.length === 0 && !(tab === "map" && openPlaces.length) && (
              <Text style={{ fontFamily: fonts.body, fontSize: 14, color: colors.ink2, paddingVertical: 16 }}>
                {q ? "No quests match that search." : "No quests here yet."}
              </Text>
            )}
            {list.map((r) => {
              const ai = r.source === "ai";
              const rated = r.log_count >= 1 && r.avg_rating != null;
              const sub = r.anywhere
                ? `Anywhere · ${r.est_minutes} min · ${COST[r.price_tier] ?? r.price_tier}`
                : `${r.place_name ?? "Durham"} · ${COST[r.price_tier] ?? r.price_tier}${ai ? " · AI-made" : ""}`;
              return (
                <Pressable key={r.id} onPress={() => router.push({ pathname: "/quest/[id]", params: { id: r.id } })}
                  style={{ minHeight: 58, flexDirection: "row", alignItems: "center", gap: 12, borderBottomWidth: 1, borderColor: colors.line, paddingVertical: 8 }}>
                  <View style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: r.anywhere ? "#9A6E9A" : ai ? "#C9A800" : colors.primary }} />
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Text numberOfLines={1} style={{ fontFamily: fonts.bodySemi, fontSize: 15, color: colors.ink }}>{r.title}</Text>
                    <Text numberOfLines={1} style={{ fontFamily: fonts.body, fontSize: 12, color: colors.ink2 }}>{sub}</Text>
                  </View>
                  <Text style={{ fontFamily: fonts.bodyBold, fontSize: 12, color: colors.primary, backgroundColor: colors.tint2,
                    borderRadius: 999, paddingHorizontal: 8, paddingVertical: 3, overflow: "hidden" }}>
                    {rated ? `★ ${Number(r.avg_rating).toFixed(1)}` : "New"}
                  </Text>
                </Pressable>
              );
            })}
            {tab === "map" && !inCluster && openPlaces.length > 0 && (
              <Text style={{ fontFamily: fonts.bodyBold, fontSize: 12, color: colors.ink2, marginTop: 14, marginBottom: 2 }}>NO QUEST HERE YET</Text>
            )}
            {tab === "map" && !inCluster && openPlaces.map((p) => (
              <Pressable key={p.id} onPress={() => router.push({ pathname: "/post", params: { place_id: p.id, place_name: p.name, place_address: p.address ?? "" } })}
                style={{ minHeight: 58, flexDirection: "row", alignItems: "center", gap: 12, borderBottomWidth: 1, borderColor: colors.line, paddingVertical: 8 }}>
                <View style={{ width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: colors.ink3 }} />
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Text numberOfLines={1} style={{ fontFamily: fonts.bodySemi, fontSize: 15, color: colors.ink }}>{p.name}</Text>
                  <Text numberOfLines={1} style={{ fontFamily: fonts.body, fontSize: 12, color: colors.ink2 }}>{p.address ?? "Durham"}</Text>
                </View>
                <Text style={{ fontFamily: fonts.bodyBold, fontSize: 12, color: "#FFFFFF", backgroundColor: colors.primary,
                  borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4, overflow: "hidden" }}>Post one</Text>
              </Pressable>
            ))}
          </ScrollView>
        )}
      </View>
    </View>
  );
}
