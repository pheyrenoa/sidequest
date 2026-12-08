// AI-assisted: Claude Code (Opus 5.5). The signed-in user's quest state (user_quests) and ratings (logs).
// RLS limits every query here to the user's own rows.
import { supabase } from "@/lib/supabase";

export type QuestStatus = "saved" | "active" | "completed";

export async function getStatus(userId: string, questId: string) {
  const { data } = await supabase.from("user_quests").select("status, times_completed")
    .eq("user_id", userId).eq("quest_id", questId).maybeSingle();
  return data as { status: QuestStatus | "dismissed"; times_completed: number } | null;
}

export async function setStatus(userId: string, questId: string, status: QuestStatus | null) {
  if (status === null) {
    const { error } = await supabase.from("user_quests").delete().eq("user_id", userId).eq("quest_id", questId);
    if (error) console.warn("user_quests delete failed", error.message);
    return;
  }
  const now = new Date().toISOString();
  const row: Record<string, unknown> = { user_id: userId, quest_id: questId, status };
  if (status === "active") row.started_at = now;
  if (status === "completed") {
    const prev = await getStatus(userId, questId);
    row.completed_at = now;
    row.times_completed = (prev?.times_completed ?? 0) + 1;
  }
  const { error } = await supabase.from("user_quests").upsert(row, { onConflict: "user_id,quest_id" });
  if (error) console.warn("user_quests upsert failed", error.message);
}

/** A completion rating is a log row; a trigger updates the quest's avg_rating and log_count. */
export async function rate(userId: string, questId: string, rating: number) {
  const { error } = await supabase.from("logs").insert({ user_id: userId, quest_id: questId, rating });
  if (error) console.warn("log insert failed", error.message);
}
