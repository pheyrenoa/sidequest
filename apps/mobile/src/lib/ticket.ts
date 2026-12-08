// AI-assisted: Claude Code (Opus 5.5). API card → QuestTicket props (labels from APP_BLUEPRINT.md §4.5).
import type { TicketQuest } from "@/components/QuestTicket";
import type { Card } from "@/lib/api";

const COST = { free: "Free", budget: "Under $20", splurge: "Splurge" } as const;
const GROUP: Record<string, string> = { solo: "Solo", friends: "With friends", any: "Any" };

export function toTicket(c: Card, by?: string): TicketQuest {
  return {
    no: String(c.serial_no ?? 0).padStart(4, "0"),
    title: c.title,
    hook: c.hook,
    min: c.est_minutes,
    xp: c.xp,
    cost: COST[c.price_tier] ?? c.price_tier,
    group: GROUP[c.group_size] ?? "Any",
    place: c.anywhere ? undefined : c.place_name ?? undefined,
    dist: c.distance_mi != null ? `${c.distance_mi.toFixed(1)} mi` : undefined,
    anywhere: c.anywhere,
    rating: c.log_count >= 1 && c.avg_rating ? c.avg_rating.toFixed(1) : null,
    by: by ?? (c.source === "ai" ? "Sidequest AI" : c.source === "catalog" ? "Sidequest" : "a local"),
    ai: c.source === "ai",
    coverUrl: null,
  };
}
