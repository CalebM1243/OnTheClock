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
    expect(await shown(true)).not.toContain("the numbers");
    render(null, root);
    const trade = { ...tab, id: "trade", label: "Trades" };
    expect(await shown(true, "espn", trade)).toContain(
      "We don't suggest trades in guillotine leagues yet.",
    );
    render(null, root);
    expect(await shown(false)).toBe("the numbers");
    render(null, root);
    expect(await shown(true, "sleeper")).toBe("the numbers");
    render(null, root);
    const { needsOpponents: _, ...other } = tab;
    expect(await shown(true, "espn", other)).toBe("the numbers");
  });

  it("asks the server about the Sleeper league picked on the Waivers tab", async () => {
    const asked: string[] = [];
    const show = async (answer: unknown, status = 200): Promise<string> => {
      render(null, root);
      render(
        <OpponentsGate
          serverUrl="https://otc.test"
          storage={{
            getItem: () => JSON.stringify({ leagueId: "1180000000000000777", username: "me" }),
            setItem: () => undefined,
          }}
          fetch={(url) => {
            asked.push(url);
            return Promise.resolve({ status, json: () => Promise.resolve(answer) });
          }}
          now={() => 0}
          token="k"
          onKey={() => undefined}
          platform="sleeper"
          tab={tab}
        />,
        root,
      );
      await new Promise((done) => setTimeout(done, 20));
      return root.textContent ?? "";
    };
    expect(await show({ guillotine: true })).not.toContain("the numbers");
    expect(asked[0]).toBe("https://otc.test/api/v1/sleeper/leagues/1180000000000000777/format");
    expect(await show({ guillotine: false })).toBe("the numbers");
    expect(await show({ detail: "no" }, 503)).toBe("the numbers");
  });

  it("covers the tabs that need opponents", () => {
    expect(
      TABS.filter((t) => t.needsOpponents)
        .map((t) => t.id)
        .sort(),
    ).toEqual([
      "league-history",
      "luck",
      "odds",
      "power",
      "records",
      "rivalries",
      "standings",
      "trade",
      "two-teams",
      "week-by-week",
      "whatif",
    ]);
  });
});

describe("OpponentsGate after a guillotine league's season (issue #1599)", () => {
  it("says the season is over instead of a Who's left that can't load", async () => {
    const store = {
      getItem: (key: string) =>
        key === "ontheclock.league.v1"
          ? JSON.stringify({ leagueId: "1180000000000000778", username: "me" })
          : null,
      setItem: () => undefined,
    };
    render(
      <OpponentsGate
        serverUrl="https://otc.test"
        storage={store}
        fetch={() =>
          Promise.resolve({
            status: 200,
            json: () =>
              Promise.resolve({ status: "complete", guillotine: true, name: "Chop", draftId: "1" }),
          })
        }
        now={() => 0}
        token="k"
        onKey={() => undefined}
        platform="sleeper"
        tab={{ ...tab, id: "whos-left", label: "Who's left", needsOpponents: false }}
      />,
      root,
    );
    await new Promise((done) => setTimeout(done, 200));
    expect(root.textContent).toContain("This season is over");
    expect(root.textContent).not.toContain("didn't load");
  });
});
