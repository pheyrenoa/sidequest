// AI-assisted: Claude Code (Opus 5.5). Place search for posting a quest:
// 1) Sidequest's own places (name or address match), 2) any Durham address via OpenStreetMap's Nominatim geocoder,
// so people can post at a place nobody has a quest for (the API creates the place on publish).
import { supabase } from "@/lib/supabase";

export type KnownPlace = { kind: "known"; id: string; name: string; address: string | null };
export type NewPlace = { kind: "new"; name: string; address: string | null; lat: number; lng: number };
export type PlaceHit = KnownPlace | NewPlace;

// Durham County, roughly (lng/lat).
const VIEWBOX = "-79.11,36.24,-78.70,35.86";

export async function searchKnownPlaces(q: string, limit = 8): Promise<KnownPlace[]> {
  const term = q.trim().replace(/[%,()]/g, " ");
  if (term.length < 2) return [];
  const { data } = await supabase.from("places").select("id, name, address")
    .or(`name.ilike.%${term}%,address.ilike.%${term}%`).order("name").limit(limit * 3);
  const t = term.toLowerCase();
  const score = (n: string) => (n.toLowerCase().startsWith(t) ? 0 : n.toLowerCase().includes(t) ? 1 : 2);
  return ((data ?? []) as Omit<KnownPlace, "kind">[])
    .filter((p) => p.name.trim().length >= 2)
    .sort((a, b) => score(a.name) - score(b.name))
    .slice(0, limit)
    .map((p) => ({ kind: "known", ...p }));
}

type Nom = { lat: string; lon: string; name?: string; display_name: string;
  address?: { house_number?: string; road?: string; city?: string; town?: string } };

export async function searchDurhamMap(q: string, limit = 5): Promise<NewPlace[]> {
  const term = q.trim();
  if (term.length < 3) return [];
  const first = await nominatim(term, limit);
  // Bare street addresses often need the city to match.
  return first.length || /durham/i.test(term) ? first : nominatim(`${term}, Durham`, limit);
}

async function nominatim(term: string, limit: number): Promise<NewPlace[]> {
  const url = `https://nominatim.openstreetmap.org/search?format=jsonv2&addressdetails=1&bounded=1&countrycodes=us` +
    `&viewbox=${VIEWBOX}&limit=${limit}&q=${encodeURIComponent(term)}`;
  try {
    const res = await fetch(url, { headers: { Accept: "application/json", "User-Agent": "Sidequest-student-app" } });
    if (!res.ok) return [];
    const rows = (await res.json()) as Nom[];
    return rows.map((r) => {
      const a = r.address ?? {};
      const street = [a.house_number, a.road].filter(Boolean).join(" ");
      const city = a.city ?? a.town ?? "Durham";
      const name = (r.name || street || r.display_name.split(",")[0]).slice(0, 80);
      return { kind: "new" as const, name, address: (street ? `${street}, ${city}` : city).slice(0, 160),
        lat: Number(r.lat), lng: Number(r.lon) };
    }).filter((p, i, all) => p.name.length >= 2 &&
      all.findIndex((o) => o.name === p.name && o.address === p.address) === i);
  } catch {
    return [];
  }
}
