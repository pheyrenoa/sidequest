// AI-assisted: Claude Code (Opus 5.5). Cards seen in the feed, so the detail screen can open instantly.
import type { Card } from "@/lib/api";

const cards = new Map<string, Card>();
let lastRecId: string | null = null;
const positions = new Map<string, number>();

export const feedStore = {
  put(recId: string, items: Card[], offset: number) {
    lastRecId = recId;
    items.forEach((c, i) => {
      cards.set(c.id, c);
      positions.set(c.id, offset + i);
    });
  },
  get: (id: string) => cards.get(id),
  recId: () => lastRecId,
  position: (id: string) => positions.get(id),
};
