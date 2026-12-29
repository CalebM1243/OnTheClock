import { describe, expect, it } from "vitest";

import { COLOR, light, type Ctx } from "../src/share/canvas";
import { seasonCard } from "../src/share/season-card";
import { titleCard } from "../src/share/title-card";

/** A context that notes which lamps were lit and what color each thing was written in. */
function watched(conic = true) {
  const lamps: string[] = [];
  const colors = new Map<string, string>();
  const gradient = (kind: string) => () => {
    lamps.push(kind);
    return { addColorStop: () => undefined };
  };
  const state: Record<string, unknown> = {
    createRadialGradient: gradient("glow"),
    createConicGradient: conic ? gradient("beams") : undefined,
    measureText: (text: string) => ({ width: text.length * 20 }),
    fillText: (text: string) => colors.set(text, String(state.fillStyle)),
  };
  const context = new Proxy(state, {
    get: (target, key: string) => (key in target ? target[key] : () => undefined),
  }) as unknown as Ctx;
  return { context, lamps, colors };
}

describe("the cards' lamp", () => {
  it("lights a champion with beams and puts dark ink on the gold", () => {
    const { context, lamps, colors } = watched();
    titleCard({ kind: "champion", season: 2026, team: "Gridiron Ghosts", low: null }).draw(context);
    expect(lamps).toEqual(["glow", "beams"]);
    expect(colors.get("Gridiron Ghosts")).toBe(COLOR.ink);
  });

  it("keeps a champion's season card dark, with the title in gold", () => {
    const { context, lamps, colors } = watched();
    seasonCard({
      season: "2026 season",
      team: 1,
      name: "Gridiron Ghosts",
      headline: "Champions",
      champion: true,
      line: "11-3",
      awards: [],
    }).draw(context);
    expect(lamps).toEqual(["glow", "beams"]);
    expect(colors.get("Champions")).toBe(COLOR.gold);
    expect(colors.get("Gridiron Ghosts")).toBe(COLOR.text);
  });

  it("is lit without beams where the browser has no such gradient", () => {
    const { context, lamps } = watched(false);
    light(context, { strength: 0.5, rays: true });
    expect(lamps).toEqual(["glow"]);
  });
});
