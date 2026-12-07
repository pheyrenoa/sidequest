// AI-assisted: Claude Code; reviewed/modified by Phey.
// Entry: goes to the feed for now. Phase 6 adds the auth check (signed out → Landing S01).
import { Redirect } from "expo-router";

export default function Index() {
  return <Redirect href="/feed" />;
}
