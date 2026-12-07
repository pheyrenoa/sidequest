// AI-assisted: Claude Code; reviewed/modified by Phey.
// Icons copied path-for-path from design/mockup (Ticket.dc.html, TabBar.dc.html), so they match the mockup exactly.
import Svg, { Circle, Path, Rect } from "react-native-svg";

import { colors } from "@/theme/tokens";

type P = { size?: number; color?: string; fill?: string };

export function ClockIcon({ size = 13, color = colors.primary }: P) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2.25} strokeLinecap="round">
      <Circle cx={12} cy={12} r={9} />
      <Path d="M12 7v5l3 2" />
    </Svg>
  );
}

/** Map pin: sun-yellow fill, primary outline, white center (blueprint `pin` token). */
export function PinIcon({ size = 15 }: P) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill={colors.pin} stroke={colors.primary} strokeWidth={1.75}
      strokeLinecap="round" strokeLinejoin="round">
      <Path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 0 1 16 0" />
      <Circle cx={12} cy={10} r={3} fill="#FFFFFF" />
    </Svg>
  );
}

export function GlobeIcon({ size = 14, color = colors.primary }: P) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2.25} strokeLinecap="round">
      <Circle cx={12} cy={12} r={9} />
      <Path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18" />
    </Svg>
  );
}

export function TicketTabIcon({ size = 24, color, fill = "none" }: P) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill={fill} stroke={color} strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round">
      <Path d="M3 7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v2a2 2 0 0 0 0 6v2a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-2a2 2 0 0 0 0-6z" />
      <Path d="M14 5v14" strokeDasharray="2 3" />
    </Svg>
  );
}

export function MapTabIcon({ size = 24, color, fill = "none" }: P) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill={fill} stroke={color} strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round">
      <Path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2z" />
      <Path d="M9 4v14M15 6v14" />
    </Svg>
  );
}

export function PassportTabIcon({ size = 24, color, fill = "none" }: P) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill={fill} stroke={color} strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round">
      <Rect x={5} y={3} width={14} height={18} rx={2} />
      <Circle cx={12} cy={10} r={3} />
      <Path d="M9 16h6" />
    </Svg>
  );
}
