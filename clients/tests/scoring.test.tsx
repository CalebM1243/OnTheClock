// What your league's scoring changes (issue #2138).
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { BoardPlayer } from "../src/core/api.gen";
import { forgetAccountProbe, skipAccountWait } from "../src/site/account-probe";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";
import { changes, differences, formats, headline } from "../src/scoring/changes";
import { ScoringApp } from "../src/scoring/ScoringApp";
import { placesText, USUAL } from "../src/scoring/words";

const setup = (patch: Partial<LeagueSetup>): LeagueSetup => ({
  ...DEFAULT_SETUP,
  scoring: "half",
  ...patch,
});

const player = (id: string, rank: number, position = "TE"): BoardPlayer => ({
  playerId: id,
  name: `Player ${id}`,
  position,
  team: "KC",
  points: 100,
  value: 10,
  valueRank: rank,
  overallTier: 1,
  positionTier: 1,
  adp: 61.2,
  adpGap: null,
  adpChange: null,
  injury: null,
  bye: null,
  label: null,
});

describe("what differs", () => {
  it("says nothing for a usual league", () => {
    expect(differences(setup({}))).toEqual([]);
  });

  it.each([
    [{ scoring: "ppr" as const }, "A full point for each catch, not half a point"],
    [{ scoring: "std" as const }, "No points for a catch, not half a point"],
    [{ passTd: 6 as const }, "6 points for a passing touchdown, not 4"],
    [{ tePremium: 0.5 }, "Tight ends get 0.5 more points a catch"],
    [
      { slots: { ...DEFAULT_SETUP.slots, SUPER_FLEX: 1 } },
      "A superflex spot, where a second quarterback can start",
    ],
    [{ slots: { ...DEFAULT_SETUP.slots, QB: 2 } }, "2 starting quarterbacks, not 1"],
    [{ slots: { ...DEFAULT_SETUP.slots, WR: 3 } }, "3 starting wide receivers, not 2"],
    [{ slots: { ...DEFAULT_SETUP.slots, K: 0 } }, "0 kickers, not 1"],
  ])("says one setting alone (%j)", (patch, words) => {
    expect(differences(setup(patch))).toEqual([words]);
  });

  it("says three at once", () => {
    expect(differences(setup({ scoring: "ppr", passTd: 6, tePremium: 1 }))).toHaveLength(3);
  });

  it("asks both boards for the same number of teams, and rookies for a rookie draft", () => {
    const rookie = { id: "1", rounds: 4, picks: [1] };
    const both = formats(setup({ teams: 14, scoring: "ppr", rookie }));
    expect(both.usual).toEqual({
      scoring: "half",
      superflex: false,
      teams: 14,
      passTd: 4,
      pool: "rookies",
    });
    expect(both.league.pool).toBe("rookies");
    expect(both.league.teams).toBe(14);
  });
});

describe("who moves", () => {
  it("leaves out late players, small moves and players on one list only", () => {
    const league = [player("a", 40), player("b", 120), player("c", 170), player("d", 5)];
    const usual = [player("a", 28), player("b", 121), player("c", 200), player("e", 3)];
    const found = changes(league, usual);
    expect(found.up).toEqual([]);
    expect(found.down.map((m) => m.player.playerId)).toEqual(["a"]);
  });

  it("counts an early move for more than the same move late", () => {
    const league = [player("late", 120), player("early", 28)];
    const usual = [player("late", 140), player("early", 40)];
    expect(changes(league, usual).up.map((m) => m.player.playerId)).toEqual(["early", "late"]);
  });

  it("averages by position among the first hundred", () => {
    const league = [player("a", 10), player("b", 20), player("c", 130)];
    const usual = [player("a", 20), player("b", 22), player("c", 100)];
    expect(changes(league, usual).positions).toEqual([{ position: "TE", places: 6 }]);
    expect(placesText(6)).toBe("6 places higher");
    expect(placesText(-1)).toBe("1 place lower");
    expect(placesText(0)).toBe("no change");
  });

  it("names a position that makes up four of the climbers", () => {
    const moves = [1, 2, 3, 4].map((i) => ({ player: player(`${i}`, i), here: i, usual: i + 9 }));
    expect(headline(moves, "more")).toBe("Tight ends count for more: 4 of the 4 biggest climbers.");
    expect(headline(moves.slice(1), "less")).toBeNull();
  });
});

describe("the page", () => {
  const map = new Map<string, string>();
  const storage = {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => void map.set(key, value),
    removeItem: (key: string) => void map.delete(key),
  };
  const fetch = vi.fn();

  beforeEach(() => {
    forgetAccountProbe();
    skipAccountWait();
    map.clear();
    fetch.mockReset();
    map.set("ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24) }));
    vi.stubGlobal("fetch", fetch);
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  const answer = (status: number, body: unknown) =>
    Promise.resolve({ status, ok: status === 200, json: () => Promise.resolve(body) });
  const board = (ranks: Record<string, number>, standsInFor: string | null = null) => ({
    players: Object.entries(ranks).map(([id, rank]) => player(id, rank)),
    historyDays: 0,
    teams: 10,
    season: "2026",
    standsInFor,
  });
  const boards = () =>
    fetch.mock.calls.map(([url]) => String(url)).filter((u) => u.includes("/api/v1/board?"));
  const keep = (patch: Partial<LeagueSetup>) =>
    map.set("ontheclock.setup.v1", JSON.stringify(setup(patch)));
  const open = () =>
    render(<ScoringApp serverUrl="http://localhost" storage={storage} fetch={fetch} />);

  it("says a usual league scores like most, and ranks nothing", () => {
    keep({});
    open();
    expect(screen.getByText(USUAL)).toBeTruthy();
    expect(boards()).toEqual([]);
  });

  it("shows the players' pictures", async () => {
    keep({ tePremium: 0.5 });
    fetch.mockImplementation((url: string) =>
      answer(200, board({ "101": url.includes("te_premium") ? 20 : 45 })),
    );
    open();
    await screen.findByRole("region", { name: "Worth more here" });
    expect(
      document.querySelector('img[src*="sleepercdn.com/content/nfl/players/thumb/101.jpg"]'),
    ).toBeTruthy();
  });

  it("names who is worth more, with both places, and last season's notice", async () => {
    keep({ tePremium: 0.5, passTd: 6 });
    fetch.mockImplementation((url: string) =>
      answer(200, board({ a: url.includes("te_premium") ? 20 : 45 }, "2027")),
    );
    open();
    const up = await screen.findByRole("region", { name: "Worth more here" });
    expect(within(up).getByText("Player a")).toBeTruthy();
    expect(within(up).getByText("20th here, 45th usually, usually picked 61st")).toBeTruthy();
    expect(screen.getByText(/until 2027's are out/)).toBeTruthy();
    expect(boards()).toHaveLength(2);
  });

  it("asks again only for the list that failed", async () => {
    keep({ scoring: "ppr" });
    let failed = false;
    fetch.mockImplementation((url: string) => {
      if (url.includes("scoring=half") && !failed) {
        failed = true;
        return answer(503, {});
      }
      return answer(200, board({ a: url.includes("scoring=ppr") ? 10 : 30 }));
    });
    open();
    fireEvent.click(await screen.findByRole("button", { name: /Try again/ }));
    await screen.findByRole("region", { name: "Worth more here" });
    expect(boards().filter((u) => u.includes("scoring=ppr"))).toHaveLength(1);
    expect(boards().filter((u) => u.includes("scoring=half"))).toHaveLength(2);
  });

  it("asks for the settings when this browser has no league", () => {
    open();
    expect(screen.getByText(/Choose your league above/)).toBeTruthy();
    expect(boards()).toEqual([]);
  });

  it("lists the rules a Sleeper league has that aren't counted", async () => {
    keep({ scoring: "ppr", source: { kind: "sleeper", id: "900000000000000001" } });
    map.set("ontheclock.keepers.sleeperUser.v1", "someone");
    fetch.mockImplementation((url: string) =>
      url.includes("/keepers/sleeper/")
        ? answer(200, { league: { scoringLeftOut: ["first_downs"] }, players: [] })
        : answer(200, board({ a: 10 })),
    );
    open();
    await waitFor(() => expect(screen.getByText("Not counted here: first downs.")).toBeTruthy());
  });
});
