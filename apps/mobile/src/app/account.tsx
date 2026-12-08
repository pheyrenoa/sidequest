// AI-assisted: Claude Code (Opus 5.5). Minimal account screen (stand-in for S21/S26 at the deadline): who you are + sign out.
import { router } from "expo-router";
import { Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { BackButton, SecondaryButton, ui } from "@/components/ui";
import { useSession } from "@/lib/session";
import { supabase } from "@/lib/supabase";
import { colors } from "@/theme/tokens";

export default function Account() {
  const { profile, session } = useSession();
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <View style={{ paddingHorizontal: 20, maxWidth: 480, width: "100%", alignSelf: "center" }}>
        <View style={{ marginLeft: -12, marginTop: 8 }}><BackButton onPress={() => router.canGoBack() ? router.back() : router.replace("/feed")} /></View>
        <Text style={[ui.h1, { marginTop: 8 }]}>{profile?.display_name ?? "Your account"}</Text>
        <Text style={ui.sub}>@{profile?.username} · {session?.user.email}</Text>
        <SecondaryButton label="Sign out" style={{ marginTop: 28 }} onPress={async () => {
          await supabase.auth.signOut();
          router.replace("/sign-in");
        }} />
      </View>
    </SafeAreaView>
  );
}
