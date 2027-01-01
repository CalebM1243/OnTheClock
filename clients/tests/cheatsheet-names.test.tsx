// @vitest-environment happy-dom
/** Every player's name on the cheat sheet opens his view, by the bare id (#2598). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SheetName } from "../src/cheatsheet/SheetName";
import { ESPN_CHOICE_KEY } from "../src/league/choice";
import type { LeagueFetch } from "../src/league/load";
import { loadPlayer, type PlayerPlace } from "../src/player/load";
import { PlayerOpener } from "../src/player/Tap";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function place(platform: "sleeper" | "espn", saved: Record<string, string>) {
  const asked: string[] = [];
  const fetch = ((url: string) => {
    asked.push(url);
    return Promise.resolve({ status: 404, ok: false, json: () => Promise.resolve(null) });
  }) as unknown as LeagueFetch;
  const storage = { getItem: (key: string) => saved[key] ?? null };
  const at: PlayerPlace = { serverUrl: "", token: "t", platform, chosen: true, storage, fetch };
  return { asked, at };
}

describe("asking for a player by our key", () => {
  it.each([["sleeper" as const], ["espn" as const]])(
    "asks for the bare id on a %s page with no league",
    async (platform) => {
      const { asked, at } = place(platform, {});
      await loadPlayer(at, "sleeper:9134");
      expect(asked).toEqual(["/api/v1/players/9134"]);
    },
  );

  it("asks for the bare id in the page's own league", async () => {
    const { asked, at } = place("espn", {
      [ESPN_CHOICE_KEY]: "77",
    });
    await loadPlayer({ ...at, chosen: false }, "sleeper:9134");
    expect(asked.join()).not.toContain("sleeper:");
    expect(asked.at(-1)).toMatch(/\/players\/9134$/);
  });

  it("asks for nothing for a player only another site knows", async () => {
    const { asked, at } = place("sleeper", {});
    const found = await loadPlayer(at, "espn:55");
    expect(found).toEqual({ kind: "none", message: "This league's numbers don't have him." });
    expect(asked).toEqual([]);
  });
});

describe("a name on the sheet", () => {
  const shown = (id: string) =>
    render(
      <PlayerOpener platform="sleeper">
        <SheetName id={id} name="Hollis Birch" position="K" team="MIA" />
      </PlayerOpener>,
    );

  it("is a button for the bare id", () => {
    shown("sleeper:9134");
    expect(screen.getByRole("button", { name: "Hollis Birch" }).dataset["player"]).toBe("9134");
  });

  it("is plain text for a player only another site knows", () => {
    shown("espn:55");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("Hollis Birch")).toBeTruthy();
  });
});
