/** The picks on the page before a draft (#2340). Every league and player is made up. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardOut, BoardPlayer } from "../src/core/api.gen";
import { AroundPickCard } from "../src/league/AroundPick";
import { PlayerOpener } from "../src/player/Tap";
import { justBefore, myPicks, type DraftDay } from "../src/league/draft-day";
import type { LeagueFetch } from "../src/league/load";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";

afterEach(cleanup);

const player = (n: number): BoardPlayer => ({
  adp: n,
  adpChange: null,
  adpGap: null,
  bye: null,
  injury: null,
  label: null,
  name: `Player ${String(n)}`,
  overallTier: 1,
  playerId: `sleeper:${String(1000 + n)}`,
  points: 200,
  position: "RB",
  positionTier: 1,
  team: "DAL",
  value: 200 - n,
  valueRank: n,
});

const BOARD = {
  adpDays: 1,
  historyDays: 3,
  players: Array.from({ length: 120 }, (_, i) => player(i + 1)),
  replacement: {},
  season: "2027",
  teams: 12,
  ppr: 1,
} as unknown as BoardOut;

const day = (more: Partial<LeagueSetup> = {}, picks?: readonly number[]): DraftDay => ({
  setup: { ...DEFAULT_SETUP, teams: 12, slot: 4, ...more },
  facts: { dateMs: null, readAt: 0, drafted: false },
  ...(picks === undefined ? {} : { myPicks: picks }),
});

const numbers = (d: DraftDay): number[] => myPicks(d).map((p) => p.pick);

describe("the person's picks", () => {
  it.each([
    [12, 1, [1, 24, 25, 48, 49, 72, 73, 96]],
    [12, 4, [4, 21, 28, 45, 52, 69, 76, 93]],
    [12, 12, [12, 13, 36, 37, 60, 61, 84, 85]],
    [10, 4, [4, 17, 24, 37, 44, 57, 64, 77]],
    [14, 4, [4, 25, 32, 53, 60, 81, 88, 109]],
  ])("in a snake of %i from spot %i", (teams, slot, picks) => {
    expect(numbers(day({ teams, slot }))).toEqual(picks);
  });

  it("in a draft that runs the same way every round", () => {
    expect(numbers(day({ linear: true })).slice(0, 3)).toEqual([4, 16, 28]);
  });

  it("counts by the league's own size", () => {
    expect(numbers(day({ teams: 14, leagueTeams: 18, slot: 1 }))[1]).toBe(36);
  });

  it("takes Sleeper's numbers, traded ones and all", () => {
    expect(myPicks(day({}, [4, 9, 28, 200]))).toEqual([
      { pick: 4, round: 1 },
      { pick: 9, round: 1 },
      { pick: 28, round: 3 },
    ]);
  });

  it("has none without an order, in an auction or a rookie draft", () => {
    expect(numbers(day({ slot: 0 }))).toEqual([]);
    expect(numbers(day({ auction: true }))).toEqual([]);
    expect(numbers(day({ rookie: { id: "1", rounds: 3, picks: [4] } }))).toEqual([]);
  });

  it("lists the last three probably gone", () => {
    expect(justBefore(BOARD, 21).map((p) => p.adp)).toEqual([17, 18, 19]);
    expect(justBefore(BOARD, 1)).toEqual([]);
  });
});

const fetching =
  (notes: unknown = []): LeagueFetch =>
  (url) =>
    Promise.resolve({
      status: 200,
      json: () => Promise.resolve(url.includes("/notes") ? notes : BOARD),
    });

const draw = (d: DraftDay, notes?: unknown) =>
  render(<AroundPickCard day={d} fetch={fetching(notes)} serverUrl="https://x.test" token="k" />);

describe("the card", () => {
  it("has a tab for each pick, moved by keys, with the open one alone shown", async () => {
    draw(day());
    const tabs = await screen.findAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toContain("2nd: 21");
    expect(tabs).toHaveLength(8);
    expect(screen.getAllByRole("tabpanel")).toHaveLength(8);
    fireEvent.keyDown(screen.getByRole("tablist"), { key: "ArrowRight" });
    expect(tabs[1]?.getAttribute("aria-selected")).toBe("true");
    const open = document.querySelector("[role=tabpanel]:not([data-off])") as HTMLElement;
    expect(within(open).getByText("Player 20")).toBeTruthy();
    expect(within(open).getByText("Probably gone just before")).toBeTruthy();
  });

  it("marks the players marked on the Board", async () => {
    draw(day(), [{ playerId: "sleeper:1005", tag: "target", note: "" }]);
    expect((await screen.findAllByText("On my list")).length).toBeGreaterThan(0);
  });

  it("says what the numbers leave out", async () => {
    draw(day({ formatName: "keeper" }));
    expect(await screen.findByText(/keeps players/)).toBeTruthy();
    expect(screen.getByText(/don't count traded picks/)).toBeTruthy();
  });

  it("says nothing of traded picks when Sleeper gave the numbers", async () => {
    draw(day({}, [4, 21]));
    await screen.findAllByRole("tab");
    expect(screen.queryByText(/traded picks/)).toBeNull();
  });

  it.each([
    ["no order", day({ slot: 0 }), "Who usually goes first"],
    ["an auction", day({ auction: true }), "The top players in your scoring"],
  ])("is one list with %s", async (_, d, heading) => {
    draw(d);
    expect(await screen.findByRole("heading", { name: heading })).toBeTruthy();
    expect(await screen.findByText("Player 2")).toBeTruthy();
    expect(screen.queryByRole("tab")).toBeNull();
  });
});

describe("a name on the card", () => {
  it.each(["sleeper", "espn"] as const)(
    "opens him by his Sleeper id in a %s league",
    async (on) => {
      render(
        <PlayerOpener platform={on}>
          <AroundPickCard day={day()} fetch={fetching()} serverUrl="https://x.test" token="k" />
        </PlayerOpener>,
      );
      await screen.findAllByText(/^Player \d+$/);
      const names = [...document.querySelectorAll<HTMLElement>(".ot-tapname")];
      expect(names.length).toBeGreaterThan(0);
      expect(names.every((name) => name.tabIndex === -1 && !name.hasAttribute("role"))).toBe(true);
      fireEvent.click(names[0]!);
      expect(await screen.findByRole("dialog")).toBeTruthy();
    },
  );
});

describe("the card's height", () => {
  it("fits the open round only where another list is longer", async () => {
    const { container } = draw(day({ slot: 1 }));
    await screen.findAllByRole("tab");
    const panels = () => container.querySelector(".otl-panels")!;
    // Nobody is gone before the first pick, so its panel is the shorter one.
    expect(panels().hasAttribute("data-fit")).toBe(true);
    fireEvent.click(screen.getAllByRole("tab")[1]!);
    expect(panels().hasAttribute("data-fit")).toBe(false);
  });
});

describe("his view before the draft", () => {
  const planned: { rounds: { players: { name: string }[] }[] }[] = [];
  const view = async (
    notes: unknown = [],
    d: DraftDay = day(),
  ): Promise<{ asked: string[]; view: HTMLElement }> => {
    const asked: string[] = [];
    planned.length = 0;
    const fetch: LeagueFetch = (url, init) => {
      asked.push(`${init?.method ?? "GET"} ${url}`);
      if (url.includes("/plans/")) {
        const sent = init?.method === "PUT" ? JSON.parse(String(init.body)) : { rounds: [] };
        if (init?.method === "PUT") planned.push(sent);
        const body = { rounds: sent.rounds, updatedAt: "t" };
        return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
      }
      if (init?.method === "PUT")
        return Promise.resolve({
          status: 200,
          json: () =>
            Promise.resolve({
              ...JSON.parse(String(init.body)),
              playerId: "sleeper:1004",
              updatedAt: "",
            }),
        });
      return fetching(notes)(url, init);
    };
    const token = "k".repeat(24);
    const storage = new Map<string, string>([
      ["ontheclock.dashboard.v1", JSON.stringify({ token })],
    ]);
    render(
      <PlayerOpener
        platform="espn"
        fetch={fetch}
        serverUrl="https://x.test"
        token={token}
        storage={{ getItem: (k) => storage.get(k) ?? null }}
      >
        <AroundPickCard day={d} fetch={fetch} serverUrl="https://x.test" token={token} />
      </PlayerOpener>,
    );
    await screen.findAllByText(/^Player \d+$/);
    // The Board's facts come after the list: until then a view would ask the league.
    await new Promise((done) => setTimeout(done, 50));
    fireEvent.click(screen.getAllByRole("button", { name: "Player 4, player details" })[0]!);
    return { asked, view: await screen.findByRole("dialog") };
  };

  it("shows the Board's tiles and earlier seasons, and asks the league nothing", async () => {
    const opened = await view();
    for (const name of ["Value rank", "Projected", "Avg pick"])
      expect(within(opened.view).getByText(name)).toBeTruthy();
    const earlier = within(opened.view).getByText("Earlier seasons").closest("details")!;
    earlier.open = true;
    fireEvent(earlier, new Event("toggle"));
    await within(opened.view).findByText(/earlier seasons|Reading/i, { selector: "p" });
    await new Promise((done) => setTimeout(done, 20));
    // The route takes the bare number, without the Board's "sleeper:".
    expect(opened.asked.some((a) => a.includes("/api/v1/players/1004/seasons"))).toBe(true);
    expect(within(opened.view).queryByText("Write a note")).toBeNull();
    expect(opened.view.textContent).not.toMatch(/average pick/i);
    expect(opened.asked.filter((a) => a.includes("/leagues/"))).toEqual([]);
  });

  it("puts him in the plan for the round picked", async () => {
    const opened = await view();
    const round = await within(opened.view).findByRole("combobox", {
      name: "Round to plan him in",
    });
    fireEvent.change(round, { target: { value: "2" } });
    fireEvent.click(within(opened.view).getByRole("button", { name: "Add to plan" }));
    await within(opened.view).findByRole("button", { name: "In your plan" });
    const names = planned.at(-1)!.rounds.flatMap((r) => r.players.map((p) => p.name));
    expect(names).toEqual(["Player 4"]);
  });

  it("offers the plan without a draft spot too", async () => {
    const opened = await view([], day({ slot: 0 }));
    expect(await within(opened.view).findByRole("button", { name: "Add to plan" })).toBeTruthy();
  });

  it("shows no average pick in an auction", async () => {
    const opened = await view([], day({ auction: true }));
    expect(within(opened.view).getByText("Value rank")).toBeTruthy();
    expect(within(opened.view).queryByText("Avg pick")).toBeNull();
    await within(opened.view).findByRole("button", { name: "Player 4 on my list" });
    expect(within(opened.view).queryByRole("button", { name: "Add to plan" })).toBeNull();
  });

  it("stars him, and his row says it at once", async () => {
    const opened = await view();
    const star = await within(opened.view).findByRole("button", { name: "Player 4 on my list" });
    expect(screen.queryByText("On my list", { selector: ".otl-tagged" })).toBeNull();
    fireEvent.click(star);
    const tag = { selector: ".otl-tagged" };
    expect((await screen.findAllByText("On my list", tag)).length).toBeGreaterThan(0);
    expect(opened.asked.some((a) => a.startsWith("PUT"))).toBe(true);
  });

  it("turns an Avoid into a Target on his row when starred, as the save does", async () => {
    const opened = await view([{ playerId: "sleeper:1004", tag: "avoid", note: "" }]);
    await screen.findAllByText("Avoid");
    const star = await within(opened.view).findByRole("button", { name: "Player 4 on my list" });
    fireEvent.click(star);
    const tag = { selector: ".otl-tagged" };
    expect((await screen.findAllByText("On my list", tag)).length).toBeGreaterThan(0);
    expect(screen.queryByText("Avoid")).toBeNull();
  });
});
