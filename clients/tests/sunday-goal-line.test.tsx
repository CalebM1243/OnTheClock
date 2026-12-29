/** "Turn this on" on Your Sunday (#2874): a starter near the goal line brings his game up. */
import { act, cleanup, render, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupPlayerOut, NflGameOut } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { gameRows, men, slots, type Week } from "../src/sundayplan/model";
import { SundayPlanApp } from "../src/sundayplan/SundayPlanApp";
import {
  driveFor,
  isFresh,
  nearNow,
  usePinned,
  withPinned,
  STAYS_MS,
} from "../src/sundayplan/near";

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
    state: "on",
    channel: "FOX",
    awayScore: 0,
    homeScore: 0,
    time: "Q2 4:12",
    ball: null,
    redZone: false,
    ...more,
  }) as NflGameOut;

const week = (starts: LineupPlayerOut[], against: LineupPlayerOut[] = []): Week => ({
  league: {
    platform: "sleeper",
    leagueId: "1",
    name: "Made up",
    teams: 12,
    username: "me",
    undrafted: false,
    draftAt: null,
    over: false,
    readAt: null,
  },
  starts,
  against,
  empty: [],
});

const rowsOf = (games: NflGameOut[], starts: LineupPlayerOut[], against?: LineupPlayerOut[]) =>
  gameRows(games, men([week(starts, against)]));

const near = (more: Partial<NflGameOut> = {}) =>
  game("BUF", "KC", { ball: "BUF", redZone: true, ...more });

describe("who is near the goal line", () => {
  const of = (starter: LineupPlayerOut, g = near()) => {
    const [row] = rowsOf([g], [starter]);
    const man = row?.men[0];
    return man && driveFor(man, g);
  };

  it("is a scorer whose club has the ball, not a defense or a man ruled out", () => {
    expect(of(player("a", "BUF"))).toBe("near");
    expect(of(player("a", "BUF"), near({ redZone: false }))).toBe("ball");
    expect(of(player("a", "KC"))).toBeUndefined();
    expect(of(player("a", "BUF", { position: "DEF" }))).toBeUndefined();
    expect(of(player("a", "BUF", { injury: "Out" }))).toBeUndefined();
  });

  it("is nobody at the half, in a delay, when over or on an old read", () => {
    expect(of(player("a", "BUF"), near({ time: "Half" }))).toBeUndefined();
    expect(of(player("a", "BUF"), near({ state: "postponed" }))).toBeUndefined();
    expect(of(player("a", "BUF"), near({ state: "over" }))).toBeUndefined();
    const rows = rowsOf([near()], [player("a", "BUF")]);
    const read = "2027-09-12T17:00:00Z";
    expect(isFresh(read, Date.parse(read) + 180_000)).toBe(true);
    expect(isFresh(read, Date.parse(read) + 181_000)).toBe(false);
    expect(isFresh(null, 0)).toBe(false);
    expect(nearNow(rows, false).size).toBe(0);
  });

  it("names yours before one against you", () => {
    const rows = rowsOf(
      [near()],
      [player("a", "BUF", { projected: 1 })],
      [player("b", "BUF", { projected: 30 })],
    );
    expect(nearNow(rows, true).get("KC")?.player.playerId).toBe("a");
  });
});

describe("the order of the games", () => {
  it("puts a pinned game in its own group before the games that are on", () => {
    const rows = rowsOf(
      [game("SF", "SEA", { state: "over" }), game("NYJ", "MIA"), game("BUF", "KC")],
      [player("a", "SEA"), player("b", "MIA"), player("c", "KC")],
    );
    const head = (kickoff: string | null): string => kickoff ?? "";
    const group = (list: typeof rows) =>
      slots(
        list,
        head,
        list.map((row) => row.game.home),
      );
    const shown = withPinned(rows, new Set(["KC"]), group);
    expect(shown.map((slot) => slot.rows.map((row) => row.game.home))).toEqual([
      ["KC"],
      ["SEA", "MIA"],
    ]);
    expect(shown[0]?.head).toBe("On now");
  });
});

describe("Your Sunday's order holds for a minute", () => {
  beforeEach(() => vi.useFakeTimers({ now: 0 }));
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  const rows = rowsOf([near()], [player("a", "BUF")]);
  const none = new Map();
  const here = nearNow(rows, true);
  let held: ReadonlySet<string> = new Set();
  function Probe(props: { near: typeof here; list?: typeof rows }): null {
    held = usePinned(props.list ?? rows, props.near, Date.now(), Date.now() + 180_000);
    return null;
  }

  it("keeps the game up after the drive ends, then lets it go", () => {
    const view = render(<Probe near={here} />);
    view.rerender(<Probe near={none} />);
    expect(held.has("KC")).toBe(true);
    void act(() => {
      vi.advanceTimersByTime(STAYS_MS - 1);
    });
    expect(held.has("KC")).toBe(true);
    void act(() => {
      vi.advanceTimersByTime(2);
    });
    expect(held.has("KC")).toBe(false);
  });

  it("lets it go at once at the half", () => {
    const view = render(<Probe near={here} />);
    view.rerender(
      <Probe near={none} list={rowsOf([near({ time: "Half" })], [player("a", "BUF")])} />,
    );
    expect(held.has("KC")).toBe(false);
  });
});

describe("the page", () => {
  afterEach(cleanup);

  const show = (asOf: string) => {
    const lineup = {
      week: 2,
      holes: [],
      changes: [],
      closeCalls: [],
      notes: [],
      best: [{ slot: "WR", player: player("a", "BUF", { name: "Jarek Harlow" }) }],
      startersKnown: false,
      opponent: null,
    };
    const fetch = vi.fn((url: string) => {
      const body = url.includes("/nfl/games")
        ? { week: 2, games: [near()], scores: true, asOf }
        : url.includes("/users/me/leagues")
          ? [
              {
                leagueId: "100000000000000000",
                name: "Made up",
                season: "2027",
                status: "in_season",
                teams: 12,
                lastSeason: false,
              },
            ]
          : url.includes("/lineup?")
            ? lineup
            : [];
      return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    });
    const data = new Map([["ontheclock.league.sleeperUser", "me"]]);
    render(
      <SundayPlanApp
        serverUrl="https://example.test"
        storage={{
          getItem: (k) => data.get(k) ?? null,
          setItem: (k, v) => void data.set(k, v),
        }}
        fetch={fetch as unknown as LeagueFetch}
        now={() => Date.parse("2027-09-12T18:00:00Z")}
      />,
    );
  };

  it("says which game to turn on, on which channel, with a ring on the man", async () => {
    show("2027-09-12T17:59:00Z");
    const words = "Turn this on: J. Harlow, near the goal line, on FOX";
    await waitFor(() => expect(document.querySelector(".osp-top")?.textContent).toBe(words));
    expect(document.querySelector('[data-drive="near"]')).not.toBeNull();
    expect(document.querySelector(".osp-slot h2")?.textContent).toBe("On now");
  });

  it("says nothing of it when the scores are old", async () => {
    show("2027-09-12T17:00:00Z");
    await waitFor(() => expect(document.querySelector(".osp-game")).not.toBeNull());
    await waitFor(() => expect(document.body.textContent).toContain("Harlow"));
    expect(document.body.textContent).not.toContain("Turn this on");
    expect(document.querySelector("[data-drive]")).toBeNull();
  });
});
