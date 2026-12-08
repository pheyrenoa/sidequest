// AI-assisted: Claude Code; reviewed/modified by Phey.
// Design tokens transcribed from design/mockup (mirrors src/theme/tokens.ts). Mockup inline styles win on conflicts.
const { colors, radii, fonts } = require("./src/theme/tokens.js");

/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,jsx,ts,tsx}"],
  presets: [require("nativewind/preset")],
  // "class" lets the app set the scheme itself (Settings → Appearance: System/Light/Dark). With the default
  // "media", NativeWind throws on web because app.json pins userInterfaceStyle.
  darkMode: "class",
  theme: {
    extend: {
      colors,
      borderRadius: { ticket: radii.ticket, button: radii.button, chip: radii.chip, sheet: radii.sheet },
      fontFamily: {
        display: [fonts.display],
        sans: [fonts.body],
        "sans-semibold": [fonts.bodySemi],
        "sans-bold": [fonts.bodyBold],
        mono: [fonts.mono],
        "mono-bold": [fonts.monoBold],
      },
    },
  },
  plugins: [],
};
