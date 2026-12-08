// AI-assisted: Claude Code (Opus 5.5). S10 Feed (APP_BLUEPRINT.md §S10, design/mockup/Feed.dc.html), wired to GET /v1/feed.
import { router } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, FlatList, Pressable, RefreshControl, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { QuestTicket } from "@/components/QuestTicket";
import { PrimaryButton, SecondaryButton } from "@/components/ui";
import { api, logEvent, type Card, type FeedPage } from "@/lib/api";
import { feedStore } from "@/lib/feedStore";
import { useSession } from "@/lib/session";
import { toTicket } from "@/lib/ticket";
import { colors, fonts } from "@/theme/tokens";

function greeting(d = new Date()) {
  const h = d.getHours();
  const part = h < 12 ? "morning" : h < 17 ? "afternoon" : "evening";
  const day = d.toLocaleDateString("en-US", { weekday: "long" });
  return { hello: `Good ${part}`, when: `${day} ${part} · Durham` };
}

export default function FeedScreen() {
  const { profile } = useSession();
  const [items, setItems] = useState<Card[]>([]);
  const [recId, setRecId] = useState<string | null>(null);
  const [cursor, setCursor] = useState<number | null>(0);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const seen = useRef(new Set<string>());

  const load = useCallback(async (from: number, replace: boolean) => {
    try {
      setError(null);
      const page = await api<FeedPage>(`/v1/feed?cursor=${from}`);
      feedStore.put(page.rec_id, page.items, from);
      setRecId(page.rec_id);
      setItems((prev) => (replace ? page.items : [...prev, ...page.items]));
      setCursor(page.next_cursor);
      page.items.forEach((c, i) => {
        if (!seen.current.has(c.id)) {
          seen.current.add(c.id);
          logEvent(c.id, "impression", { rec_id: page.rec_id, position: from + i });
        }
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't load your feed.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { load(0, true); }, [load]);

  const open = (c: Card) => router.push({ pathname: "/quest/[id]", params: { id: c.id } });
  const why = (c: Card) => recId && router.push({ pathname: "/why", params: { rec: recId, quest: c.id, title: c.title } });
  const g = greeting();
  const name = profile?.display_name?.split(" ")[0] ?? "";
  const [pick, ...rest] = items;

  const header = (
    <View>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingTop: 8 }}>
        <View style={{ flex: 1 }}>
          <Text style={{ fontFamily: fonts.display, fontSize: 22, color: colors.ink }}>{g.hello}{name ? `, ${name}` : ""}</Text>
          <Text style={{ fontFamily: fonts.body, fontSize: 14, color: colors.ink2, marginTop: 2 }}>{g.when}</Text>
        </View>
        <Pressable onPress={() => router.push("/account")} accessibilityLabel="Account"
          style={{ width: 34, height: 34, borderRadius: 17, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ color: "#FFFFFF", fontFamily: fonts.bodyBold, fontSize: 15 }}>{(name || profile?.username || "?")[0]?.toUpperCase()}</Text>
        </Pressable>
      </View>
      {error && (
        <View style={{ marginTop: 20, backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: colors.line, borderRadius: 14, padding: 16 }}>
          <Text style={{ fontFamily: fonts.bodyBold, fontSize: 15, color: colors.ink }}>Couldn't load your feed</Text>
          <Text style={{ fontFamily: fonts.body, fontSize: 14, color: colors.ink2, marginTop: 4 }}>{error}</Text>
          <SecondaryButton label="Try again" onPress={() => { setLoading(true); load(0, true); }} style={{ marginTop: 12, height: 44 }} />
        </View>
      )}
      {pick && (
        <View style={{ marginTop: 22 }}>
          <Text style={{ fontFamily: fonts.bodyBold, fontSize: 17, color: colors.ink, marginBottom: 12 }}>Today's pick</Text>
          <QuestTicket q={toTicket(pick)} onPress={() => open(pick)} />
          <View style={{ flexDirection: "row", gap: 10, marginTop: 12 }}>
            <PrimaryButton label="Start quest" onPress={() => open(pick)} style={{ flex: 1, height: 48 }} />
            <SecondaryButton label="ⓘ Why?" onPress={() => why(pick)} style={{ flex: 1, height: 48 }} />
          </View>
        </View>
      )}
      {rest.length > 0 && (
        <Text style={{ fontFamily: fonts.bodyBold, fontSize: 17, color: colors.ink, marginTop: 26, marginBottom: 12 }}>More for you</Text>
      )}
    </View>
  );

  const footer = (
    <View style={{ paddingBottom: 120 }}>
      {cursor != null && items.length > 0 && <ActivityIndicator color={colors.primary} style={{ marginVertical: 16 }} />}
      <Pressable onPress={() => router.push("/post")}
        style={{ marginTop: 16, borderRadius: 14, borderWidth: 1.5, borderStyle: "dashed", borderColor: colors.perforation,
          backgroundColor: colors.tint, padding: 18 }}>
        <Text style={{ fontFamily: fonts.display, fontSize: 18, color: colors.ink }}>Know something better nearby?</Text>
        <Text style={{ fontFamily: fonts.body, fontSize: 14, color: colors.ink2, marginTop: 4 }}>Post a quest, or spin off one you liked</Text>
      </Pressable>
    </View>
  );

  return (
    <SafeAreaView edges={["top"]} style={{ flex: 1, backgroundColor: colors.bg }}>
      {loading ? (
        <ActivityIndicator color={colors.primary} style={{ marginTop: 80 }} />
      ) : (
        <FlatList
          data={rest}
          keyExtractor={(c) => c.id}
          renderItem={({ item }) => <View style={{ marginBottom: 14 }}><QuestTicket q={toTicket(item)} onPress={() => open(item)} /></View>}
          ListHeaderComponent={header}
          ListFooterComponent={footer}
          onEndReached={() => cursor != null && load(cursor, false)}
          onEndReachedThreshold={0.4}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); seen.current.clear(); load(0, true); }} />}
          contentContainerStyle={{ paddingHorizontal: 20, maxWidth: 480, width: "100%", alignSelf: "center" }}
        />
      )}
      <Pressable onPress={() => router.push("/post")} accessibilityRole="button"
        style={{ position: "absolute", right: 20, bottom: 104, height: 52, paddingHorizontal: 20, borderRadius: 26,
          backgroundColor: colors.primary, flexDirection: "row", alignItems: "center", gap: 6,
          shadowColor: "#231942", shadowOpacity: 0.25, shadowRadius: 12, shadowOffset: { width: 0, height: 6 }, elevation: 6 }}>
        <Text style={{ color: "#FFFFFF", fontFamily: fonts.bodySemi, fontSize: 15 }}>＋ Post a quest</Text>
      </Pressable>
    </SafeAreaView>
  );
}
