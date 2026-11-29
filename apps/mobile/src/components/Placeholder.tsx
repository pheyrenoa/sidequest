// AI-assisted: Claude Code; reviewed/modified by Phey.
import { Link } from "expo-router";
import { Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

/** Temporary screen body until Phase 6. In development it links to the component gallery. */
export function Placeholder({ title, note }: { title: string; note: string }) {
  return (
    <SafeAreaView className="flex-1 bg-bg" edges={["top"]}>
      <View className="flex-1 items-center justify-center gap-2 px-4">
        <Text className="font-display text-[22px] text-ink">{title}</Text>
        <Text className="font-sans text-[14px] text-ink2">{note}</Text>
        {__DEV__ && (
          <Link href="/dev/components" className="mt-4 font-sans-bold text-[15px] text-primary">
            Open component gallery →
          </Link>
        )}
      </View>
    </SafeAreaView>
  );
}
