// AI-assisted: Claude Code (Opus 5.5). S12 Why this quest? (APP_BLUEPRINT.md §S12, design/mockup/Why.dc.html).
// Reasons are the positive θᵢ·xᵢ terms of the user's LinUCB model for this recommendation (GET /v1/explain).
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { ActivityIndicator, Pressable, Text, View } from "react-native";

import { PrimaryButton, SecondaryButton } from "@/components/ui";
import { api, logEvent, type Reason } from "@/lib/api";
import { feedStore } from "@/lib/feedStore";
import { colors, fonts } from "@/theme/tokens";

const ICON: Record<string, string> = { taste: "♥", rating: "★", category: "◆", interest: "✦", time: "◷", price: "$",
  distance: "⌖", new: "✧", fresh: "✧", done: "↺" };

export default function Why() {
  const { rec, quest, title } = useLocalSearchParams<{ rec: string; quest: string; title?: string }>();
  const [reasons, setReasons] = useState<Reason[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<{ reasons: Reason[] }>(`/v1/explain/${rec}?quest_id=${quest}`)
      .then((r) => setReasons(r.reasons))
      .catch((e) => setError(e.message));
  }, [rec, quest]);

  const close = () => (router.canGoBack() ? router.back() : router.replace("/feed"));
  return (
    <Pressable onPress={close} style={{ flex: 1, backgroundColor: colors.scrim, justifyContent: "flex-end" }}>
      <Pressable onPress={() => {}} style={{ backgroundColor: colors.bg, borderTopLeftRadius: 24, borderTopRightRadius: 24, padding: 20, paddingBottom: 36, maxWidth: 520, width: "100%", alignSelf: "center" }}>
        <View style={{ alignSelf: "center", width: 40, height: 5, borderRadius: 3, backgroundColor: colors.dotInactive, marginBottom: 16 }} />
        <Text style={{ fontFamily: fonts.display, fontSize: 24, color: colors.ink }}>Why this quest?</Text>
        {title ? <Text style={{ fontFamily: fonts.body, fontSize: 15, color: colors.ink2, marginTop: 4 }}>{title}</Text> : null}
        <View style={{ marginTop: 18, gap: 12 }}>
          {!reasons && !error && <ActivityIndicator color={colors.primary} />}
          {error && <Text style={{ fontFamily: fonts.body, color: colors.danger }}>{error}</Text>}
          {reasons?.length === 0 && (
            <Text style={{ fontFamily: fonts.body, fontSize: 15, color: colors.ink2 }}>
              You're new here, so this is one of the quests people around Durham like most. Your picks will shape the next ones.
            </Text>
          )}
          {reasons?.map((r, i) => (
            <View key={i} style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
              <View style={{ width: 38, height: 38, borderRadius: 10, backgroundColor: colors.tint, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ fontSize: 16, color: colors.primary }}>{ICON[r.kind] ?? "•"}</Text>
              </View>
              <Text style={{ flex: 1, fontFamily: fonts.bodySemi, fontSize: 15, lineHeight: 21, color: colors.ink }}>{r.text}</Text>
            </View>
          ))}
        </View>
        <View style={{ flexDirection: "row", gap: 10, marginTop: 24 }}>
          <SecondaryButton label="Show fewer like this" style={{ flex: 1.3 }} onPress={() => {
            logEvent(quest, "dismiss", { rec_id: rec, position: feedStore.position(quest) });
            close();
          }} />
          <PrimaryButton label="Got it" onPress={close} style={{ flex: 1 }} />
        </View>
      </Pressable>
    </Pressable>
  );
}
