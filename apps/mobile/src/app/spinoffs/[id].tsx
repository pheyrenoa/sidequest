// AI-assisted: Claude Code (Opus 5.5). All spin-offs of a quest (design/mockup/AllSpinoffs.dc.html).
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { QuestTicket } from "@/components/QuestTicket";
import { BackButton } from "@/components/ui";
import type { Card } from "@/lib/api";
import { supabase } from "@/lib/supabase";
import { toTicket } from "@/lib/ticket";
import { colors, fonts } from "@/theme/tokens";

type Row = Card & { author: { username: string } | null; place: { name: string } | null };
const COLS = "id, serial_no, title, hook, anywhere, place_id, est_minutes, price_tier, setting, group_size, source, xp, " +
  "avg_rating, log_count, category, cover_photo_id, author:profiles!quests_author_id_fkey(username), place:places(name)";

export default function AllSpinoffs() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [parent, setParent] = useState<string | null>(null);
  const [rows, setRows] = useState<Row[] | null>(null);

  useEffect(() => {
    (async () => {
      const [p, kids] = await Promise.all([
        supabase.from("quests").select("title").eq("id", id).maybeSingle(),
        supabase.from("quests").select(COLS).eq("parent_quest_id", id).eq("status", "published")
          .order("log_count", { ascending: false }).order("created_at", { ascending: false }),
      ]);
      setParent((p.data as { title: string } | null)?.title ?? "");
      setRows(((kids.data ?? []) as unknown as Row[]).map((r) => ({ ...r, place_name: r.place?.name ?? null, distance_mi: null })));
    })();
  }, [id]);

  const back = () => (router.canGoBack() ? router.back() : router.replace({ pathname: "/quest/[id]", params: { id } }));
  return (
    <SafeAreaView edges={["top"]} style={{ flex: 1, backgroundColor: colors.bg }}>
      <View style={{ height: 56, flexDirection: "row", alignItems: "center", paddingHorizontal: 6 }}>
        <BackButton onPress={back} />
        <Text pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, textAlign: "center", fontFamily: fonts.bodyBold, fontSize: 17, color: colors.ink }}>
          Spin-offs{rows ? ` · ${rows.length}` : ""}
        </Text>
      </View>
      <ScrollView contentContainerStyle={{ paddingHorizontal: 16, paddingTop: 4, paddingBottom: 32, gap: 12, maxWidth: 480, width: "100%", alignSelf: "center" }}>
        <Pressable onPress={back} style={{ flexDirection: "row", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <Text style={{ fontSize: 11, fontFamily: fonts.bodyBold, color: colors.primary, backgroundColor: colors.sun, borderRadius: 999,
            paddingHorizontal: 9, paddingVertical: 3, overflow: "hidden" }}>↳ Spin-offs of</Text>
          <Text style={{ fontFamily: fonts.bodyBold, fontSize: 13, color: colors.ink, flexShrink: 1 }}>{parent}</Text>
        </Pressable>
        {rows === null ? <ActivityIndicator color={colors.primary} style={{ marginTop: 24 }} /> : rows.length === 0 ? (
          <Text style={{ fontFamily: fonts.body, fontSize: 14, color: colors.ink2 }}>No spin-offs yet. Be the first.</Text>
        ) : rows.map((r) => (
          <QuestTicket key={r.id} q={{ ...toTicket(r, r.source === "user" && r.author ? `@${r.author.username}` : undefined), spin: true }}
            onPress={() => router.push({ pathname: "/quest/[id]", params: { id: r.id } })} />
        ))}
        <Pressable onPress={() => router.push({ pathname: "/post", params: { parent: id } })}
          style={{ height: 48, borderRadius: 12, backgroundColor: colors.primaryDeep, alignItems: "center", justifyContent: "center", marginTop: 4 }}>
          <Text style={{ fontFamily: fonts.bodyBold, fontSize: 15, color: "#FFFFFF" }}>Make your own spin-off</Text>
        </Pressable>
      </ScrollView>
    </SafeAreaView>
  );
}
