// AI-assisted: Claude Code; reviewed/modified by Phey.
import { Platform, type ViewStyle } from "react-native";

// CSS box/drop shadows from the mockup, converted for iOS (shadow*), Android (elevation) and web (boxShadow).
function shadow(y: number, blur: number, opacity: number, elevation: number): ViewStyle {
  return Platform.select<ViewStyle>({
    web: { boxShadow: `0 ${y}px ${blur}px rgba(35,25,66,${opacity})` } as ViewStyle,
    android: { elevation },
    default: { shadowColor: "#231942", shadowOffset: { width: 0, height: y }, shadowOpacity: opacity, shadowRadius: blur / 2 },
  })!;
}

export const shadows = {
  ticket: shadow(2, 6, 0.1, 2),   // 0 2px 6px rgba(35,25,66,.10)
  fab: shadow(8, 24, 0.22, 8),    // 0 8px 24px rgba(35,25,66,.22)
  sheet: shadow(-8, 24, 0.18, 12), // 0 -8px 24px rgba(35,25,66,.18)
};
