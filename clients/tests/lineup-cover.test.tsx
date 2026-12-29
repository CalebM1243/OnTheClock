import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut, WaiverAdvice, WaiverMove, WaiverPlayer } from "../src/core/api.gen";
import { coverText, coverTexts, slotTakes } from "../src/league/cover";
import { Lineup } from "../src/league/Lineup";
import type { LeagueFetch } from "../src/league/load";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const SERVER = "https://ontheclock.example";
const NOW = Date.parse("2026-12-15T12:10:00Z");

function player(name: string, position: string, team = "TEN"): WaiverPlayer {
  return {
    playerId: name,
    name,
    position,
    team,
    injury: null,
    perGame: 10,
    updatedAt: null,
    statusChanged: false,
    averaged: false,
    counted: null,
    projected: 10,
  };
}

function move(add: WaiverPlayer, extra: Partial<WaiverMove> = {}): WaiverMove {
  return {
    add,
    drop: null,
    gain: 40.6,
    bid: null,
    overLimit: null,
    toIr: null,
    weeksLeft: null,
    fromNextWeek: false,
    addable: "now",
    after: [],
    dropStarts: false,
    ...extra,
  };
}

function advice(...moves: WaiverMove[]): WaiverAdvice {
  return {
    played: [],
    season: 2026,
    week: 4,
    budgetLeft: null,
    projectionsAt: null,
    starters: [],
    roster: [],
    moves,
    streams: [],
    linesAt: null,
    injuriesAt: null,
    trendingAt: null,
    newsWindow: null,
    refreshSeconds: null,
    resting: [],
    trending: [],
    alerts: [],
    hasDefenders: false,
    weeklySource: "sleeper",
    smallMoves: false,
    wednesdayForecast: false,
    lockHold: "",
    keepsPlayers: false,
    irReturns: [],
    lookAgain: null,
    guillotine: null,
  };
}

const WARD = player("Cam Ward", "QB");

function lineup(slot: string, fixed = false): LineupOut {
  const range = {
    low: 3,
    high: 18,
    locked: false,
    rain: false,
    counted: null,
  };
  const dart = {
    playerId: "dart",
    name: "Jaxson Dart",
    position: "QB",
    team: "NYG",
    injury: "IR",
    projected: 0,
    ...range,
  };
  const fresh = { ...dart, playerId: "fresh", name: "Fresh Back", injury: null, projected: 10 };
  return {
    week: 4,
    team: "Little Lambs",
    opponent: "Rams",
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: false,
    oddsSet: 0.3,
    oddsBest: 0.4,
    oddsIfTheyFix: null,
    pointsSet: 90,
    pointsBest: 100,
    weeklySource: "sleeper",
    opponentPoints: null,
    holes: [
      {
        slot,
        player: dart,
        reason: "IR",
        fix: fixed
          ? { start: fresh, sit: null, pointsChange: 10, oddsChange: 0.05, moves: [] }
          : null,
      },
    ],
    changes: [],
    upside: null,
    closeCalls: [],
    best: [{ slot: "WR", player: fresh }],
    projectionsAt: "2026-12-15T12:00:00Z",
    rainPending: false,
  };
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

interface Run {
  readonly urls: string[];
  readonly opened: string[];
}

function show(
  lineupBody: LineupOut,
  waivers: () => Promise<{ status: number; json: () => Promise<unknown> }>,
  platform: "sleeper" | "espn" = "sleeper",
): Run {
  const run: Run = { urls: [], opened: [] };
  const fetch: LeagueFetch = (url) => {
    run.urls.push(url);
    return url.endsWith("/lineup") || url.includes("/lineup?")
      ? Promise.resolve(answer(200, lineupBody))
      : waivers();
  };
  render(
    <Lineup
      serverUrl={SERVER}
      fetch={fetch}
      token={TOKEN}
      platform={platform}
      leagueId={LEAGUE}
      username={platform === "sleeper" ? "me" : null}
      now={() => NOW}
      onOpenTab={(id) => run.opened.push(id)}
    />,
  );
  return run;
}

const said = (): string => screen.getByText(/No one on your bench fits/).textContent ?? "";

describe("a spot nobody on the bench can fill names the pickup the Waivers tab lists", () => {
  it("says who is free now, and the button opens Waivers", async () => {
    const run = show(lineup("QB"), () => Promise.resolve(answer(200, advice(move(WARD)))));
    await waitFor(() => expect(said()).toContain("Free now: Cam Ward (QB · TEN)."));
    expect(said()).toBe("No one on your bench fits. Free now: Cam Ward (QB · TEN).");
    fireEvent.click(screen.getByRole("button", { name: "See the pickup on Waivers" }));
    expect(run.opened).toEqual(["waivers"]);
    expect(run.urls.filter((u) => u.includes("/waivers"))).toHaveLength(1);
  });

  it("has one way to Waivers for two such spots", async () => {
    const one = lineup("QB");
    const two = {
      ...one,
      holes: [...one.holes, { slot: "K", player: null, reason: "empty", fix: null }],
    };
    const kicker = move(player("Kick Er", "K"));
    show(two, () => Promise.resolve(answer(200, advice(move(WARD), kicker))));
    await screen.findByText(/Free now: Kick Er/);
    expect(screen.getAllByRole("button", { name: "See the pickup on Waivers" })).toHaveLength(1);
  });

  it("says to put in a claim when he can only be claimed", async () => {
    show(lineup("QB"), () =>
      Promise.resolve(answer(200, advice(move(WARD, { addable: "claim" })))),
    );
    await waitFor(() => expect(said()).toContain("Put in a claim for Cam Ward (QB · TEN)."));
  });

  it.each([
    ["not today", move(WARD, { addable: "no" })],
    ["can't be told", move(WARD, { addable: "unknown" })],
    ["his game has started", move(WARD, { fromNextWeek: true })],
    ["a different position", move(player("Some Back", "RB"))],
  ])("names nobody when %s", async (_why, listed) => {
    const run = show(lineup("QB"), () => Promise.resolve(answer(200, advice(listed))));
    await waitFor(() => expect(run.urls.some((u) => u.includes("/waivers"))).toBe(true));
    await new Promise((r) => setTimeout(r, 20));
    expect(said()).toBe("No one on your bench fits.");
    expect(screen.queryByRole("button", { name: "See the pickup on Waivers" })).toBeNull();
  });

  it("says it is looking while it loads, then names the pickup", async () => {
    let release: () => void = () => {};
    const slow = new Promise<ReturnType<typeof answer>>((resolve) => {
      release = () => resolve(answer(200, advice(move(WARD))));
    });
    show(lineup("QB"), () => slow);
    await waitFor(() => expect(said()).toContain("Looking on waivers…"));
    expect(screen.getByRole("button", { name: "See the pickup on Waivers" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    release();
    await waitFor(() => expect(said()).toContain("Free now"));
    expect(said()).not.toContain("Looking for");
  });

  it("says the check failed, not that nobody is free, and a second try finds him", async () => {
    let tries = 0;
    const run = show(lineup("QB"), () => {
      tries += 1;
      return tries === 1
        ? Promise.reject(new Error("offline"))
        : Promise.resolve(answer(200, advice(move(WARD))));
    });
    await waitFor(() => expect(said()).toContain("Couldn't check for free players."));
    expect(said()).not.toContain("Free now");
    expect(screen.getByRole("button", { name: "See the pickup on Waivers" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(said()).toContain("Free now: Cam Ward (QB · TEN)."));
    expect(said()).not.toContain("Couldn't check");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(run.urls.filter((u) => u.includes("/waivers"))).toHaveLength(2);
  });

  it("says the check failed when the server answers with an error", async () => {
    show(lineup("QB"), () => Promise.resolve(answer(503)));
    await waitFor(() => expect(said()).toContain("Couldn't check for free players."));
  });

  it("a late answer from a request given up on does not undo the second try", async () => {
    const waiting: Array<() => void> = [];
    let tries = 0;
    show(lineup("QB"), () => {
      tries += 1;
      if (tries === 1) return Promise.reject(new Error("offline"));
      return new Promise((resolve) => waiting.push(() => resolve(answer(200, advice(move(WARD))))));
    });
    await waitFor(() => screen.getByRole("button", { name: "Try again" }));
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(said()).toContain("Looking on waivers…"));
    waiting.forEach((release) => release());
    await waitFor(() => expect(said()).toContain("Free now"));
  });

  it("makes no waiver request when the spot has a fix", async () => {
    const run = show(lineup("QB", true), () => Promise.resolve(answer(200, advice(move(WARD)))));
    await waitFor(() => screen.getByRole("heading", { name: "Week 4 lineup" }));
    await new Promise((r) => setTimeout(r, 20));
    expect(run.urls.some((u) => u.includes("/waivers"))).toBe(false);
  });

  it("reads the ESPN answer for an ESPN league", async () => {
    const run = show(lineup("QB"), () => Promise.resolve(answer(200, advice(move(WARD)))), "espn");
    await waitFor(() => expect(said()).toContain("Free now"));
    expect(run.urls.some((u) => u.includes("/espn/leagues/") && u.endsWith("/waivers"))).toBe(true);
  });
});

describe("which positions fit which slot", () => {
  it.each([
    ["QB", "QB", true],
    ["QB", "RB", false],
    ["FLEX", "RB", true],
    ["FLEX", "WR", true],
    ["FLEX", "TE", true],
    ["FLEX", "QB", false],
    ["SUPER_FLEX", "QB", true],
    ["REC_FLEX", "RB", false],
    ["WRRB_FLEX", "RB", true],
    ["K", "K", true],
    ["QB", null, false],
    ["NOPE", "QB", false],
  ])("%s takes %s: %s", (slot, position, expected) => {
    expect(slotTakes(slot, position)).toBe(expected);
  });

  it("takes the first listed pickup that fits, and says nothing without an answer", () => {
    const back = player("Some Back", "RB");
    const list = advice(move(back), move(WARD));
    expect(coverText("QB", list)).toBe("Free now: Cam Ward (QB · TEN).");
    expect(coverText("FLEX", list)).toBe("Free now: Some Back (RB · TEN).");
    expect(coverText("QB", null)).toBe("");
  });
});

describe("who is named for which spot", () => {
  const withPoints = (name: string, projected: number, counted: number | null = null) =>
    move({ ...player(name, "QB"), projected, counted });

  it("passes over a pickup who scores nothing this week and keeps looking", () => {
    const list = advice(withPoints("Out", 0), withPoints("Bye", 9, 0), withPoints("Plays", 8));
    expect(coverText("QB", list)).toBe("Free now: Plays (QB · TEN).");
  });

  it("names nobody when everyone listed scores nothing", () => {
    expect(coverText("QB", advice(withPoints("Out", 0), withPoints("Bye", 9, 0)))).toBe("");
  });

  it("counts what the advice counts him for, not only the projection", () => {
    expect(coverText("QB", advice(withPoints("Doubt", 9, 0), withPoints("Fine", 5)))).toBe(
      "Free now: Fine (QB · TEN).",
    );
  });

  it("gives each open spot the next listed player, never the same man twice", () => {
    const list = advice(withPoints("One", 8), withPoints("Two", 7));
    const holes = [
      { slot: "QB", fix: null },
      { slot: "SUPER_FLEX", fix: null },
      { slot: "QB", fix: null },
    ];
    expect(coverTexts(holes, list)).toEqual([
      "Free now: One (QB · TEN).",
      "Free now: Two (QB · TEN).",
      "",
    ]);
  });

  it("leaves a spot that has a fix alone, and takes nobody for it", () => {
    const list = advice(withPoints("One", 8));
    const holes = [
      { slot: "QB", fix: {} },
      { slot: "QB", fix: null },
    ];
    expect(coverTexts(holes, list)).toEqual(["", "Free now: One (QB · TEN)."]);
  });

  it("says to put in a claim for the next one when it can only be claimed", () => {
    const list = advice(move(WARD, { addable: "claim" }), withPoints("Later", 5));
    expect(coverText("QB", list)).toBe("Put in a claim for Cam Ward (QB · TEN).");
  });
});

describe("a pickup who can't be added today", () => {
  it("is passed over for the next one, as the phone message does", () => {
    const list = advice(move(WARD, { addable: "no" }), move(player("Backup", "QB"), {}));
    expect(coverText("QB", list)).toBe("Free now: Backup (QB · TEN).");
    const unknown = advice(move(WARD, { addable: "unknown" }), move(player("Later", "QB")));
    expect(coverText("QB", unknown)).toBe("Free now: Later (QB · TEN).");
  });
});

describe("switching leagues", () => {
  it("never shows the old league's player once the new league's answer can't be read", async () => {
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/lineup")) return Promise.resolve(answer(200, lineup("QB")));
      return Promise.resolve(
        url.includes("/leagues/111/waivers") ? answer(200, advice(move(WARD))) : answer(503),
      );
    };
    const props = {
      serverUrl: SERVER,
      fetch,
      token: TOKEN,
      platform: "sleeper" as const,
      username: "me",
      now: () => NOW,
    };
    const { rerender } = render(<Lineup {...props} leagueId="111" />);
    await waitFor(() => expect(said()).toContain("Free now: Cam Ward"));
    rerender(<Lineup {...props} leagueId="222" />);
    await waitFor(() => screen.getByText(/No one on your bench fits/));
    await new Promise((r) => setTimeout(r, 30));
    expect(said()).toBe("No one on your bench fits. Couldn't check for free players.");
  });
});

/** A lineup page whose lineup, waivers answers and clock the test steers; `wake` is a
 * phone coming back after 3 minutes, which reads the lineup again. */
function steered(initial: LineupOut) {
  const state = {
    lineup: initial,
    clock: NOW,
    waivers: (_url: string): Promise<ReturnType<typeof answer>> => Promise.reject(new Error("x")),
    waiverUrls: [] as string[],
  };
  const fetch: LeagueFetch = (url) => {
    if (url.includes("/lineup")) return Promise.resolve(answer(200, state.lineup));
    state.waiverUrls.push(url);
    return state.waivers(url);
  };
  const props = {
    serverUrl: SERVER,
    fetch,
    token: TOKEN,
    platform: "sleeper" as const,
    username: "me",
    now: () => state.clock,
  };
  const wake = async (): Promise<void> => {
    state.clock += 3 * 60_000;
    await act(() => {
      window.dispatchEvent(new Event("pageshow"));
    });
  };
  return { state, props, wake };
}

describe("a pickup already on screen when the page checks again (#1007 review)", () => {
  it("stays quiet while the check is out, then says he may be gone when it is lost", async () => {
    const run = steered(lineup("QB"));
    run.state.waivers = () => Promise.resolve(answer(200, advice(move(WARD))));
    render(<Lineup {...run.props} leagueId={LEAGUE} />);
    await waitFor(() => expect(said()).toContain("Free now: Cam Ward"));
    let lose: () => void = () => {};
    run.state.waivers = () => new Promise((_, reject) => (lose = () => reject(new Error("x"))));
    await run.wake();
    await waitFor(() => expect(run.state.waiverUrls).toHaveLength(2));
    expect(said()).toBe("No one on your bench fits. Free now: Cam Ward (QB · TEN).");
    lose();
    await waitFor(() => expect(said()).toContain("Couldn't check again, so he may be gone."));
    expect(said()).toContain("Free now: Cam Ward (QB · TEN).");
    expect(said()).not.toContain("Looking for");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});

describe("which failed checks offer Try again (#1007 review)", () => {
  it.each([
    ["a lost request", () => Promise.reject(new Error("x")), true],
    ["a server error", () => Promise.resolve(answer(500)), true],
    ["too many tries", () => Promise.resolve(answer(429)), true],
    ["a refused key", () => Promise.resolve(answer(401)), false],
    ["a league not found", () => Promise.resolve(answer(404)), false],
    ["a league out of season", () => Promise.resolve(answer(409)), false],
  ])("%s", async (_name, waivers, offers) => {
    show(lineup("QB"), waivers);
    await waitFor(() => expect(said()).toContain("Couldn't check for free players."));
    expect(screen.queryByRole("button", { name: "Try again" }) !== null).toBe(offers);
    expect(screen.getByRole("button", { name: "See the pickup on Waivers" })).toBeTruthy();
  });

  it("an old ESPN read is a check that did not happen, with no button", async () => {
    show(lineup("QB"), () => Promise.resolve(answer(409, { detail: "stale" })), "espn");
    await waitFor(() => expect(said()).toContain("Couldn't check for free players."));
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });
});

describe("two checks open at once (#1007 review)", () => {
  it("the old league's late answer never shows once the league has changed", async () => {
    // Every request is kept: the lineup is read again for the new league, so more than one
    // check can be open for it, and only the latest is the live one.
    const releases: Record<string, Array<() => void>> = { 111: [], 222: [] };
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/lineup")) return Promise.resolve(answer(200, lineup("QB")));
      const id = url.includes("/leagues/111/") ? "111" : "222";
      return new Promise((resolve) => {
        releases[id]?.push(() =>
          resolve(
            answer(200, id === "111" ? advice(move(WARD)) : advice(move(player("Other", "RB")))),
          ),
        );
      });
    };
    const props = {
      serverUrl: SERVER,
      fetch,
      token: TOKEN,
      platform: "sleeper" as const,
      username: "me",
      now: () => NOW,
    };
    const { rerender } = render(<Lineup {...props} leagueId="111" />);
    await waitFor(() => expect(releases["111"]).not.toHaveLength(0));
    rerender(<Lineup {...props} leagueId="222" />);
    await waitFor(() => expect(releases["222"]).not.toHaveLength(0));
    await act(() => releases["111"]?.forEach((release) => release()));
    await waitFor(() => expect(said()).toContain("Looking on waivers…"));
    expect(said()).not.toContain("Cam Ward");
    // Answer each check of the new league as it is opened, including ones still to come.
    let answered = 0;
    await waitFor(() => {
      const open = releases["222"] ?? [];
      open.slice(answered).forEach((release) => release());
      answered = open.length;
      expect(said()).toBe("No one on your bench fits.");
    });
  });
});

describe("a spot that gets filled while a check is lost (#1007 review)", () => {
  it("a later empty spot starts a new look, not the old failure", async () => {
    const run = steered(lineup("QB"));
    render(<Lineup {...run.props} leagueId={LEAGUE} />);
    await waitFor(() => expect(said()).toContain("Couldn't check for free players."));
    run.state.lineup = lineup("QB", true);
    await run.wake();
    await waitFor(() => expect(screen.queryByText(/No one on your bench/)).toBeNull());
    run.state.lineup = lineup("QB");
    run.state.waivers = () => new Promise(() => undefined);
    await run.wake();
    await waitFor(() => expect(said()).toContain("Looking on waivers…"));
    expect(said()).not.toContain("Couldn't check");
  });
});

describe("checks that overlap or restart (#1007 review, round 2)", () => {
  it("a first check that fails after a second one found him changes nothing", async () => {
    const run = steered(lineup("QB"));
    let lose: () => void = () => {};
    run.state.waivers = () => new Promise((_, reject) => (lose = () => reject(new Error("x"))));
    render(<Lineup {...run.props} leagueId={LEAGUE} />);
    await waitFor(() => expect(run.state.waiverUrls).toHaveLength(1));
    run.state.waivers = () => Promise.resolve(answer(200, advice(move(WARD))));
    await run.wake();
    await waitFor(() => expect(said()).toContain("Free now: Cam Ward"));
    await act(() => lose());
    await new Promise((r) => setTimeout(r, 20));
    expect(said()).toBe("No one on your bench fits. Free now: Cam Ward (QB · TEN).");
  });

  it("the old league's answer arriving last does not replace the new league's state", async () => {
    const releases: Record<string, Array<() => void>> = { 111: [], 222: [] };
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/lineup")) return Promise.resolve(answer(200, lineup("QB")));
      const id = url.includes("/leagues/111/") ? "111" : "222";
      return new Promise((resolve) => {
        releases[id]?.push(() =>
          resolve(answer(200, id === "111" ? advice(move(WARD)) : advice())),
        );
      });
    };
    const props = {
      serverUrl: SERVER,
      fetch,
      token: TOKEN,
      platform: "sleeper" as const,
      username: "me",
      now: () => NOW,
    };
    const { rerender } = render(<Lineup {...props} leagueId="111" />);
    await waitFor(() => expect(releases["111"]).not.toHaveLength(0));
    rerender(<Lineup {...props} leagueId="222" />);
    await waitFor(() => expect(releases["222"]).not.toHaveLength(0));
    // Answer each check of the new league as it is opened, including ones still to come.
    let answered = 0;
    await waitFor(() => {
      const open = releases["222"] ?? [];
      open.slice(answered).forEach((release) => release());
      answered = open.length;
      expect(said()).toBe("No one on your bench fits.");
    });
    await act(() => releases["111"]?.forEach((release) => release()));
    await new Promise((r) => setTimeout(r, 20));
    expect(said()).toBe("No one on your bench fits.");
  });

  it("Try again on a held pickup takes the failure and the button away at once", async () => {
    const run = steered(lineup("QB"));
    run.state.waivers = () => Promise.resolve(answer(200, advice(move(WARD))));
    render(<Lineup {...run.props} leagueId={LEAGUE} />);
    await waitFor(() => expect(said()).toContain("Free now: Cam Ward"));
    run.state.waivers = () => Promise.reject(new Error("x"));
    await run.wake();
    await waitFor(() => expect(said()).toContain("Couldn't check again, so he may be gone."));
    run.state.waivers = () => new Promise(() => undefined);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(run.state.waiverUrls).toHaveLength(3));
    expect(said()).toBe("No one on your bench fits. Free now: Cam Ward (QB · TEN).");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("changing the league with a pickup held drops his name at once and says it is looking", async () => {
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/lineup")) return Promise.resolve(answer(200, lineup("QB")));
      return url.includes("/leagues/111/")
        ? Promise.resolve(answer(200, advice(move(WARD))))
        : new Promise(() => undefined);
    };
    const props = {
      serverUrl: SERVER,
      fetch,
      token: TOKEN,
      platform: "sleeper" as const,
      username: "me",
      now: () => NOW,
    };
    const { rerender } = render(<Lineup {...props} leagueId="111" />);
    await waitFor(() => expect(said()).toContain("Free now: Cam Ward"));
    // Every change to the page from here on is written down: the old name must not
    // show even for one frame while the new league's page is on its way.
    const seen: string[] = [];
    const watcher = new MutationObserver(() => seen.push(document.body.textContent ?? ""));
    watcher.observe(document.body, { subtree: true, childList: true, characterData: true });
    rerender(<Lineup {...props} leagueId="222" />);
    await waitFor(() => expect(said()).toContain("Looking on waivers…"));
    watcher.disconnect();
    expect(said()).not.toContain("Cam Ward");
    expect(seen.length).toBeGreaterThan(0);
    expect(seen.filter((text) => text.includes("Cam Ward"))).toEqual([]);
  });
});

describe("an empty defender spot (#1654)", () => {
  const backer = move(player("Austin Booker", "LB", "CHI"));
  const paged = () => screen.getByText(/No one on your bench fits|Pick a defender/).textContent;

  it("names the free defender in an ESPN league, which has numbers for him", async () => {
    show(lineup("LB"), () => Promise.resolve(answer(200, advice(backer))), "espn");
    await screen.findByText(/Free now: Austin Booker/);
    expect(paged()).toBe("No one on your bench fits. Free now: Austin Booker (LB · CHI).");
    expect(screen.getByRole("button", { name: "See the pickup on Waivers" })).toBeTruthy();
  });

  it("sends to ESPN when nobody free fits", async () => {
    show(lineup("DB"), () => Promise.resolve(answer(200, advice(backer))), "espn");
    await screen.findByText("Pick a defender on ESPN.");
    expect(screen.queryByRole("button", { name: "See the pickup on Waivers" })).toBeNull();
  });

  it("says the same as before in a Sleeper league", async () => {
    show(lineup("LB"), () => Promise.resolve(answer(200, advice(backer))));
    await screen.findByText("Pick a defender on Sleeper: we don't rate them.");
    expect(screen.queryByText(/Austin Booker/)).toBeNull();
  });

  it.each(["DL", "LB", "DB"])("lets a %s take his own spot and the IDP flex", (position) => {
    expect(slotTakes(position, position)).toBe(true);
    expect(slotTakes("IDP_FLEX", position)).toBe(true);
    expect(slotTakes("FLEX", position)).toBe(false);
  });
});
