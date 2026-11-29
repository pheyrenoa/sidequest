// AI-assisted: Claude Code; reviewed/modified by Phey.
// TabBar: transcribed from design/mockup/TabBar.dc.html. 84 px tall including the safe area, white, 1 px top border.
// Active tab: primary color, a 28×3 primary bar above the icon, icon filled tint2. Inactive: ink2, outline icon.
import type { Tabs } from "expo-router";
import type { ComponentProps } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { MapTabIcon, PassportTabIcon, TicketTabIcon } from "@/components/icons";
import { colors, fonts } from "@/theme/tokens";

export type TabKey = "feed" | "explore" | "passport";
// Props Expo Router passes to a custom tab bar (derived so we don't depend on a navigation package directly).
type BottomTabBarProps = Parameters<NonNullable<ComponentProps<typeof Tabs>["tabBar"]>>[0];

const TABS: { key: TabKey; label: string; Icon: typeof TicketTabIcon }[] = [
  { key: "feed", label: "Feed", Icon: TicketTabIcon },
  { key: "explore", label: "Explore", Icon: MapTabIcon },
  { key: "passport", label: "Passport", Icon: PassportTabIcon },
];

/** Presentational bar (also used on the /dev/components screen). */
export function TabBarView({ active, onSelect, bottomInset = 22 }: {
  active: TabKey; onSelect?: (k: TabKey) => void; bottomInset?: number;
}) {
  return (
    <View style={[styles.bar, { height: 62 + bottomInset, paddingBottom: bottomInset }]} accessibilityRole="tablist">
      {TABS.map(({ key, label, Icon }) => {
        const on = key === active;
        const color = on ? colors.primary : colors.ink2;
        return (
          <Pressable key={key} style={styles.tab} onPress={() => onSelect?.(key)} accessibilityRole="tab"
            accessibilityState={{ selected: on }} accessibilityLabel={label}>
            <View style={[styles.indicator, { backgroundColor: on ? colors.primary : "transparent" }]} />
            <Icon size={24} color={color} fill={on ? colors.tint2 : "none"} />
            <Text style={[styles.label, { color }]}>{label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

/** Adapter for Expo Router <Tabs tabBar={...}> (SDK 58 API: emitter + navigateToTab). Mirrors the default bar:
 *  emit tabPress, and switch only if the tab isn't focused. Re-tapping the focused tab is left to the navigator,
 *  which pops its stack to the top (blueprint §7). */
export function TabBar({ state, emitter, navigateToTab, insets }: BottomTabBarProps) {
  const focusedKey = state.routes[state.index]?.key;
  const active = state.routes[state.index]?.name as TabKey;
  return (
    <TabBarView
      active={active}
      bottomInset={Math.max(insets.bottom, 22)}
      onSelect={(name) => {
        const route = state.routes.find((r: { name: string }) => r.name === name);
        if (!route) return;
        const event = emitter.emit({ type: "tabPress", target: route.key, canPreventDefault: true });
        if (route.key !== focusedKey && !event.defaultPrevented) navigateToTab(route.key);
      }}
    />
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: "row", backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.line },
  tab: { flex: 1, alignItems: "center", gap: 3, paddingTop: 8 },
  indicator: { width: 28, height: 3, borderRadius: 2 },
  label: { fontFamily: fonts.bodyBold, fontSize: 11 },
});
