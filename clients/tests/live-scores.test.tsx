/**
 * Scores that keep moving by themselves: while a Sleeper matchup is live an open Lineup
 * reads again every half minute (live-pace.ts), turns live just after a kickoff, and a
 * player's row says what he has just scored (gain.tsx). Time is moved by hand.
 */
import { act, cleanup, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut } from "../src/core/api.gen";
import { BestLineupTable } from "../src/league/BestLineup";
import { GAIN_SHOWN_MS, GainsOf, gainsBetween, gainWords, lineupPlayers } from "../src/league/gain";
import { POLL_MS } from "../src/league/keep-current";
import { Lineup } from "../src/league/Lineup";
import { AFTER_KICKOFF_MS, LIVE_MS, livePaceMs, liveWords } from "../src/league/live-pace";
import type { LeagueFetch } from "../src/league/load";
import { Starters } from "../src/league/Starters";

const START = Date.parse("2026-12-27T18:30:00Z"); // Sunday, half an hour into the early games
const KICKOFF = "2026-12-27T21:05:00Z";

const AHEAD: LineupPlayerOut = {
  playerId: "late",
  name: "Late Game",
  position: "WR",
  team: "ARI",
  injury: null,
  projected: 12,
  low: 4,
  high: 22,
  counted: null,
  kickoff: KICKOFF,
};
const playing = (playerId: string, scored: number): LineupPlayerOut => ({
  playerId,
  name: `Player ${playerId}`,
  position: "RB",
  team: "ATL",
  injury: null,
  projected: scored + 6,
  low: scored + 1,
  high: scored + 14,
  counted: null,
  locked: true,
  scored,
});

const BEFORE: LineupOut = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: true,
  oddsSet: 0.5,
  oddsBest: 0.5,
  oddsIfTheyFix: null,
  pointsSet: 100,
  pointsBest: 100,
  weeklySource: "sleeper",
  opponentPoints: 100,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [{ slot: "WR", player: AHEAD }],
  projectionsAt: new Date(START).toISOString(),
  rainPending: false,
};

function live(scored: number, week = 16): LineupOut {
  return {
    ...BEFORE,
    week,
    best: [
      { slot: "RB", player: playing("a", scored) },
      { slot: "WR", player: AHEAD },
    ],
    live: {
      points: scored,
      opponentPoints: 20,
      left: 2,
      opponentLeft: 3,
      rough: true,
      unscored: false,
      ended: false,
      known: true,
      asOf: null,
    },
  };
}

describe("how often a lineup is read again", () => {
  it("every half minute while a Sleeper matchup is live", () => {
    expect(livePaceMs(live(4), "sleeper", START)).toBe(LIVE_MS);
    expect(LIVE_MS).toBe(30_000);
  });

  it("at the usual pace for ESPN and Yahoo, whose scores a faster read doesn't change", () => {
    expect(livePaceMs(live(4), "espn", START)).toBeNull();
    expect(livePaceMs(live(4), "yahoo", START)).toBeNull();
  });

  it("at the usual pace when no kickoff is near", () => {
    expect(livePaceMs(BEFORE, "sleeper", Date.parse(KICKOFF) - POLL_MS - 1)).toBeNull();
    expect(livePaceMs({ ...BEFORE, best: [] }, "sleeper", START)).toBeNull();
  });

  it("just after the next kickoff when that comes before the usual read", () => {
    const now = Date.parse(KICKOFF) - 60_000;
    expect(livePaceMs(BEFORE, "sleeper", now)).toBe(60_000 + AFTER_KICKOFF_MS);
  });

  it("every half minute once a kickoff has passed and the answer doesn't count it yet", () => {
    const at = Date.parse(KICKOFF);
    expect(livePaceMs(BEFORE, "sleeper", at)).toBe(LIVE_MS);
    expect(livePaceMs(BEFORE, "sleeper", at + POLL_MS - 1)).toBe(LIVE_MS);
    // Long past: the schedule and the scores disagree, and asking faster settles nothing.
    expect(livePaceMs(BEFORE, "sleeper", at + POLL_MS)).toBeNull();
  });

  it("reads a kickoff of the set lineup too, and ignores one that isn't a time", () => {
    const set = { ...BEFORE, best: [], setSeats: [{ slot: "WR", player: AHEAD }] };
    expect(livePaceMs(set, "sleeper", Date.parse(KICKOFF) - 1_000)).toBe(1_000 + AFTER_KICKOFF_MS);
    const broken = { ...BEFORE, best: [{ slot: "WR", player: { ...AHEAD, kickoff: "soon" } }] };
    expect(livePaceMs(broken, "sleeper", START)).toBeNull();
  });

  it("is back at the usual pace once the matchup is final", () => {
    const done = live(30);
    const final = { ...done, live: { ...done.live!, left: 0, opponentLeft: 0 }, best: [] };
    expect(livePaceMs(final, "sleeper", START)).toBeNull();
  });

  it("says how scores stay current, by site", () => {
    expect(liveWords("sleeper")).toContain("every half minute");
    expect(liveWords("espn")).toContain("refresh");
    expect(liveWords(undefined)).toContain("refresh");
  });
});

describe("what a player has just scored", () => {
  it("is the change in the points as shown, up or down", () => {
    const gains = gainsBetween(
      [playing("a", 4.0), playing("b", 10), playing("c", 7.04)],
      [playing("a", 10.0), playing("b", 8), playing("c", 7.01)],
    );
    expect([...gains]).toEqual([
      ["a", 6],
      ["b", -2],
    ]);
  });

  it("has no floating point dust", () => {
    expect(gainsBetween([playing("a", 0.1)], [playing("a", 0.3)]).get("a")).toBe(0.2);
  });

  it("is nothing for a first score, an empty seat, or a player who left", () => {
    const gains = gainsBetween([AHEAD, null, playing("gone", 3)], [{ ...AHEAD, scored: 6 }, null]);
    expect(gains.size).toBe(0);
  });

  it("reads plus and a real minus", () => {
    expect(gainWords(6)).toBe("+6.0");
    expect(gainWords(-2)).toBe("−2.0");
  });
});

function table(lineup: LineupOut, current = true) {
  return (
    <GainsOf answer={lineup} week={lineup.week} players={lineupPlayers(lineup)} current={current}>
      <BestLineupTable lineup={lineup} />
      <Starters lineup={lineup} kept={false} onOpen={() => undefined} />
    </GainsOf>
  );
}

const marks = (root: Element): string[] =>
  [...root.querySelectorAll(".otl-gain")].map((mark) => mark.textContent ?? "");

describe("the mark on his row", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
    vi.setSystemTime(START);
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  const wait = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  it("shows on the lineup row and under his face, in place of the small line, then goes", async () => {
    const view = render(table(live(4)));
    expect(marks(view.container)).toEqual([]);
    expect(view.container.textContent).toContain("proj 10.0");
    view.rerender(table(live(10)));
    await wait(0);
    // Once on his lineup row, once under his face on This week.
    expect(marks(view.container)).toEqual(["+6.0", "+6.0"]);
    expect(view.container.textContent).not.toContain("proj 16.0");
    const figure = view.container.querySelector(".otl-seat-fig");
    expect(figure?.getAttribute("data-gain")).toBe("true");
    expect(view.container.querySelector(".otl-gain")?.getAttribute("aria-hidden")).toBe("true");
    await wait(GAIN_SHOWN_MS - 1);
    expect(marks(view.container)).toHaveLength(2);
    await wait(1);
    expect(marks(view.container)).toEqual([]);
    expect(view.container.textContent).toContain("proj 16.0");
    expect(view.container.querySelector(".otl-seat-fig")?.hasAttribute("data-gain")).toBe(false);
  });

  it("marks points taken back as down", async () => {
    const view = render(table(live(10)));
    view.rerender(table(live(8)));
    await wait(0);
    expect(marks(view.container)[0]).toBe("−2.0");
    expect(view.container.querySelector(".otl-gain")?.getAttribute("data-up")).toBe("false");
    expect(view.container.querySelector(".otl-seat-fig")?.getAttribute("data-gain")).toBe("false");
  });

  it("starts its few seconds again when he scores again", async () => {
    const view = render(table(live(4)));
    view.rerender(table(live(10)));
    await wait(GAIN_SHOWN_MS - 1_000);
    view.rerender(table(live(13)));
    await wait(GAIN_SHOWN_MS - 1_000);
    expect(marks(view.container)[0]).toBe("+3.0");
    await wait(1_000);
    expect(marks(view.container)).toEqual([]);
  });

  it("keeps a mark through a read that changes nothing", async () => {
    const view = render(table(live(4)));
    view.rerender(table(live(10)));
    await wait(1_000);
    view.rerender(table(live(10)));
    await wait(1_000);
    expect(marks(view.container)[0]).toBe("+6.0");
  });

  it("says nothing against the last visit's answer, or after it", async () => {
    const view = render(table(live(4), false));
    view.rerender(table(live(10)));
    await wait(0);
    expect(marks(view.container)).toEqual([]);
    view.rerender(table(live(12)));
    await wait(0);
    expect(marks(view.container)[0]).toBe("+2.0");
  });

  it("says nothing across a change of week", async () => {
    const view = render(table(live(14, 16)));
    view.rerender(table(live(3, 17)));
    await wait(0);
    expect(marks(view.container)).toEqual([]);
  });

  it("says nothing of a row with no provider around it", () => {
    const view = render(<BestLineupTable lineup={live(4)} />);
    expect(marks(view.container)).toEqual([]);
  });
});

describe("an open Lineup during games", () => {
  const SERVER = "https://ontheclock.example";

  function answer(status: number, body: unknown = {}) {
    return { status, json: () => Promise.resolve(body) };
  }

  function visibility(state: "visible" | "hidden"): void {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
    document.dispatchEvent(new Event("visibilitychange"));
  }

  function server(first: LineupOut) {
    const state = { body: first, urls: [] as string[] };
    const fetch: LeagueFetch = (url) => {
      state.urls.push(url);
      if (!url.includes("/lineup")) return Promise.resolve(answer(404));
      return Promise.resolve(answer(200, state.body));
    };
    return { state, fetch, reads: () => state.urls.filter((u) => u.includes("/lineup")).length };
  }

  function open(fetch: LeagueFetch, platform: "sleeper" | "espn" = "sleeper") {
    return render(
      <Lineup
        serverUrl={SERVER}
        token="league-token-0123456789"
        platform={platform}
        username="me"
        now={() => Date.now()}
        fetch={fetch}
        leagueId="1180208371531350016"
      />,
    );
  }

  const time = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  beforeEach(() => {
    vi.useFakeTimers({
      toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"],
    });
    vi.setSystemTime(START);
    visibility("visible");
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    visibility("visible");
  });

  it("reads every half minute, and the new points come with their mark", async () => {
    const { state, fetch, reads } = server(live(4));
    const view = open(fetch);
    await time(0);
    expect(reads()).toBe(1);
    await time(LIVE_MS - 100);
    expect(reads()).toBe(1);
    state.body = live(10);
    await time(200);
    expect(reads()).toBe(2);
    expect(marks(view.container)).toContain("+6.0");
    await time(LIVE_MS);
    expect(reads()).toBe(3);
  });

  it("goes on at half a minute for as long as the games do, never faster", async () => {
    const { fetch, reads } = server(live(4));
    open(fetch);
    await time(0);
    // A step for each read: the page draws between them.
    await time(500);
    for (let read = 0; read < 10; read += 1) await time(LIVE_MS);
    expect(reads()).toBe(11);
  });

  it("an ESPN league keeps the five minutes", async () => {
    const { fetch, reads } = server(live(4));
    open(fetch, "espn");
    await time(0);
    await time(POLL_MS - 1_000);
    expect(reads()).toBe(1);
    await time(2_000);
    expect(reads()).toBe(2);
  });

  it("reads nothing while hidden, and at once on waking after half a minute", async () => {
    const { fetch, reads } = server(live(4));
    open(fetch);
    await time(0);
    visibility("hidden");
    await time(10 * LIVE_MS);
    expect(reads()).toBe(1);
    visibility("visible");
    await time(0);
    expect(reads()).toBe(2);
  });

  it("a wake within the half minute sends nothing", async () => {
    const { fetch, reads } = server(live(4));
    open(fetch);
    await time(0);
    visibility("hidden");
    await time(LIVE_MS - 2_000);
    visibility("visible");
    await time(0);
    expect(reads()).toBe(1);
  });

  it("left open before a kickoff, it turns live by itself just after", async () => {
    vi.setSystemTime(Date.parse(KICKOFF) - 2 * 60_000);
    const { state, fetch, reads } = server(BEFORE);
    const view = open(fetch);
    await time(0);
    state.body = live(0.5);
    await time(2 * 60_000 + AFTER_KICKOFF_MS - 100);
    expect(reads()).toBe(1);
    await time(200);
    expect(reads()).toBe(2);
    expect(view.container.querySelector('[data-stage="live"]')).not.toBeNull();
    // And from then on at the live pace.
    await time(LIVE_MS);
    expect(reads()).toBe(3);
  });

  it("stops asking faster once the matchup is final", async () => {
    const { state, fetch, reads } = server(live(4));
    open(fetch);
    await time(0);
    const done = live(30);
    state.body = {
      ...done,
      live: { ...done.live!, left: 0, opponentLeft: 0, rough: false },
      best: [{ slot: "RB", player: { ...playing("a", 30), low: 30, high: 30, projected: 30 } }],
    };
    await time(LIVE_MS + 100);
    expect(reads()).toBe(2);
    await time(POLL_MS - 1_000);
    expect(reads()).toBe(2);
    await time(2_000);
    expect(reads()).toBe(3);
  });

  it("says in About these numbers that scores are read by themselves", async () => {
    const { fetch } = server(live(4));
    const view = open(fetch);
    await time(0);
    expect(view.container.textContent).toContain("read again every half minute");
    expect(view.container.textContent).not.toContain("Refresh to update");
  });
});
