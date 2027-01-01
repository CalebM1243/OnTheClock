/** "Still on: the NFL playoffs" on a finished league's page (issue #3175). */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NflPlayoffsOut } from "../src/core/api.gen";
import { beforeField, gamesDue, gameState, isStillOn } from "../src/league/still-on";
import { StillOn } from "../src/league/StillOn";
import { SeeAlso } from "../src/site/SeeAlso";
import answer from "./fixtures/nfl-playoffs.json";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const OVER = answer as NflPlayoffsOut;
const at = (iso: string): number => Date.parse(iso);

/** Last season's answer with the round `current` still to play. */
function open(current: number, kickoff = "2027-01-24T21:30:00Z"): NflPlayoffsOut {
  const rounds = OVER.rounds.map((round, n) =>
    n < current
      ? round
      : n > current
        ? { ...round, games: [], toBeDecided: round.games.length }
        : {
            ...round,
            games: round.games.map((g) => ({
              ...g,
              ...{ state: "before" as const, winner: null, awayScore: null, homeScore: null },
              ...{ players: [], kickoff, channel: "CBS", time: null },
            })),
          },
  );
  return { ...OVER, status: "open", champion: null, current, rounds };
}

function draw(now: string, body: unknown, status = 200) {
  const asked: string[] = [];
  render(
    <StillOn
      serverUrl="https://x.test"
      token="k"
      now={() => at(now)}
      fetch={(url) => {
        asked.push(url);
        return Promise.resolve({ status, json: () => Promise.resolve(body) });
      }}
    />,
  );
  return asked;
}
const title = () => screen.queryByRole("heading", { name: "Still on: the NFL playoffs" });
const ways = () => screen.queryAllByRole("link").map((a) => a.getAttribute("href"));

describe("when it is there", () => {
  it.each([
    ["2026-12-29T03:00:00Z", true], // the Monday of week 16's end
    ["2027-01-04T18:00:00Z", true],
    ["2027-02-14T23:00:00Z", true], // the Super Bowl
    ["2027-02-15T18:00:00Z", false], // the day after
    ["2027-06-01T18:00:00Z", false],
    ["2027-08-20T18:00:00Z", false],
    ["2027-09-10T18:00:00Z", false], // week 1
    ["2026-10-20T18:00:00Z", false], // an old league looked at in the fall
  ])("%s: %s", (now, there) => {
    expect(isStillOn(at(now))).toBe(there);
  });

  it("keeps the room of the round's games", () => {
    const due = ["01-04", "01-12", "01-16", "01-19", "01-26", "02-02", "02-14"];
    expect(due.map((day) => gamesDue(at(`2027-${day}T18:00:00Z`)))).toEqual([0, 6, 6, 4, 2, 1, 1]);
  });
});

describe("the card", () => {
  it("says when the clubs are known, and asks nothing until then", () => {
    const asked = draw("2027-01-04T18:00:00Z", null);
    screen.getByText(/after the last regular-season games, on Sunday, January 10\./);
    expect(asked).toEqual([]);
    // Both pages are empty until then (issue #3217).
    expect(ways()).toEqual([]);
  });

  it("waits for the last scores after that Sunday", async () => {
    draw("2027-01-11T08:00:00Z", { ...OVER, status: "waiting", champion: null, rounds: [] });
    await screen.findByText(beforeField(at("2027-01-11T08:00:00Z")));
    expect(beforeField(at("2027-01-11T08:00:00Z"))).not.toContain("January");
    expect(ways()).toEqual([]);
  });

  it("lists the round's games with their time and channel", async () => {
    draw("2027-01-22T18:00:00Z", open(1));
    await screen.findByRole("heading", { name: "Divisional" });
    const rows = screen.getAllByRole("listitem");
    expect(rows.length).toBe(4);
    const [game] = OVER.rounds[1]!.games;
    expect(rows[0]!.textContent).toContain(game!.away);
    expect(rows[0]!.textContent).toContain("CBS");
    expect(ways().slice(-2)).toEqual(["/app/nfl-playoffs/", "/app/playoff-pool/"]);
  });

  it("says who won, and how many games wait for their clubs", async () => {
    const round = open(0);
    const [first, ...rest] = round.rounds;
    const games = [OVER.rounds[0]!.games[0]!, ...first!.games.slice(1, 5)];
    draw("2027-01-17T18:00:00Z", {
      ...round,
      rounds: [{ ...first!, games, toBeDecided: 1 }, ...rest],
    });
    await screen.findByText("One game's clubs aren't known yet.");
    expect(screen.getAllByText("won", { exact: false }).length).toBe(1);
    screen.getByText("Final");
  });

  it("goes once the Super Bowl has a winner", async () => {
    draw("2027-02-15T04:30:00Z", OVER);
    expect(title()).not.toBeNull();
    await waitFor(() => expect(title()).toBeNull());
  });

  it("keeps its two ways on when the games can't be read", async () => {
    draw("2027-01-17T18:00:00Z", {}, 503);
    await screen.findByText("The games couldn't be read just now.");
    expect(ways()).toEqual(["/app/nfl-playoffs/", "/app/playoff-pool/"]);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("gives a game more than a week off its date", () => {
    const game = open(3, "2027-02-14T23:30:00Z").rounds[3]!.games[0]!;
    expect(gameState(game, at("2027-02-02T18:00:00Z"))).toMatch(/^Feb 14, Sun .* · CBS$/);
    expect(gameState(game, at("2027-02-13T18:00:00Z"))).toMatch(/^Sun .* · CBS$/);
  });
});

describe("See also on the tabs of a league that is over", () => {
  const offered = (now: string, over: boolean, view = "week") => {
    vi.useFakeTimers({ now: at(now), toFake: ["Date"] });
    render(
      <SeeAlso
        address="/app/league/"
        view={view}
        league={{ label: () => null, open: () => undefined, over }}
      />,
    );
    return ways();
  };

  it("names no page about this Sunday, also while others still play", () => {
    for (const view of ["week", "lineup", "waivers", "trade", "more"]) {
      expect(offered("2027-01-04T18:00:00Z", true, view), view).toEqual([
        "/app/season/",
        "/app/yearbook/",
        "/app/career/",
      ]);
      cleanup();
    }
  });

  it("stays the season's for a league that still plays", () => {
    expect(offered("2027-01-04T18:00:00Z", false)).toContain("/app/sunday-plan/");
  });
});
