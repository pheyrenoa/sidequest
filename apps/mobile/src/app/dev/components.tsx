// AI-assisted: Claude Code; reviewed/modified by Phey.
// /dev/components: Phase 5 gallery (APP_BLUEPRINT.md §14). Renders each core component in every variant so it can be
// screenshotted next to design/mockup/{Ticket,TabBar,Carousel}.dc.html. Placeholder text only (no mockup people/quests).
import { Redirect, router } from "expo-router";
import { useRef } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { PhotoCarousel } from "@/components/PhotoCarousel";
import { QuestTicket, type TicketQuest } from "@/components/QuestTicket";
import { Sheet, type SheetRef } from "@/components/Sheet";
import { TabBarView } from "@/components/TabBar";
import { colors, fonts } from "@/theme/tokens";

const photo1 = require("../../../assets/dev/photo1.png");
const photo2 = require("../../../assets/dev/photo2.png");
const photo3 = require("../../../assets/dev/photo3.png");

const base: TicketQuest = {
  no: "0123", title: "Sample quest title", hook: "A one-line hook that sells the experience and wraps onto a second line to test clamping.",
  min: 60, xp: 30, cost: "Under $20", group: "Any", place: "Sample place name", dist: "0.8 mi", rating: "4.6", by: "@username",
};

const VARIANTS: { label: string; q: TicketQuest }[] = [
  { label: "With cover photo", q: { ...base, coverUrl: photo1 } },
  { label: "No photo (purple stub) · AI-made · New", q: { ...base, no: "0124", ai: true, isNew: true, by: "Sidequest AI", coverUrl: null } },
  { label: "Spin-off", q: { ...base, no: "0125", spin: true, title: "Sample spin-off title", coverUrl: photo2 } },
  { label: "Anywhere", q: { ...base, no: "0126", anywhere: true, place: undefined, dist: undefined, cost: "Free", group: "Solo", coverUrl: photo3 } },
  { label: "Long place name · no ratings yet", q: { ...base, no: "0127", place: "A very long place name that should truncate with an ellipsis", rating: null, coverUrl: null } },
];

export default function ComponentGallery() {
  const sheet = useRef<SheetRef>(null);
  if (!__DEV__) return <Redirect href="/feed" />;

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }} edges={["top"]}>
      <ScrollView contentContainerStyle={styles.page}>
        <View style={styles.header}>
          <Pressable onPress={() => router.back()} accessibilityLabel="Back"><Text style={styles.link}>‹ Back</Text></Pressable>
          <Text style={styles.h1}>Component gallery</Text>
        </View>

        <Text style={styles.h2}>QuestTicket</Text>
        {VARIANTS.map(({ label, q }) => (
          <View key={label} style={styles.block}>
            <Text style={styles.caption}>{label}</Text>
            <QuestTicket q={q} onPress={() => {}} />
          </View>
        ))}

        <Text style={styles.h2}>TabBar</Text>
        {(["feed", "explore", "passport"] as const).map((k) => (
          <View key={k} style={styles.block}>
            <Text style={styles.caption}>{k} active</Text>
            <View style={styles.bleed}><TabBarView active={k} /></View>
          </View>
        ))}

        <Text style={styles.h2}>PhotoCarousel</Text>
        <PhotoCarousel photos={[{ uri: photo1 }, { uri: photo2 }, { uri: photo3 }, { uri: photo1 }]} />

        <Text style={styles.h2}>Sheet</Text>
        <Pressable style={styles.button} onPress={() => sheet.current?.present()} accessibilityRole="button">
          <Text style={styles.buttonText}>Open sheet</Text>
        </Pressable>
      </ScrollView>

      <Sheet ref={sheet}>
        <Text style={styles.sheetTitle}>Sheet title</Text>
        <Text style={styles.sheetBody}>White, 24 px top radius, 36×4 handle, scrim backdrop. Drag down or tap outside to close.</Text>
        <Pressable style={[styles.button, { marginTop: 16 }]} onPress={() => sheet.current?.dismiss()}>
          <Text style={styles.buttonText}>Got it</Text>
        </Pressable>
      </Sheet>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  page: { padding: 16, paddingBottom: 48, gap: 14 },
  header: { gap: 4 },
  link: { fontFamily: fonts.bodyBold, fontSize: 15, color: colors.primary },
  h1: { fontFamily: fonts.display, fontSize: 22, lineHeight: 28, color: colors.ink },
  h2: { fontFamily: fonts.bodyBold, fontSize: 17, color: colors.ink, marginTop: 10 },
  block: { gap: 6 },
  caption: { fontFamily: fonts.mono, fontSize: 10, letterSpacing: 1, color: colors.ink2, textTransform: "uppercase" },
  bleed: { marginHorizontal: -16 },
  button: { height: 52, borderRadius: 12, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
  buttonText: { fontFamily: fonts.bodySemi, fontSize: 16, color: "#FFFFFF" },
  sheetTitle: { fontFamily: fonts.display, fontSize: 22, lineHeight: 28, color: colors.ink, marginTop: 4 },
  sheetBody: { fontFamily: fonts.body, fontSize: 15, lineHeight: 22, color: colors.ink2, marginTop: 6 },
});
