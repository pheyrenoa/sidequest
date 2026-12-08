// AI-assisted: Claude Code (Opus 5.5). Entry: signed out (or no username yet) → sign-in, otherwise the feed.
import { Redirect } from "expo-router";
import { ActivityIndicator, View } from "react-native";

import { useSession } from "@/lib/session";
import { colors } from "@/theme/tokens";

export default function Index() {
  const { session, profile, loading } = useSession();
  if (loading) return <View style={{ flex: 1, backgroundColor: colors.bg }}><ActivityIndicator color={colors.primary} style={{ marginTop: 80 }} /></View>;
  return <Redirect href={session && profile ? "/feed" : "/sign-in"} />;
}
