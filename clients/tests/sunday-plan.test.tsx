/** "Your Sunday" (#2225): the games, who is in them over every league, and what to fix. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, MatchupOut, NflGameOut } from "../src/core/api.gen";
import type { MyLeague } from "../src/league/all-leagues";
import type { LeagueFetch } from "../src/league/load";
import { kickoffHeading } from "../src/league/nfl-words";
import {
  byWeight,
  early,
  gameRows,
  men,
  slots,
  todos,
  weekOf,
  type Week,
} from "../src/sundayplan/model";
import { SundayPlanApp } from "../src/sundayplan/SundayPlanApp";
import { playing } from "../src/sundayplan/use-weeks";
import { heldLine, pointsLine, stateLine, weightLine } from "../src/sundayplan/words";

const league = (id: string, more: Partial<MyLeague> = {}): MyLeague => ({
  platform: "sleeper",
  leagueId: id,
  name: `League ${id}`,
  teams: 12,
  username: "me",
  undrafted: false,
  draftAt: null,
  over: false,
  readAt: null,
  ...more,
});

const player = (id: string, team: string, more: Partial<LineupPlayerOut> = {}): LineupPlayerOut =>
  ({
    playerId: id,
    name: `Player ${id}`,
    position: "WR",
    team,
    injury: null,
    counted: null,
    projected: 10,
    ...more,
  }) as LineupPlayerOut;

const game = (away: string, home: string, more: Partial<NflGameOut> = {}): NflGameOut =>
  ({
    away,
    home,
    kickoff: "2027-09-12T17:00:00Z",
    state: "before",
    channel: "CBS",
    awayScore: null,
    homeScore: null,
    time: null,
    ...more,
  }) as NflGameOut;

const week = (
  id: string,
  starts: readonly LineupPlayerOut[],
  against: readonly LineupPlayerOut[] = [],
): Week => ({ league: league(id), starts, against, empty: [] });

const NOW = Date.parse("2027-09-12T12:00:00Z");

describe("the games of the week", () => {
  const games = [game("BUF", "KC"), game("NYJ", "MIA"), game("SF", "SEA")];
  const weeks = [
    week("1", [player("a", "MIA"), player("b", "KC")], [player("c", "NYJ")]),
    week("2", [player("c", "NYJ", { projected: 12 })]),
  ];

  it("counts a starter once for each league, and puts the most expected first", () => {
    const rows = gameRows(games, men(weeks));
    expect(rows.map((r) => [r.game.home, r.expected])).toEqual([
      ["KC", 10],
      ["MIA", 32],
    ]);
    expect(byWeight(rows)).toEqual(["MIA", "KC"]);
    expect(weightLine(rows[1]!.men, rows[1]!.expected)).toBe("3 starts, 32.0 expected points");
  });

  it("says both for a man who is on both sides", () => {
    const found = men(weeks).find((man) => man.player.playerId === "c")!;
    expect(found.side).toBe("both");
    expect(heldLine(found)).toBe("yours in League 2 · against you in League 1");
    expect(men(weeks).find((man) => man.player.playerId === "a")!.side).toBe("for");
    expect(men([week("1", [], [player("x", "KC")])])[0]!.side).toBe("against");
  });

  it("keeps the rank it is given within a kickoff, and Thursday above Sunday", () => {
    const all = [...games.slice(0, 2), game("DAL", "PHI", { kickoff: "2027-09-10T00:20:00Z" })];
    const rows = gameRows(
      all,
      men([week("1", [player("a", "KC"), player("b", "MIA")]), week("2", [player("d", "DAL")])]),
    );
    const found = slots(rows, kickoffHeading, ["MIA", "KC"]);
    expect(found.map((s) => s.rows.map((r) => r.game.home))).toEqual([["PHI"], ["MIA", "KC"]]);
  });
});

describe("what to fix before kickoff", () => {
  const games = [game("BUF", "KC"), game("NYJ", "MIA", { kickoff: "2027-09-12T11:00:00Z" })];
  const bad: Week = {
    league: league("1"),
    starts: [
      player("out", "KC", { injury: "Out" }),
      player("bye", "DAL"),
      player("gone", "MIA", { injury: "Out" }),
      player("fine", "BUF", { injury: "Questionable" }),
    ],
    against: [],
    empty: ["FLEX"],
  };

  it("names the empty spot, the man ruled out and the bye, and not a locked game", () => {
    expect(todos([bad], games, NOW).map((t) => t.what)).toEqual([
      "Your FLEX spot is empty",
      "Player out is ruled out",
      "Player bye is on a bye",
    ]);
  });

  it("says nothing of an empty spot once every game has started", () => {
    const later = Date.parse("2027-09-13T00:00:00Z");
    expect(todos([{ ...bad, starts: [] }], games, later)).toEqual([]);
  });

  it("says lineups can change only well before the first kickoff", () => {
    expect(early(games, Date.parse("2027-09-07T12:00:00Z"))).toBe(true);
    expect(early(games, NOW)).toBe(false);
  });
});

describe("one league's week", () => {
  const seat = (who: LineupPlayerOut | null, slot = "WR") => ({ slot, player: who });

  it("takes both sides from the matchup and the empty spots from the set lineup", () => {
    const lineup = {
      startersKnown: true,
      setSeats: [seat(player("a", "KC")), seat(null, "FLEX")],
      best: [],
    } as unknown as LineupOut;
    const both = {
      seats: [{ slot: "WR", mine: player("a", "KC"), theirs: player("b", "BUF") }],
    } as unknown as MatchupOut;
    const paired = weekOf(league("1"), lineup, both);
    expect(paired.empty).toEqual(["FLEX"]);
    expect(paired.against.map((p) => p.playerId)).toEqual(["b"]);
    const alone = weekOf(league("1"), lineup, null);
    expect([alone.starts.length, alone.against.length]).toEqual([1, 0]);
  });

  it("reads only leagues with a week to play, ten at most", () => {
    const all = [
      league("old", { over: true }),
      league("soon", { undrafted: true }),
      ...Array.from({ length: 12 }, (_, i) => league(String(i))),
    ];
    expect(playing(all)).toHaveLength(10);
  });
});

it("says the state, the channel and the points", () => {
  expect(stateLine(game("A", "B"))).toBe("on CBS in most places");
  expect(stateLine(game("A", "B", { state: "on", time: "Q3 4:12" }))).toBe(
    "Q3 4:12 · on CBS in most places",
  );
  expect(stateLine(game("A", "B", { state: "over" }))).toBe("Final");
  expect([pointsLine(null), pointsLine([3, 3]), pointsLine([3, 4.5])]).toEqual([
    "",
    "3.0 pts",
    "3.0 to 4.5 pts",
  ]);
});

describe("the page", () => {
  const seats = (ids: readonly string[]) =>
    ids.map((id) => ({ slot: "WR", player: player(id, "KC") }));

  const answers = (count: number, unreadable = "") =>
    vi.fn((url: string) => {
      const json = (body: unknown, status = 200) =>
        Promise.resolve({ status, json: () => Promise.resolve(body) });
      if (url.includes("/nfl/games")) {
        return json({ week: 2, games: [game("BUF", "KC")], scores: true, asOf: null });
      }
      if (url.includes("/users/me/leagues")) {
        return json(
          Array.from({ length: count }, (_, i) => ({
            leagueId: `10000000000000000${i}`,
            name: `Made-up ${i}`,
            season: "2027",
            status: "in_season",
            teams: 12,
            lastSeason: false,
          })),
        );
      }
      const asked = /sleeper\/leagues\/(\d+)\/lineup\?/.exec(url)?.[1];
      if (asked !== undefined) {
        if (asked === unreadable) return json({}, 500);
        return json({
          week: 2,
          holes: [],
          changes: [],
          closeCalls: [],
          notes: [],
          best: seats([`p${asked.slice(-1)}`]),
          startersKnown: false,
          opponent: null,
        });
      }
      return json([]);
    });

  const show = (fetch: ReturnType<typeof answers>) => {
    const data = new Map([["ontheclock.league.sleeperUser", "me"]]);
    const storage = {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, v),
      removeItem: (k: string) => void data.delete(k),
    };
    render(
      <SundayPlanApp
        serverUrl="https://example.test"
        storage={storage}
        fetch={fetch as unknown as LeagueFetch}
        now={() => NOW}
      />,
    );
  };

  afterEach(cleanup);

  it("says there is no league to read", async () => {
    show(answers(0));
    expect(await screen.findByText(/No league has a week to play/)).toBeTruthy();
  });

  it.each([1, 3, 10])("counts %i leagues and shows the game", async (count) => {
    show(answers(count));
    const said = `Counted ${count} of ${count} leagues.`;
    expect(await screen.findByText(said)).toBeTruthy();
    const game = screen.getByRole("heading", { name: /^BUF.* at KC/ });
    expect([...game.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
      "/app/teams/#team/BUF",
      "/app/teams/#team/KC",
    ]);
    expect(
      screen.getByText(
        `${count} ${count === 1 ? "start" : "starts"}, ${count * 10}.0 expected points`,
      ),
    ).toBeTruthy();
  });

  it("names a league it couldn't read and counts the rest", async () => {
    show(answers(3, "100000000000000001"));
    expect(await screen.findByText("Counted 2 of 3 leagues.")).toBeTruthy();
    expect(screen.getByText("Made-up 1 isn't counted: we couldn't read it.")).toBeTruthy();
  });
});
