/** A dynasty league is told where a number is about this season only, and where the ones
 * that look further ahead are (issue #1567). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardOut } from "../src/core/api.gen";
import { TiersView } from "../src/board/views";
import { loadKeeping } from "../src/board/keeping-read";
import { loadSleeperKind } from "../src/league/load";
import { rosterTab } from "../src/league/RosterTab";
import { moreGroups, moreRows, TABS } from "../src/league/tabs";
import type { TabProps } from "../src/league/types";
import { ThisSeasonOnly } from "../src/site/ThisSeasonOnly";
import {
  isDynasty,
  kindIn,
  kindKnown,
  rememberKind,
  sourceIsDynasty,
} from "../src/site/league-kind";

afterEach(cleanup);

const LEAGUE = "123456789012345678";

function store(items: Record<string, string> = {}) {
  const map = new Map(Object.entries(items));
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => void map.set(key, value),
    removeItem: (key: string) => void map.delete(key),
  };
}

const answer = (status: number, body: unknown) =>
  Promise.resolve({ status, json: () => Promise.resolve(body), headers: { get: () => null } });

describe("a league's kind, as this device was told", () => {
  it("is dynasty only for a league called one", () => {
    const kept = store();
    expect(kindKnown(kept, LEAGUE)).toBe(false);
    rememberKind(kept, LEAGUE, "keeper");
    expect(kindKnown(kept, LEAGUE)).toBe(true);
    expect(isDynasty(kept, LEAGUE)).toBe(false);
    rememberKind(kept, LEAGUE, "dynasty");
    expect(isDynasty(kept, LEAGUE)).toBe(true);
    expect(isDynasty(kept, null)).toBe(false);
  });

  it("is asked of the league that Your league is filled in from", () => {
    const kept = store();
    rememberKind(kept, LEAGUE, "dynasty");
    expect(sourceIsDynasty(kept, { kind: "sleeper", id: LEAGUE })).toBe(true);
    expect(sourceIsDynasty(kept, { kind: "espn", id: LEAGUE })).toBe(false);
    expect(sourceIsDynasty(kept, { kind: "sleeper", id: "77" })).toBe(false);
    expect(sourceIsDynasty(kept, { kind: "typed" })).toBe(false);
  });

  it("is read from the format answer, and nothing else is taken for a kind", async () => {
    for (const odd of [null, {}, { leagueKind: null }, { leagueKind: "best" }]) {
      expect(kindIn(odd)).toBeNull();
    }
    const body = { guillotine: false, defenders: 0, leagueKind: "dynasty" };
    const said = await loadSleeperKind(() => answer(200, body), "https://x.test", "k", LEAGUE);
    expect(said?.kind).toBe("dynasty");
    const board = await loadKeeping(() => answer(200, body), "https://x.test", "k", LEAGUE);
    expect(board).toEqual({ kind: "ok", value: { kind: "dynasty", keeping: null } });
  });
});

describe("the More list", () => {
  it("puts the dynasty roster under its own heading, above The race, in a dynasty league alone", () => {
    const [own, week, race, back] = moreRows("usual", true);
    expect(own?.title).toBe("Your players");
    expect(own?.items.map((i) => i.tab.label)).toEqual(["Your dynasty roster"]);
    expect(own?.items[0]?.about).toBe("What your players are worth over the next seasons.");
    expect(week).toEqual(moreGroups("usual")[0]);
    expect(race).toEqual(moreGroups("usual")[1]);
    expect(back).toEqual(moreGroups("usual")[2]);
    expect(moreRows("usual", false)).toBe(moreGroups("usual"));
    expect(moreRows("guillotine", true).map((g) => g.items[0]?.tab.id)).toEqual([
      "dynasty-roster",
      "nfl-games",
      "whos-left",
      moreGroups("guillotine")[2]?.items[0]?.tab.id,
    ]);
  });

  it("holds the row back until the league's kind is known, and can be opened by its id", () => {
    const ids = moreRows(null, true).flatMap((g) => g.items.map((i) => i.tab.id));
    expect(ids).not.toContain("dynasty-roster");
    expect(TABS.some((tab) => tab.id === "dynasty-roster")).toBe(true);
  });
});

const ROSTER = {
  format: "sf",
  total: 24100,
  rank: 3,
  teams: 12,
  players: [
    {
      playerId: "1",
      name: "Adam One",
      team: "CHI",
      position: "WR",
      age: 23,
      value: 7400,
    },
  ],
};

function page(reply: () => ReturnType<typeof answer>): void {
  const Panel = rosterTab.panel;
  const props = {
    serverUrl: "https://x.test",
    token: "k",
    platform: "sleeper",
    fetch: reply,
    now: () => 0,
    onKey: () => undefined,
    storage: store({
      "ontheclock.league.v1": JSON.stringify({ leagueId: LEAGUE, username: "dina" }),
    }),
  } as unknown as TabProps;
  render(<Panel {...props} />);
}

describe("the dynasty roster page", () => {
  it("shows the roster's total and its place", async () => {
    page(() => answer(200, ROSTER));
    await waitFor(() => expect(screen.getByText("24,100")).toBeTruthy());
    expect(screen.getByText("3rd")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Your roster" }).dataset.pageHeading).toBe("true");
  });

  it("tries again after a read that failed", async () => {
    let up = false;
    page(() => (up ? answer(200, ROSTER) : answer(503, {})));
    await screen.findByText("We couldn't load your roster's values");
    up = true;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText("24,100");
  });

  it("says who it is for in a league without dynasty values", async () => {
    page(() => answer(409, { detail: "this league is not a dynasty league" }));
    await screen.findByText("No roster values for this league");
    const link = screen.getByRole("link", { name: "Open Dynasty values" });
    expect(link.getAttribute("href")).toBe("/app/dynasty/");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });
});

describe("the tiers of a dynasty league", () => {
  const board = {
    players: [],
    season: "2026",
    standsInFor: "2027",
    source: null,
    unread: false,
    researchUsed: false,
  } as unknown as BoardOut;
  const notes = { byId: new Map() } as never;

  it("say over the list, with the way to the values that look further", () => {
    render(<TiersView board={board} notes={notes} onSeeNotes={() => undefined} dynasty />);
    const line = screen.getByRole("link", { name: "Dynasty values" }).closest("p");
    expect(line?.textContent).toBe("One season only · Dynasty values");
    const link = screen.getByRole("link", { name: "Dynasty values" });
    expect(link.getAttribute("href")).toBe("/app/dynasty/");
  });

  it("say nothing of it in any other league", () => {
    render(<TiersView board={board} notes={notes} onSeeNotes={() => undefined} />);
    expect(screen.queryByText(/season only/)).toBeNull();
  });

  it("make no season up", () => {
    render(<ThisSeasonOnly class="x" season={null} />);
    expect(screen.getByText(/These tiers are for one season only\./)).toBeTruthy();
  });
});
