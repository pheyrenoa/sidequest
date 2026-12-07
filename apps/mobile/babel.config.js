// AI-assisted: Claude Code; reviewed/modified by Phey.
// NativeWind v4 (className → styles). babel-preset-expo also configures the Reanimated/Worklets plugin.
module.exports = function (api) {
  api.cache(true);
  return {
    presets: [["babel-preset-expo", { jsxImportSource: "nativewind" }], "nativewind/babel"],
  };
};
