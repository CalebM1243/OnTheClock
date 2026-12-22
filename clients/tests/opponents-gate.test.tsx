/** Tabs that assume head-to-head games say so on a guillotine league. */
import { render } from "preact";
import { afterEach, describe, expect, it } from "vitest";

import { OpponentsGate } from "../src/league/OpponentsGate";
import { TABS } from "../src/league/tabs";
import type { LeagueTab } from "../src/league/types";

const root = document.createElement("div");
afterEach(() => render(null, root));

const tab: LeagueTab = {
  id: "odds",
  label: "Playoff odds",
  needsOpponents: true,
  panel: () => <p>the numbers</p>,
};

async function shown(guillotine: boolean, platform: "espn" | "sleeper" = "espn", chosen = tab) {
  render(
    <OpponentsGate
      serverUrl="https://otc.test"
      storage={{ getItem: () => null, setItem: () => undefined }}
      fetch={() =>
        Promise.resolve({
          status: 200,
          json: () =>
            Promise.resolve([
              { leagueId: "1", season: 2026, readAt: "2026-12-22T00:00:00Z", guillotine },
            ]),
        })
      }
      now={() => 0}
      token="k"
      onKey={() => undefined}
      platform={platform}
      tab={chosen}
    />,
    root,
  );
  await new Promise((done) => setTimeout(done, 20));
  return root.textContent;
}

describe("OpponentsGate", () => {
  it("replaces the panel only for an ESPN guillotine league", async () => {
    expect(await shown(true)).toContain("guillotine league");
    expect(await shown(true)).not.toContain("the numbers");
    render(null, root);
    expect(await shown(false)).toBe("the numbers");
    render(null, root);
    expect(await shown(true, "sleeper")).toBe("the numbers");
    render(null, root);
    const { needsOpponents: _, ...other } = tab;
    expect(await shown(true, "espn", other)).toBe("the numbers");
  });

  it("covers the tabs that need opponents", () => {
    expect(
      TABS.filter((t) => t.needsOpponents)
        .map((t) => t.id)
        .sort(),
    ).toEqual(["luck", "odds", "power", "rivalries", "trade", "whatif"]);
  });
});
