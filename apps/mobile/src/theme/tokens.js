// AI-assisted: Claude Code; reviewed/modified by Phey.
// Color, radius, shadow and font tokens (APP_BLUEPRINT.md §4.2–4.4, transcribed from design/mockup).
// Plain JS so tailwind.config.js can require it; typed re-export in tokens.d.ts.
const colors = {
  bg: "#FFFBEA",
  surface: "#FFFFFF",
  ticket: "#F2EBF7",
  ticketLine: "#E4D9EE",
  ticketDash: "#D6C6E6",
  perforation: "#C8A2C8",
  stubPlain: "#5B4592",
  stubText: "#EADCF5",
  tint: "#F2EBF7",
  tint2: "#EADCF5",
  line: "#E4D9EE",
  ink: "#231942",
  ink2: "#5D5277",
  ink3: "#8A80A3",
  primary: "#4E387E",
  primaryDeep: "#3C2A66",
  sun: "#FFE87C",
  pin: "#FFD84D",
  dot: "#E8B400",
  star: "#C99A06",
  starFill: "#FDD017",
  success: "#2F6B4C",
  successBg: "#E7F3EC",
  danger: "#B3261E",
  scrim: "rgba(35,25,66,0.42)",
  dotInactive: "#D9CFE6",
  counterBg: "rgba(35,25,66,0.72)",
};

const radii = { ticket: 14, card: 14, button: 12, chip: 10, sheet: 24, pill: 999 };

// Names registered by useFonts in src/theme/fonts.ts (@expo-google-fonts).
const fonts = {
  display: "Fraunces_600SemiBold",
  body: "Inter_400Regular",
  bodySemi: "Inter_600SemiBold",
  bodyBold: "Inter_700Bold",
  mono: "SpaceMono_400Regular",
  monoBold: "SpaceMono_700Bold",
};

module.exports = { colors, radii, fonts };
