// AI-assisted: Claude Code (Opus 5.5). Shared controls with the mockup's exact values (SignIn/Post .btn, .btn2, .in, .lbl, .chip).
import type { ReactNode } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View, type TextInputProps, type ViewStyle } from "react-native";
import Svg, { Path } from "react-native-svg";

import { colors, fonts } from "@/theme/tokens";

export function PrimaryButton({ label, onPress, disabled, busy, style }:
  { label: string; onPress: () => void; disabled?: boolean; busy?: boolean; style?: ViewStyle }) {
  return (
    <Pressable onPress={onPress} disabled={disabled || busy} accessibilityRole="button"
      style={[ui.btn, (disabled || busy) && { opacity: 0.45 }, style]}>
      {busy ? <ActivityIndicator color="#FFFFFF" /> : <Text style={ui.btnText}>{label}</Text>}
    </Pressable>
  );
}

export function SecondaryButton({ label, onPress, style }: { label: string; onPress: () => void; style?: ViewStyle }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" style={[ui.btn2, style]}>
      <Text style={ui.btn2Text}>{label}</Text>
    </Pressable>
  );
}

export function Field({ label, error, hint, right, ...props }:
  TextInputProps & { label: string; error?: string | null; hint?: string; right?: ReactNode }) {
  return (
    <View style={{ marginTop: 18 }}>
      <Text style={ui.lbl}>{label}</Text>
      <View style={[ui.inWrap, error ? { borderColor: colors.danger, borderWidth: 2 } : null]}>
        <TextInput placeholderTextColor={colors.ink3} style={ui.in} {...props} />
        {right}
      </View>
      {error ? <Text style={ui.err}>{error}</Text> : hint ? <Text style={ui.hint}>{hint}</Text> : null}
    </View>
  );
}

export function Chip({ label, on, onPress }: { label: string; on?: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityState={{ selected: !!on }}
      style={[ui.chip, on && { backgroundColor: colors.primary }]}>
      <Text style={[ui.chipText, on && { color: "#FFFFFF" }]}>{label}</Text>
    </Pressable>
  );
}

export function BackButton({ onPress }: { onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityLabel="Back" style={ui.ib}>
      <Svg width={24} height={24} viewBox="0 0 24 24" fill="none" stroke={colors.ink} strokeWidth={2}
        strokeLinecap="round" strokeLinejoin="round"><Path d="m15 18-6-6 6-6" /></Svg>
    </Pressable>
  );
}

export const ui = StyleSheet.create({
  btn: { height: 52, borderRadius: 12, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
  btnText: { color: "#FFFFFF", fontFamily: fonts.bodySemi, fontSize: 16 },
  btn2: { height: 52, borderRadius: 12, backgroundColor: "#FFFFFF", borderWidth: 1.5, borderColor: colors.primary,
    alignItems: "center", justifyContent: "center" },
  btn2Text: { color: colors.primary, fontFamily: fonts.bodySemi, fontSize: 15 },
  lbl: { fontSize: 13, fontFamily: fonts.bodySemi, color: colors.ink, marginBottom: 8 },
  inWrap: { height: 52, borderRadius: 10, backgroundColor: colors.tint, paddingHorizontal: 14, flexDirection: "row",
    alignItems: "center", borderWidth: 2, borderColor: "transparent" },
  in: { flex: 1, fontFamily: fonts.body, fontSize: 16, color: colors.ink, height: "100%", outlineStyle: "none" } as never,
  err: { fontSize: 13, marginTop: 8, color: colors.danger, fontFamily: fonts.bodySemi },
  hint: { fontSize: 13, marginTop: 8, color: colors.ink2, fontFamily: fonts.body },
  chip: { height: 40, paddingHorizontal: 14, borderRadius: 10, backgroundColor: colors.tint, alignItems: "center",
    justifyContent: "center" },
  chipText: { fontSize: 14, fontFamily: fonts.bodySemi, color: colors.ink },
  ib: { width: 44, height: 44, alignItems: "center", justifyContent: "center", borderRadius: 22 },
  h1: { fontFamily: fonts.display, fontSize: 30, lineHeight: 36, color: colors.ink },
  sub: { marginTop: 10, fontSize: 16, lineHeight: 24, color: colors.ink2, fontFamily: fonts.body },
  h2: { fontSize: 17, fontFamily: fonts.bodyBold, color: colors.ink },
});
