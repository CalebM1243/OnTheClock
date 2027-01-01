// @vitest-environment happy-dom
/** The preseason page (#2710), on made-up players. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PreseasonLineOut } from "../src/core/api.gen";
import { preseasonWords } from "../src/player/Preseason";
import { PreseasonApp } from "../src/preseason/PreseasonApp";
import { datesWords, rows, satOut, snapsWords, starters, tabs } from "../src/preseason/words";

const line = (over: Partial<PreseasonLineOut>): PreseasonLineOut => ({
  week: 1,
  day: "2026-08-13",
  gameId: "g1",
  playerId: "1",
  name: "Abe Ander",
  position: "WR",
  team: "KC",
  started: false,
  snaps: 18,
  teamSnaps: 64,
  targets: 4,
  carries: 0,
  catches: 2,
  rushYards: 0,
  receivingYards: 20,
  passes: 0,
  completions: 0,
  passYards: 0,
  touchdowns: 0,
  ...over,
});

describe("the preseason's words", () => {
  it("names a week by its dates", () => {
    expect(datesWords(["2026-08-15", "2026-08-13"])).toBe("13-15 August");
    expect(datesWords(["2026-07-31", "2026-08-02"])).toBe("31 July-2 August");
    expect(tabs([line({ week: 0, day: "2026-08-06" })])[0]?.label).toBe(
      "Hall of Fame game, 6 August",
    );
  });

  it("counts a player's games together, largest share first", () => {
    const lines = [
      line({ started: true }),
      line({ week: 2, day: "2026-08-20", snaps: 30, teamSnaps: 60, started: false }),
      line({ playerId: "2", name: "Bo Bell", snaps: 40 }),
    ];
    const all = rows(lines, "all");
    expect(all.map((row) => row.playerId)).toEqual(["2", "1"]);
    expect(all[1]).toMatchObject({ games: 2, started: 1, snaps: 48, teamSnaps: 124, targets: 8 });
    expect(rows(lines, 2).map(snapsWords)).toEqual(["30 of 60 snaps"]);
  });

  it("never says 0 for a count Sleeper left out", () => {
    const [unknown] = rows([line({ snaps: null })], 1);
    const [alone] = rows([line({ teamSnaps: null })], 1);
    expect(unknown && snapsWords(unknown)).toBe("snaps unknown");
    expect(alone && snapsWords(alone)).toBe("18 snaps");
  });

  it("names who started at quarterback, back and receiver", () => {
    const club = rows(
      [
        line({ started: true }),
        line({ playerId: "2", name: "Cy Cole", position: "QB", started: true }),
        line({ playerId: "3", name: "Dot Day", position: "RB" }),
      ],
      1,
    );
    expect(starters(club)).toBe("QB Cy Cole · WR Abe Ander");
  });

  it("counts the games a man sat out", () => {
    const sat = { playerId: "9", name: "Eli Eaves", position: "RB", team: "KC" };
    const list = [
      { week: 1, ...sat },
      { week: 2, ...sat },
    ];
    expect(satOut(list, "all")[0]?.games).toBe(2);
    expect(satOut(list, 1)[0]?.games).toBe(1);
  });

  it("is one line in the player view", () => {
    const brief = { games: 3, started: 2, snaps: 31, targets: 6, carries: 0 };
    expect(preseasonWords(brief)).toBe("started 2 of 3, 31 snaps, 6 targets");
  });
});

/** The page over a server that answers ``games`` and a list of one starred player. */
function page(games: object | null): void {
  const fetch = (url: string) => {
    const body = url.endsWith("/preseason")
      ? games
      : url.endsWith("/order")
        ? { players: ["sleeper:2"] }
        : [{ playerId: "sleeper:2", tag: "target", note: "" }];
    return Promise.resolve({
      status: body === null ? 503 : 200,
      headers: new Headers(),
      json: () => Promise.resolve(body),
    });
  };
  const storage = { getItem: () => null, setItem: () => undefined, removeItem: () => undefined };
  render(<PreseasonApp serverUrl="http://made.up" storage={storage} fetch={fetch} />);
}

describe("the preseason page", () => {
  afterEach(cleanup);
  const games = { season: 2026, current: false, satOut: [] };

  it("puts the person's list first and names last summer in the title", async () => {
    page({ ...games, lines: [line({}), line({ playerId: "2", name: "Bo Bell" })] });
    expect(await screen.findByRole("region", { name: "Your list" })).toHaveProperty(
      "textContent",
      expect.stringContaining("Bo Bell"),
    );
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Preseason 2026");
    fireEvent.click(screen.getByRole("checkbox", { name: "My list first" }));
    expect(screen.queryByRole("region", { name: "Your list" })).toBeNull();
    expect(screen.getAllByRole("link", { name: /^KC, / })).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "By club" }));
    // The card's heading is the club: its players' rows don't say it again.
    const club = screen.getByText("Chiefs").closest("details") as HTMLDetailsElement;
    club.open = true;
    fireEvent(club, new Event("toggle"));
    expect(await within(club).findByText("Bo Bell")).toBeTruthy();
    expect(within(club).queryByRole("link")).toBeNull();
  });

  it("says so for a season without games", async () => {
    page({ ...games, lines: [] });
    expect(await screen.findByText("No preseason games have been played yet.")).toBeTruthy();
  });

  it("offers another try when the games can't be read", async () => {
    page(null);
    expect(await screen.findByRole("button", { name: /try again/i })).toBeTruthy();
  });
});
