// AI-assisted: Claude Code (Opus 5.5). Calls to the FastAPI service with the user's Supabase JWT.
import { supabase } from "@/lib/supabase";

const BASE = process.env.EXPO_PUBLIC_API_URL!;

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  const res = await fetch(BASE + path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init.headers ?? {}),
    },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = body?.error ?? {};
    throw new ApiError(res.status, e.code ?? "error", e.message ?? `Request failed (${res.status})`, e.details);
  }
  return body as T;
}

export type Card = {
  id: string; serial_no: number | null; title: string; hook: string; anywhere: boolean; place_id: string | null;
  place_name: string | null; est_minutes: number; price_tier: "free" | "budget" | "splurge"; setting: string;
  group_size: string; source: "user" | "ai" | "catalog"; xp: number; avg_rating: number | null; log_count: number;
  category: string | null; cover_photo_id: string | null; distance_mi: number | null;
};
export type FeedPage = { rec_id: string; model_version: string; items: Card[]; next_cursor: number | null };
export type Reason = { kind: string; text: string };

export function newKey(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

export function logEvent(questId: string, type: string, extra: Record<string, unknown> = {}) {
  return api("/v1/events", {
    method: "POST",
    body: JSON.stringify({ events: [{ quest_id: questId, type, idempotency_key: newKey(), ...extra }] }),
  }).catch(() => undefined); // events are best-effort; the feed still works without them
}
