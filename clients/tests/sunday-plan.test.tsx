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
  phaseOf,
  slots,
  todos,
  weekOf,
  type Week,
} from "../src/sundayplan/model";
import { SundayPlanApp } from "../src/sundayplan/SundayPlanApp";
import { moving, playing } from "../src/sundayplan/use-weeks";
import { Game } from "../src/sundayplan/GameCard";
import {
  badge,
  countedLine,
  heldLine,
  pointsLine,
  shortName,
  stateLine,
  weightLine,
} from "../src/sundayplan/words";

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

describe("when lineups are kept current", () => {
  const at = Date.parse("2027-09-12T17:00:00Z");
  it.each([
    ["on", at + 5 * 3_600_000, true],
    ["before", at - 2 * 3_600_000, true],
    ["before", at + 10 * 60_000, true], // the feed is a little behind
    ["before", at - 4 * 3_600_000, false],
    ["before", at + 4 * 3_600_000, false],
    ["over", at + 60_000, false],
    ["postponed", at - 60_000, false],
  ] as const)("a game that is %s", (state, now, want) => {
    expect(moving([game("BUF", "KC", { state })], now)).toBe(want);
  });

  it("a game with no time yet asks for nothing", () => {
    expect(moving([game("BUF", "KC", { kickoff: null })], at)).toBe(false);
  });
});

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
  expect(stateLine(game("A", "B"))).toBe("CBS");
  expect(stateLine(game("A", "B", { state: "on", time: "Q3 4:12" }))).toBe("Q3 4:12, CBS");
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

  const show = (fetch: ReturnType<typeof answers>, now: () => number = () => NOW) => {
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
        now={now}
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
    const said =
      count === 1
        ? "Your starters and your opponent's in Made-up 0."
        : `Counted ${count} of ${count} leagues.`;
    expect(await screen.findByText(said)).toBeTruthy();
    const game = screen.getByRole("heading", { name: /^BUF.* at KC/ });
    expect([...game.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
      "/app/teams/#team/BUF",
      "/app/teams/#team/KC",
    ]);
    const starts = count === 1 ? "start" : "starts";
    const bar = screen.getByRole("img", {
      name: `${count} ${starts}, ${count * 10}.0 expected points`,
    });
    expect(bar).toBeTruthy();
    // With one league its name is said once on the whole page.
    if (count === 1) expect(document.body.textContent?.split("Made-up 0")).toHaveLength(2);
  });

  describe("a page left open", () => {
    const KICKOFF = Date.parse("2027-09-12T17:00:00Z");
    const lineups = (fetch: ReturnType<typeof answers>): number =>
      fetch.mock.calls.filter(([url]) => url.includes("/lineup?")).length;
    const look = (state: "visible" | "hidden"): void => {
      vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
      document.dispatchEvent(new Event("visibilitychange"));
    };

    afterEach(() => {
      vi.useRealTimers();
      vi.restoreAllMocks();
    });

    it.each([
      ["two hours before a kickoff", 2, true],
      ["the evening before", 14, false],
    ])("%s", async (_, hours, again) => {
      vi.useFakeTimers({ now: KICKOFF - hours * 3_600_000 });
      const fetch = answers(1);
      show(fetch, () => Date.now());
      await vi.advanceTimersByTimeAsync(1_000);
      expect(lineups(fetch)).toBe(1);
      await vi.advanceTimersByTimeAsync(4 * 60_000);
      expect(lineups(fetch)).toBe(1);
      await vi.advanceTimersByTimeAsync(2 * 60_000);
      expect(lineups(fetch)).toBe(again ? 2 : 1);
    });

    it("reads nothing while hidden, and at once when looked at again", async () => {
      vi.useFakeTimers({ now: KICKOFF - 2 * 3_600_000 });
      const fetch = answers(1);
      show(fetch, () => Date.now());
      await vi.advanceTimersByTimeAsync(1_000);
      look("hidden");
      await vi.advanceTimersByTimeAsync(20 * 60_000);
      expect(lineups(fetch)).toBe(1);
      look("visible");
      await vi.advanceTimersByTimeAsync(1_000);
      expect(lineups(fetch)).toBe(2);
    });
  });

  it("names a league it couldn't read and counts the rest", async () => {
    show(answers(3, "100000000000000001"));
    expect(await screen.findByText("Counted 2 of 3 leagues.")).toBeTruthy();
    expect(screen.getByText("Made-up 1 isn't counted: we couldn't read it.")).toBeTruthy();
  });
});

describe("the game cards", () => {
  afterEach(cleanup);

  const sighted = (id: string, platform: MyLeague["platform"], name: string): Week => ({
    league: league(id, { platform }),
    starts: [player(platform === "espn" ? "111" : "222", "KC", { name })],
    against: [player(platform === "espn" ? "333" : "444", "BUF", { name: `Foe ${id}` })],
    empty: [],
  });

  const draw = (weeks: readonly Week[], more: Partial<NflGameOut> = {}, many = true) => {
    const [row] = gameRows([game("BUF", "KC", more)], men(weeks));
    render(<Game row={row!} top fresh turn={undefined} many={many} most={row!.expected} />);
  };

  const faces = (): string[] =>
    [...document.querySelectorAll("img.op-head")].map((img) => img.getAttribute("src") ?? "");

  it.each([
    ["espn", "espncdn.com"],
    ["sleeper", "sleepercdn.com"],
  ] as const)("asks %s's picture host for an %s league's men", (platform, host) => {
    draw([sighted("1", platform, "Jarek Harlow")]);
    expect(faces()).toHaveLength(2);
    for (const src of faces()) expect(src).toContain(host);
  });

  it("asks each site for its own men when both are played", () => {
    draw([sighted("1", "espn", "A One"), sighted("2", "sleeper", "B Two")]);
    expect(faces().filter((src) => src.includes("espncdn"))).toHaveLength(2);
    expect(faces().filter((src) => src.includes("sleepercdn"))).toHaveLength(2);
  });

  it("puts yours and theirs in two columns, both ways under them", () => {
    const both = player("7", "KC", { name: "Two Sides" });
    draw([sighted("1", "sleeper", "Mine Only"), week("2", [both]), week("3", [], [both])]);
    const names = (side: string): string =>
      document.querySelector(`.osp-${side}`)?.textContent ?? "";
    expect(names("for")).toContain("Cheer for");
    expect(names("for")).toContain("Mine Only");
    expect(names("against")).toContain("Foe 1");
    expect(names("both")).toContain("yours in League 2 · against you in League 3");
  });

  it("draws both clubs' logos, the score between them and the postponed word", () => {
    draw([sighted("1", "sleeper", "A One")], { state: "on", awayScore: 17, homeScore: 24 });
    expect(document.querySelectorAll(".ont-logo")).toHaveLength(2);
    expect(screen.getByRole("heading", { name: /^BUF.* at KC/ }).textContent).toContain("17–24");
    expect(screen.getByText("BUF 17, KC 24.")).toBeTruthy();
    cleanup();
    draw([sighted("1", "sleeper", "A One")], { state: "postponed" });
    expect(screen.getByText("Postponed")).toBeTruthy();
  });

  it("says no league beside a man when there is only one", () => {
    draw([sighted("1", "sleeper", "A One")], {}, false);
    expect(document.body.textContent).not.toContain("League 1");
  });

  it("shortens a long name for half a phone, never a defense's", () => {
    expect(shortName("Jarek Harlow")).toBe("J. Harlow");
    expect(shortName("BUF D/ST")).toBe("BUF D/ST");
    expect(shortName("ARI Defense")).toBe("ARI Defense");
    expect(shortName("Cher")).toBe("Cher");
    expect(badge(men([week("1", [player("a", "KC")])])[0]!)).toBe("League 1");
  });

  it("says how many leagues are read", () => {
    const two = [league("1"), league("2")];
    expect(countedLine(two, 0, 2)).toBe("Reading 1 of 2 leagues…");
    expect(countedLine(two, 1, 0)).toBe("Counted 1 of 2 leagues.");
    expect(countedLine([league("1")], 0, 1)).toBe("Reading your league…");
    expect(countedLine([league("1")], 0, 0)).toBe("");
  });
});

describe("the page through the day", () => {
  it("drops an empty spot and a bye once no game is left to fill them", () => {
    const games = [game("BUF", "KC", { state: "over" })];
    const week1: Week = {
      league: league("1"),
      starts: [player("bye", "DAL")],
      against: [],
      empty: ["FLEX"],
    };
    expect(todos([week1], games, Date.parse("2027-09-13T00:00:00Z"))).toEqual([]);
  });

  it("knows a game on, one to come and one done with", () => {
    expect(phaseOf(game("A", "B", { state: "on" }))).toBe("on");
    expect(phaseOf(game("A", "B", { state: "over" }))).toBe("over");
    expect(phaseOf(game("A", "B", { state: "canceled" }))).toBe("over");
    expect(phaseOf(game("A", "B", { state: "postponed" }))).toBe("coming");
    expect(phaseOf(game("A", "B"))).toBe("coming");
  });
});
