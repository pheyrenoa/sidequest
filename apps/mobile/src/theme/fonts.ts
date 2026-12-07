// AI-assisted: Claude Code; reviewed/modified by Phey.
import { Fraunces_600SemiBold } from "@expo-google-fonts/fraunces";
import { Inter_400Regular, Inter_600SemiBold, Inter_700Bold } from "@expo-google-fonts/inter";
import { SpaceMono_400Regular, SpaceMono_700Bold } from "@expo-google-fonts/space-mono";
import { useFonts } from "expo-font";

/** Loads the mockup fonts (Fraunces, Inter, Space Mono). Returns true once they're ready. */
export function useAppFonts(): boolean {
  const [loaded] = useFonts({
    Fraunces_600SemiBold, Inter_400Regular, Inter_600SemiBold, Inter_700Bold, SpaceMono_400Regular, SpaceMono_700Bold,
  });
  return loaded;
}
