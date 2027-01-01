/**
 * League page behaviour that small breaks of the code once left unnoticed (issue #841).
 * One test per break, each checking the words or the request that matter. Each was
 * tried against its break and failed with it.
 */
import { startOn } from "./more-tabs";
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  LineupOut,
  LineupPlayerOut,
  LineupSwapOut,
  WaiverAdvice,
  WaiverMove,
  WaiverPlayer,
} from "../src/core/api.gen";
import { LeagueApp } from "../src/league/LeagueApp";
import { LineupView } from "../src/league/Lineup";
import { chooseLinked, parseDeepLink } from "../src/league/deep-link";
import { ESPN_CHOICE_KEY, loadChoice, type LeagueFetch } from "../src/league/load";
import {
  keyBytes,
  pushBrowser,
  type AlertsWindow,
  type Device,
  type PushBrowser,
} from "../src/league/phone-alerts";
import { PhoneAlerts } from "../src/league/PhoneAlerts";
import { loadTradeLeague } from "../src/league/trade-load";
import { AdviceView } from "../src/league/Waivers";

afterEach(cleanup);

const KEY = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORc";
const TOKEN = "league-token-0123456789";
const DEVICE: Device = {
  endpoint: "https://web.push.apple.com/abc",
  keys: { p256dh: "p", auth: "a" },
};

// --- Phone alerts: which league is on -----------------------------------------------

function alertsServer(leagues: readonly object[]) {
  const status = { available: true, reason: null, publicKey: KEY, devices: 1, leagues };
  const fetch: LeagueFetch = (_url, init) => {
    const body = init.method === "POST" ? { kept: true } : status;
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };
  return fetch;
}

function held(): PushBrowser {
  return {
    ios: false,
    installed: false,
    supported: true,
    blocked: () => false,
    current: () => Promise.resolve(DEVICE),
    subscribe: () => Promise.resolve(DEVICE),
    onTestArrived: () => () => undefined,
    unsubscribe: () => Promise.resolve(),
  };
}

async function watched(
  leagues: readonly object[],
  platform: "sleeper" | "espn",
  leagueId: string,
): Promise<boolean> {
  const { unmount } = render(
    <PhoneAlerts
      serverUrl="https://s"
      fetch={alertsServer(leagues)}
      token="t"
      browser={held()}
      platform={platform}
      leagueId={leagueId}
      username="me"
    />,
  );
  const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
  const on = box.checked;
  unmount();
  return on;
}

describe("phone alerts say which league they are on for", () => {
  const SLEEPER = { platform: "sleeper", leagueId: "111111", waivers: false, kickoff: true };

  it("is on only when the platform and the number both match", async () => {
    expect(await watched([SLEEPER], "sleeper", "111111")).toBe(true);
    // Same number on the other platform, and the same platform with another number.
    expect(await watched([SLEEPER], "espn", "111111")).toBe(false);
    expect(await watched([SLEEPER], "sleeper", "222222")).toBe(false);
    expect(await watched([], "sleeper", "111111")).toBe(false);
  });

  it("finds the league among several the server watches", async () => {
    const others = [
      { platform: "espn", leagueId: "111111", waivers: false, kickoff: true },
      { platform: "sleeper", leagueId: "999999", waivers: false, kickoff: true },
    ];
    expect(await watched([...others, SLEEPER], "sleeper", "111111")).toBe(true);
    expect(await watched(others, "sleeper", "111111")).toBe(false);
  });
});

// --- Phone alerts: the browser's subscription ----------------------------------------

function pushWindow() {
  const key = keyBytes(KEY).buffer;
  let subscription: unknown = null;
  const unsubscribed = vi.fn(() => Promise.resolve(true));
  const made = (applicationServerKey: ArrayBuffer) => ({
    options: { applicationServerKey },
    toJSON: () => DEVICE,
    unsubscribe: unsubscribed,
  });
  const registration = {
    pushManager: {
      getSubscription: () => Promise.resolve(subscription),
      subscribe: (options: { applicationServerKey: Uint8Array<ArrayBuffer> }) => {
        subscription = made(options.applicationServerKey.buffer);
        return Promise.resolve(subscription);
      },
    },
  };
  const win = {
    navigator: {
      userAgent: "x",
      maxTouchPoints: 0,
      serviceWorker: {
        register: () => Promise.resolve(registration),
        ready: Promise.resolve(registration),
        getRegistration: () => Promise.resolve(registration),
      },
    },
    Notification: {
      permission: "default",
      requestPermission: () => Promise.resolve("granted"),
    },
    PushManager: {},
    matchMedia: () => ({ matches: false }),
  } as unknown as AlertsWindow;
  return { win, unsubscribed, hold: () => void (subscription = made(key)) };
}

describe("turning alerts on for a second league", () => {
  it("keeps the subscription the server already has under the same key", async () => {
    const fake = pushWindow();
    fake.hold();
    expect(await pushBrowser(fake.win).subscribe(KEY)).toEqual(DEVICE);
    // Dropping it would kill the first league's alerts on the server.
    expect(fake.unsubscribed).not.toHaveBeenCalled();
  });
});

// --- The trade analyzer never sends the key over plain http --------------------------

describe("the trade analyzer's key", () => {
  it("goes with a secure address and stays home with a plain one", async () => {
    const seen: Record<string, string | undefined>[] = [];
    const fetch: LeagueFetch = (_url, init) => {
      seen.push(init.headers);
      return Promise.resolve({ status: 401, json: () => Promise.resolve(null) });
    };
    await loadTradeLeague(fetch, "https://otc.example", TOKEN, "espn", "123", null);
    expect(seen[0]?.Authorization).toBe(`Bearer ${TOKEN}`);
    const plain = await loadTradeLeague(fetch, "http://otc.example", TOKEN, "espn", "123", null);
    expect(seen[1]?.Authorization).toBeUndefined();
    expect(plain.kind).toBe("problem");
  });
});

// --- The Lineup tab's words ----------------------------------------------------------

function p(name: string, extra: Partial<LineupPlayerOut> = {}): LineupPlayerOut {
  return {
    playerId: name,
    name,
    position: "WR",
    team: "KC",
    injury: null,
    projected: 10,
    low: 3,
    high: 18,
    locked: false,
    rain: false,
    counted: null,
    ...extra,
  };
}

const SWAP: LineupSwapOut = {
  start: p("Wild Card"),
  sit: p("Steady"),
  pointsChange: -0.1,
  oddsChange: 0.04,
  moves: [],
};

const BASE: LineupOut = {
  week: 9,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.31,
  oddsBest: 0.42,
  oddsIfTheyFix: null,
  pointsSet: 96.4,
  pointsBest: 110.2,
  weeklySource: "sleeper",
  opponentPoints: 118.6,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [{ slot: "WR", player: p("Starter") }],
  projectionsAt: "2026-12-15T12:00:00Z",
  rainPending: false,
};

function words(lineup: Partial<LineupOut>): string {
  const { container } = render(
    <LineupView
      lineup={{ ...BASE, ...lineup }}
      now={Date.parse("2026-12-15T12:10:00Z")}
      onRefresh={() => undefined}
    />,
  );
  const text = container.textContent ?? "";
  cleanup();
  return text;
}

describe("the Lineup tab says what is true of this week", () => {
  it("is ahead on projection only when the pick is the steadier one", () => {
    const safer = words({ upside: { kind: "safer", swap: SWAP } });
    expect(safer).toContain("You're ahead on projection, so the steadier player wins more often.");
    expect(safer).not.toContain("You're behind on projection");
    const wilder = words({ upside: { kind: "more upside", swap: SWAP } });
    expect(wilder).toContain(
      "You're behind on projection, so the player with the bigger range wins more often.",
    );
    expect(wilder).not.toContain("You're ahead on projection");
  });

  it("says the set lineup is already best only when the lineup was read", () => {
    expect(words({ startersKnown: true })).toContain(
      "Your set lineup already has the most projected points.",
    );
    expect(words({ startersKnown: false })).not.toContain("already has the most");
    expect(words({ startersKnown: true, fine: true })).toContain("Your lineup is fine.");
  });

  it("names an empty seat and tags an injured player in the best lineup", () => {
    const text = words({
      best: [
        { slot: "SUPER_FLEX", player: p("Flexed", { injury: "Questionable" }) },
        { slot: "K", player: null },
        { slot: "RB", player: p("Healthy") },
      ],
    });
    expect(text).toContain("SUPER FLEX WR Flexed  KC Questionable");
    expect(text).toMatch(/K No one to start–RB/); // one dash, under Pts
    expect(text).toContain("RB WR Healthy");
    expect(text.match(/Questionable/g)).toHaveLength(1);
  });

  it("shows no win chance for a swap that has none, and one that has", () => {
    const none = words({ closeCalls: [{ ...SWAP, oddsChange: null }] });
    expect(none).not.toContain("win chance");
    expect(none).not.toContain("NaN");
    expect(none).toContain("−0.1 pts");
    expect(words({ closeCalls: [{ ...SWAP, oddsChange: 0.04 }] })).toContain("win chance +4%");
  });

  it("says final for a player whose game is over, and a range for the rest", () => {
    const done = p("Done", { low: 12, high: 12, scored: 12, locked: true });
    const text = words({ closeCalls: [{ ...SWAP, start: done, sit: p("Open") }] });
    expect(text).toContain("final");
    expect(text).not.toContain("usually final");
    expect(text).toContain("usually 3–18");
  });
});

// --- The Waivers tab -----------------------------------------------------------------

const PLAYER: WaiverPlayer = {
  playerId: "9",
  name: "Cal Pickup",
  position: "WR",
  team: "KC",
  injury: null,
  perGame: 7,
  projected: 7,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  counted: null,
};

const MOVE: WaiverMove = {
  add: PLAYER,
  addable: "now",
  drop: null,
  gain: 7.4,
  bid: null,
  overLimit: null,
  toIr: null,
  weeksLeft: null,
  fromNextWeek: true,
  after: [],
  dropStarts: false,
};

const ADVICE: WaiverAdvice = {
  season: 2026,
  week: 16,
  guillotine: null,
  starters: [],
  roster: [],
  moves: [MOVE],
  budgetLeft: 50,
  projectionsAt: null,
  resting: [],
  trending: [],
  trendingAt: null,
  newsWindow: null,
  refreshSeconds: null,
  alerts: [],
  irReturns: [],
  weeklySource: "sleeper",
  streams: [],
  linesAt: null,
  injuriesAt: null,
  hasDefenders: false,
  lookAgain: null,
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  keepsPlayers: false,
  played: [],
};

function moveText(addable: WaiverMove["addable"]): string {
  render(
    <AdviceView
      advice={{ ...ADVICE, moves: [{ ...MOVE, addable }] }}
      now={0}
      onRefresh={() => undefined}
    />,
  );
  const text = screen.getByRole("heading", { name: /waiver moves/ }).parentElement?.textContent;
  cleanup();
  return text ?? "";
}

describe("why a move's points come later", () => {
  it("blames a started game only when the player could be added", () => {
    expect(moveText("now")).toContain("From next week (Cal Pickup's game has started)");
    expect(moveText("unknown")).toContain("From next week (Cal Pickup's game has started)");
    for (const locked of ["claim", "no"] as const) {
      const text = moveText(locked);
      expect(text).toContain("From next week");
      expect(text).not.toContain("game has started");
    }
  });
});

describe("the ESPN league kept for the Waivers tab", () => {
  class Store {
    private readonly kept = new Map<string, string>();
    getItem(key: string): string | null {
      return this.kept.get(key) ?? null;
    }
    setItem(key: string, value: string): void {
      this.kept.set(key, value);
    }
  }
  const LEAGUES = [
    { leagueId: "1249989", season: 2026, readAt: "2026-10-14T17:50:00Z" },
    { leagueId: "1754697", season: 2026, readAt: "2026-10-14T12:00:00Z" },
  ];

  it("comes back as the league on screen after a reload", async () => {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    store.setItem("ontheclock.league.platform.v1", "espn");
    store.setItem(ESPN_CHOICE_KEY, "1754697");
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      const body = url.endsWith("/api/v1/espn/leagues") ? LEAGUES : ADVICE;
      return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    };
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => Date.parse("2026-10-14T18:00:00Z")}
        tabHistory={startOn("waivers")}
      />,
    );
    await waitFor(() => screen.getByText("Week 16 waiver moves"));
    expect(urls).toContain("https://x.test/api/v1/espn/leagues/1754697/waivers");
    expect(urls.some((u) => u.includes("/leagues/1249989/"))).toBe(false);
    expect(store.getItem(ESPN_CHOICE_KEY)).toBe("1754697");
    expect(screen.queryByText("No ESPN league yet")).toBeNull();
  });
});

// --- The address a tapped alert opens ------------------------------------------------

describe("a link to an odd league number", () => {
  function kept() {
    const map = new Map<string, string>();
    return {
      getItem: (k: string) => map.get(k) ?? null,
      setItem: (k: string, v: string) => void map.set(k, v),
    };
  }

  it("sets no league, whether it is too short or padded", () => {
    for (const odd of ["12345", "%2012345678", " 12345678", "12345678 "]) {
      const link = parseDeepLink(`#lineup/sleeper/${odd}/some_user`);
      expect(link).toMatchObject({ tab: "lineup", platform: null, leagueId: null });
      const store = kept();
      chooseLinked(store, link!);
      expect(loadChoice(store)).toBeNull();
    }
    const fine = parseDeepLink("#lineup/sleeper/12345678/some_user");
    expect(fine).toMatchObject({ leagueId: "12345678", username: "some_user" });
  });
});

it("says once, over the first list, that Lineup waits for the drop", () => {
  const over = { count: 2, drop: [], ir: [], taxi: [], pickupsOnly: false };
  const waiting = words({ changes: [SWAP], overRoster: over });
  expect(waiting.split("After that")).toHaveLength(2);
  expect(waiting).not.toContain("Changes to make");
  expect(words({ changes: [SWAP] })).toContain("Changes to make");
});
