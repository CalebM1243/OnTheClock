/** One NFL game over the list (issue #2198). Made-up teams and players only. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BoxPlayerOut, NflBoxOut, NflGameOut } from "../src/core/api.gen";
import { parseDeepLink } from "../src/league/deep-link";
import { onGameWish, takeGameWish, wishGame } from "../src/league/game-wish";
import { markOf, NflGameSheet, noteOf } from "../src/league/NflGame";
import { NflWeek } from "../src/league/NflGames";
import type { TabProps } from "../src/league/types";
import { loadNflBox } from "../src/league/nfl-load";
import { NOBODY, type Sides } from "../src/league/nfl-mine";

afterEach(cleanup);

const game: NflGameOut = {
  away: "PHI",
  home: "TB",
  kickoff: "2026-11-08T18:00:00Z",
  state: "on",
  channel: "FOX",
  awayScore: 17,
  homeScore: 10,
  time: "Q3 4:12",
  ball: null,
  redZone: false,
  awayRecord: null,
  homeRecord: null,
};

const man = (name: string, over: Partial<BoxPlayerOut> = {}): BoxPlayerOut => ({
  playerId: name,
  name,
  position: "WR",
  line: "7 rec, 92 yds",
  points: 15.25,
  ...over,
});

const box = (over: Partial<NflBoxOut> = {}): NflBoxOut => ({
  week: 9,
  game,
  previous: null,
  following: "CHI",
  scoring: "league",
  kind: "played",
  read: true,
  asOf: "2026-11-08T19:30:00Z",
  clubs: [
    { team: "PHI", groups: [{ key: "receiving", players: [man("Ann Field")] }] },
    { team: "TB", groups: [{ key: "starters", players: [man("Cal Stone", { points: null })] }] },
  ],
  ...over,
});

const sides: Sides = {
  ...NOBODY,
  mine: [{ playerId: "Ann Field", name: "Ann Field", team: "PHI" } as never],
  theirs: [{ playerId: "77", name: "Cal Stone", team: "TB" } as never],
};

describe("whose he is", () => {
  it("goes by id, or by name and club where the ids differ", () => {
    expect(markOf(sides, man("Ann Field"), "PHI")).toBe("Yours");
    expect(markOf(sides, man("Cal Stone", { playerId: "" }), "TB")).toBe("Theirs");
    expect(markOf(sides, man("Cal Stone", { playerId: "" }), "PHI")).toBeNull();
  });
});

describe("what the numbers are", () => {
  it("says the scoring, and the time only while the game is on", () => {
    expect(noteOf(box())).toContain("your league's scoring. As of ");
    expect(noteOf(box({ game: { ...game, state: "over" } }))).toBe(
      "Points in your league's scoring.",
    );
    expect(noteOf(box({ scoring: "ppr", kind: "expected" }))).toBe(
      "Sleeper's expected points, with 1 point for each catch.",
    );
  });
});

describe("the address", () => {
  it("names one game", () => {
    expect(parseDeepLink("#nfl-games/16/KC")).toMatchObject({
      tab: "nfl-games",
      platform: null,
      game: { week: 16, home: "KC" },
    });
    expect(parseDeepLink("#nfl-games/19/KC")?.game).toBeUndefined();
    expect(parseDeepLink("#nfl-games/16/nobody")?.game).toBeUndefined();
    expect(parseDeepLink("#nfl-games")?.game).toBeUndefined();
  });

  it("is handed to the page once, and not much later", () => {
    const told = vi.fn();
    const stop = onGameWish(told);
    wishGame({ week: 2, home: "KC" }, 0);
    expect(told).toHaveBeenCalledOnce();
    expect(takeGameWish(1000)).toEqual({ week: 2, home: "KC" });
    expect(takeGameWish(1000)).toBeNull();
    wishGame({ week: 2, home: "KC" }, 0);
    expect(takeGameWish(120_000)).toBeNull();
    stop();
  });
});

const answering = (status: number, body: unknown) =>
  vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status })));

describe("the read", () => {
  it("asks for the game in the chosen league's scoring", async () => {
    const fetch = answering(200, box());
    const read = await loadNflBox(
      fetch,
      "https://s",
      "k",
      { week: 9, home: "TB" },
      {
        platform: "sleeper",
        id: "12",
      },
    );
    expect(read.kind).toBe("ok");
    expect(String((fetch.mock.calls[0] as unknown[])[0])).toBe(
      "https://s/api/v1/nfl/games/9/TB?platform=sleeper&league=12",
    );
  });

  it("never throws on a missing game or an odd answer", async () => {
    const at = { week: 9, home: "TB" };
    expect((await loadNflBox(answering(404, {}), "https://s", "k", at, null)).kind).toBe("problem");
    expect((await loadNflBox(answering(200, {}), "https://s", "k", at, null)).kind).toBe("problem");
  });
});

describe("the list", () => {
  it("opens a game by its home club", () => {
    const open = vi.fn();
    render(
      <NflWeek
        games={{ week: 9, games: [game], scores: true, asOf: null }}
        sides={NOBODY}
        onOpen={open}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Players and points/ }));
    expect(open).toHaveBeenCalledWith("TB");
  });

  it("offers nothing for a game that is off", () => {
    render(
      <NflWeek
        games={{ week: 9, games: [{ ...game, state: "postponed" }], scores: true, asOf: null }}
        sides={NOBODY}
        onOpen={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button")).toBeNull();
  });
});

function sheet(answer: NflBoxOut) {
  const step = vi.fn();
  render(
    <NflGameSheet
      {...({ serverUrl: "https://s", token: "k", platform: "sleeper", now: () => 0 } as TabProps)}
      fetch={answering(200, answer)}
      game={{ week: 9, home: "TB" }}
      leagueId="12"
      sides={sides}
      from={null}
      onStep={step}
      onClose={vi.fn()}
    />,
  );
  return step;
}

describe("the sheet", () => {
  it("shows both clubs as tables, with marks and a step to the next game", async () => {
    const step = sheet(box());
    const table = await screen.findByRole("table", { name: "Receiving" });
    expect(within(table).getByRole("rowheader").textContent).toContain("Yours");
    expect(within(table).getByText("15.3")).toBeTruthy();
    expect(screen.getByRole("table", { name: "Expected to start" }).textContent).toContain("none");
    fireEvent.click(screen.getByRole("button", { name: "Next game →" }));
    expect(step).toHaveBeenCalledWith("CHI");
    expect(screen.queryByRole("button", { name: "← Previous game" })).toBeNull();
    const tb = screen.getByRole("button", { name: "TB" });
    fireEvent.click(tb);
    expect(tb.getAttribute("aria-pressed")).toBe("true");
  });

  it("says when the numbers can't be read or the game is off", async () => {
    sheet(box({ read: false }));
    await waitFor(() => expect(screen.getByText(/aren't available right now/)).toBeTruthy());
    cleanup();
    sheet(box({ kind: "none", game: { ...game, state: "canceled" } }));
    await waitFor(() => expect(screen.getByText("This game is canceled.")).toBeTruthy());
  });
});
