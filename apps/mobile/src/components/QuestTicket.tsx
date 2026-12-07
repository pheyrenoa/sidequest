// AI-assisted: Claude Code; reviewed/modified by Phey.
// QuestTicket: transcribed from design/mockup/Ticket.dc.html (APP_BLUEPRINT.md §4.5). Inline-style values are exact.
import { Image } from "expo-image";
import { useState } from "react";
import { Pressable, StyleSheet, Text, View, type LayoutChangeEvent } from "react-native";
import Svg, { Circle, Defs, Line, Pattern, Rect } from "react-native-svg";

import { ClockIcon, GlobeIcon, PinIcon } from "@/components/icons";
import { shadows } from "@/theme/shadows";
import { colors, fonts } from "@/theme/tokens";

export type TicketQuest = {
  no: string;             // ticket number, zero-padded ("0388")
  title: string;
  hook: string;
  min: number;            // est. minutes
  xp: number;
  cost: string;           // "Free" | "Under $20" | "Splurge"
  group: string;          // "Solo" | "With friends" | "Any"
  place?: string;         // place name (omit for Anywhere)
  dist?: string;          // "0.8 mi"
  anywhere?: boolean;
  rating?: string | null; // "4.6"; null/undefined = no ratings yet
  by: string;             // "@username" or "Sidequest AI"
  ai?: boolean;
  isNew?: boolean;
  spin?: boolean;
  coverUrl?: string | number | null; // URL, or a require()'d asset; null = purple stub
};

type Props = { q: TicketQuest; onPress?: () => void; disabled?: boolean };

export function QuestTicket({ q, onPress, disabled }: Props) {
  const [height, setHeight] = useState(176);
  const onLayout = (e: LayoutChangeEvent) => setHeight(Math.round(e.nativeEvent.layout.height));
  const badges = [q.ai && "AI-made", q.isNew && "New", q.spin && "↳ Spin-off"].filter(Boolean) as string[];

  return (
    <Pressable
      onPress={onPress}
      disabled={disabled || !onPress}
      accessibilityRole={onPress ? "link" : undefined}
      accessibilityLabel={q.title}
      style={({ pressed }) => [styles.ticket, shadows.ticket, pressed && { transform: [{ scale: 0.985 }] }]}
      onLayout={onLayout}
    >
      <View style={styles.body}>
        <View style={styles.headerRow}>
          <Text style={styles.admit}>ADMIT ONE · No.{q.no}</Text>
          <View style={styles.headerRight}>
            <View style={styles.minutes}>
              <ClockIcon size={13} />
              <Text style={styles.minutesText}>{q.min} min</Text>
            </View>
            <Text style={styles.xp}>+{q.xp} XP</Text>
          </View>
        </View>

        {badges.length > 0 && (
          <View style={styles.badges}>
            {badges.map((b) => (
              <Text key={b} style={[styles.badge, b === "New" && styles.badgeNew]}>{b}</Text>
            ))}
          </View>
        )}

        <Text style={styles.title}>{q.title}</Text>
        <Text style={styles.hook} numberOfLines={2}>{q.hook}</Text>

        {q.anywhere ? (
          <View style={styles.where}>
            <GlobeIcon size={14} />
            <Text style={styles.whereName}>Anywhere</Text>
            <Text style={styles.whereDist}>· no location needed</Text>
          </View>
        ) : (
          <View style={styles.where}>
            <PinIcon size={15} />
            <Text style={[styles.whereName, styles.shrink]} numberOfLines={1}>{q.place}</Text>
            {q.dist ? <Text style={styles.whereDist}>· {q.dist}</Text> : null}
          </View>
        )}

        <View style={styles.footer}>
          {/* 1 px dashed top border (RN can't dash a single side, so draw it) */}
          <Svg width="100%" height={1} style={styles.footerDash}>
            <Line x1="0" y1="0.5" x2="100%" y2="0.5" stroke={colors.ticketDash} strokeWidth={1} strokeDasharray="3 3" />
          </Svg>
          <Text style={styles.footerText}>{q.cost} · {q.group}</Text>
          <Text style={[styles.footerText, styles.shrink]} numberOfLines={1}>
            {q.rating ? (
              <>
                <Text style={{ color: colors.star }}>★</Text> <Text style={styles.rating}>{q.rating}</Text> ·{" "}
              </>
            ) : null}
            {q.by}
          </Text>
        </View>
      </View>

      <Perforation height={height} />

      {q.coverUrl ? (
        <Image source={q.coverUrl} style={styles.stub} contentFit="cover" accessibilityLabel="Cover photo" />
      ) : (
        <PlainStub height={height} />
      )}
    </Pressable>
  );
}

/** 2 px strip of lilac dashes (6 on, 5 off) with two 22 px punched notches, half outside top and bottom. */
function Perforation({ height }: { height: number }) {
  return (
    <View style={[styles.perf, { height }]}>
      <Svg width={2} height={height} style={StyleSheet.absoluteFill}>
        <Rect width={2} height={height} fill={colors.ticket} />
        <Line x1={1} y1={0} x2={1} y2={height} stroke={colors.perforation} strokeWidth={2} strokeDasharray="6 5" />
      </Svg>
      <View style={[styles.notch, { top: -11 }]} />
      <View style={[styles.notch, { bottom: -11 }]} />
    </View>
  );
}

/** No photo: deep-purple stub with a 12 px dot grid (10% white) and vertical "SIDEQUEST" reading bottom-to-top. */
function PlainStub({ height }: { height: number }) {
  return (
    <View style={[styles.stub, styles.plainStub]} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Svg width={104} height={height} style={StyleSheet.absoluteFill}>
        <Defs>
          <Pattern id="dots" width={12} height={12} patternUnits="userSpaceOnUse">
            <Circle cx={6} cy={6} r={1.5} fill="rgba(255,255,255,0.10)" />
          </Pattern>
        </Defs>
        <Rect width={104} height={height} fill="url(#dots)" />
      </Svg>
      <Text style={styles.stubText}>SIDEQUEST</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  ticket: { flexDirection: "row", width: "100%", minHeight: 176 },
  body: {
    flex: 1, minWidth: 0, backgroundColor: colors.ticket, borderWidth: 1, borderRightWidth: 0, borderColor: colors.ticketLine,
    borderTopLeftRadius: 14, borderBottomLeftRadius: 14, paddingTop: 11, paddingRight: 12, paddingBottom: 10, paddingLeft: 14,
    gap: 6,
  },
  headerRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 },
  admit: { fontFamily: fonts.mono, fontSize: 10, lineHeight: 12, letterSpacing: 1, color: colors.ink2 },
  headerRight: { flexDirection: "row", alignItems: "center", gap: 8, flexShrink: 0 },
  minutes: { flexDirection: "row", alignItems: "center", gap: 3 },
  minutesText: { fontFamily: fonts.bodyBold, fontSize: 12, color: colors.primary },
  xp: {
    fontFamily: fonts.bodyBold, fontSize: 11, color: colors.primary, backgroundColor: colors.sun, borderRadius: 999,
    paddingVertical: 2, paddingHorizontal: 7, overflow: "hidden",
  },
  badges: { flexDirection: "row", gap: 5, flexWrap: "wrap" },
  badge: {
    fontFamily: fonts.bodyBold, fontSize: 10, color: colors.primary, backgroundColor: colors.surface, borderRadius: 999,
    paddingVertical: 2, paddingHorizontal: 7, overflow: "hidden",
  },
  badgeNew: { backgroundColor: colors.sun },
  title: { fontFamily: fonts.display, fontSize: 19, lineHeight: 23, color: colors.ink },
  hook: { fontFamily: fonts.body, fontSize: 13, lineHeight: 18, color: colors.ink2 },
  where: { flexDirection: "row", alignItems: "center", gap: 4, minWidth: 0 },
  whereName: { fontFamily: fonts.bodySemi, fontSize: 13, lineHeight: 17, color: colors.ink },
  whereDist: { fontFamily: fonts.body, fontSize: 13, lineHeight: 17, color: colors.ink2, flexShrink: 0 },
  shrink: { flexShrink: 1 },
  footer: { marginTop: "auto", paddingTop: 7, flexDirection: "row", justifyContent: "space-between", gap: 8 },
  footerDash: { position: "absolute", top: 0, left: 0, right: 0 },
  footerText: { fontFamily: fonts.body, fontSize: 12, color: colors.ink2 },
  rating: { fontFamily: fonts.bodyBold, color: colors.ink },
  perf: { width: 2, position: "relative", zIndex: 1 },
  notch: { position: "absolute", left: -10, width: 22, height: 22, borderRadius: 11, backgroundColor: colors.bg },
  stub: { width: 104, borderTopRightRadius: 14, borderBottomRightRadius: 14, overflow: "hidden" },
  plainStub: { backgroundColor: colors.stubPlain, alignItems: "center", justifyContent: "center" },
  stubText: {
    fontFamily: fonts.monoBold, fontSize: 11, letterSpacing: 3, color: colors.stubText, width: 150, textAlign: "center",
    transform: [{ rotate: "-90deg" }],
  },
});
