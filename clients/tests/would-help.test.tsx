/** The player view of a free player says whether he helps, and who would go (issue #1603). */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlayerView, SwapAnswer, WaiverMove, WaiverPlayer } from "../src/core/api.gen";
import { ESPN_CHOICE_KEY, YAHOO_CHOICE_KEY } from "../src/league/choice";
import { KIND_KEY } from "../src/league/kind";
import { SLEEPER_CHOICE_KEY, type LeagueFetch, type Platform } from "../src/league/load";
import { keptAdvice } from "../src/league/kept";
import { MoveRow, pickupMove } from "../src/league/move-row";
import { PlayerSheet } from "../src/player/PlayerSheet";
import { helpWords } from "../src/player/help-words";
import { rowWords } from "../src/player/WouldHelp";

const man = (playerId: string, name: string, position: string | null = "RB"): WaiverPlayer => ({
  playerId,
  name,
  position,
  team: "DET",
  injury: null,
  projected: 13.2,
  perGame: 13,
  counted: null,
  averaged: false,
  statusChanged: false,
  updatedAt: null,
});
const ANN = man("77", "Ann Runner");
const BOB = man("88", "Bob Bench");
const WEEKS = [
  { week: 4, points: 13.2 },
  { week: 5, points: 12.1 },
];
const VIEW: PlayerView = {
  opponents: {},
  playerId: "77",
  status: "free",
  owner: null,
  closed: null,
  restPoints: 24.6,
  restWeeks: 2,
  bodyPart: null,
  byeWeek: null,
  matchup: null,
  games: [],
  season: null,
  ahead: {
    week: 4,
    player: ANN,
    status: "free",
    inReserve: false,
    owner: null,
    addable: "now",
    weeks: WEEKS,
    thisWeekSource: "Sleeper's projection for this week",
    laterWeeksSource: "Sleeper's season projection per game",
    notes: [],
    projectionsAt: null,
  },
};
const SWAP: SwapAnswer = {
  week: 4,
  weeks: 5,
  basis: "helper",
  allowed: true,
  reasons: [],
  notes: [],
  add: ANN,
  drop: BOB,
  dropChosen: true,
  free: true,
  owner: null,
  addable: "now",
  gain: 7.3,
  gainThisWeek: 1.2,
  floor: 6,
  clearsFloor: true,
  bestDrop: BOB,
  bestDropGain: 7.3,
  toIr: null,
  overLimit: null,
  thisWeekSource: "Sleeper",
  laterWeeksSource: "Sleeper",
  projectionsAt: null,
};

/** Answers each address with what `replies` gives for it; a number is a failed read. */
function serve(replies: { swap?: unknown; view?: unknown; waivers?: unknown }) {
  return vi.fn<LeagueFetch>((url) => {
    const path = url;
    const reply = path.includes("/swap")
      ? (replies.swap ?? SWAP)
      : path.includes("/waivers")
        ? replies.waivers
        : (replies.view ?? VIEW);
    return Promise.resolve(
      typeof reply === "number"
        ? { status: reply, json: () => Promise.resolve({}) }
        : { status: 200, json: () => Promise.resolve(reply) },
    );
  });
}

const LEAGUE = "1190000000000000500";
const KEPT: Record<string, string> = {
  [SLEEPER_CHOICE_KEY]: JSON.stringify({ leagueId: LEAGUE, username: "me" }),
  [ESPN_CHOICE_KEY]: "424242",
};

function open(fetch: LeagueFetch, platform: Platform = "sleeper", kept = KEPT) {
  return render(
    <PlayerSheet
      serverUrl="https://x.test"
      storage={{ getItem: (key) => kept[key] ?? null }}
      fetch={fetch}
      token="k"
      platform={platform}
      player={ANN}
      from={document.body}
      onClose={() => undefined}
    />,
  );
}

const asked = (fetch: ReturnType<typeof serve>, part: string): string[] =>
  fetch.mock.calls.map(([url]) => url).filter((url) => url.includes(part));
const block = () => screen.findByRole("status", { name: "Would he help you?" });
const gone = () => waitFor(() => expect(document.querySelector(".otv-help")).toBeNull());

afterEach(cleanup);

describe("the answer in words", () => {
  const said = (over: Partial<SwapAnswer>, scores = true): (string | null)[] => {
    const words = helpWords({ ...SWAP, ...over }, scores);
    return words === null ? [] : [words.line, words.points, words.span, words.under];
  };
  const worth = ["+7.3 pts", "next 5 weeks"];

  it.each<[string, Partial<SwapAnswer>, (string | null)[]]>([
    ["a drop", {}, ["Worth adding", ...worth, "Drop Bob Bench"]],
    ["IR", { drop: null, toIr: BOB }, ["Worth adding", ...worth, "Move Bob Bench to IR"]],
    ["an open spot", { drop: null }, ["Worth adding", ...worth, "Into an open spot"]],
    ["one week", { weeks: 1 }, ["Worth adding", "+7.3 pts", "this week", "Drop Bob Bench"]],
    [
      "a small gain",
      { gain: 1.2, clearsFloor: false },
      ["A small help", "+1.2 pts", "next 5 weeks", "Under what we'd suggest. For Bob Bench."],
    ],
    [
      "a small gain with an open IR spot",
      { gain: 1.2, clearsFloor: false, drop: null, toIr: BOB },
      [
        "A small help",
        "+1.2 pts",
        "next 5 weeks",
        "Under what we'd suggest. Move Bob Bench to IR.",
      ],
    ],
    [
      "a guillotine league, which has no floor",
      { clearsFloor: null, floor: null, basis: "guillotine" },
      ["He would help", ...worth, "Drop Bob Bench"],
    ],
    [
      "no gain",
      { gain: 0, clearsFloor: false },
      ["He wouldn't help your lineup", null, null, "Your players at RB are as good or better."],
    ],
    [
      "a loss",
      { gain: -3.1, clearsFloor: false },
      ["He wouldn't help your lineup", null, null, "Your players at RB are as good or better."],
    ],
    [
      "no gain and no position",
      { gain: null, clearsFloor: null, add: man("77", "Ann", null) },
      ["He wouldn't help your lineup", null, null, null],
    ],
    [
      "a move the league won't allow",
      { allowed: false, reasons: ["Your roster is full.", "Another."] },
      ["He can't be added", null, null, "Your roster is full."],
    ],
    ["a team that is out", { allowed: false, gain: null, reasons: ["You are out."] }, []],
  ])("%s", (_, over, words) => {
    expect(said(over)).toEqual(words);
  });

  it("doesn't call your players better than one who won't play", () => {
    expect(said({ gain: 0, clearsFloor: false }, false)[3]).toBe(
      "No points are expected from him in the weeks we count.",
    );
  });
});

describe("a defense listed for the week", () => {
  const dst = { ...man("DET", "Lions"), position: "DEF" };
  const stream = {
    add: dst,
    addPoints: 9.1,
    current: BOB,
    currentPoints: 6,
    drop: BOB,
    needsDrop: false,
    bid: null,
    addable: "now",
  };
  it.each([
    [{}, "Drop Bob Bench"],
    [{ drop: null }, "Into an open spot"],
    [{ drop: null, needsDrop: true }, "Drop someone to make room"],
  ])("keeps its own week and number (%o)", (over, under) => {
    const advice = { moves: [], streams: [{ ...stream, ...over }] } as never;
    expect(rowWords(advice, "DET")).toMatchObject({
      line: "Worth adding",
      points: "+3.1 pts",
      span: "this week",
      under,
    });
    expect(rowWords(advice, "77")).toBeNull();
  });
});

describe("in his view", () => {
  it("asks once, by his id, and says the gain and the drop his Waivers row says", async () => {
    const fetch = serve({});
    open(fetch);
    const text = (await block()).textContent ?? "";
    expect(asked(fetch, "/swap")).toEqual([
      `https://x.test/api/v1/sleeper/leagues/${LEAGUE}/swap?user=me&add=77`,
    ]);
    const move = {
      add: ANN,
      drop: BOB,
      toIr: null,
      gain: SWAP.gain,
      weeks: SWAP.weeks,
      bid: null,
      addable: "now",
      after: [],
    } as unknown as WaiverMove;
    const row = pickupMove(move, { alerts: [], roster: [] } as never, 0);
    const { container } = render(<MoveRow move={row} />);
    for (const words of [row.points, row.span, row.second?.text, row.tags[0]?.short]) {
      expect(text).toContain(words);
      expect(container.textContent).toContain(words);
    }
    const color = (box: Element | null) => box?.querySelector(".ot-up")?.textContent;
    expect(color(document.querySelector(".otv-help"))).toBe("+7.3 pts");
    expect(color(container)).toBe("+7.3 pts");
  });

  it("asks ESPN's address for an ESPN league", async () => {
    const fetch = serve({});
    open(fetch, "espn");
    await block();
    expect(asked(fetch, "/swap")).toEqual([
      expect.stringMatching(/\/api\/v1\/espn\/leagues\/[^/]+\/swap\?add=77$/),
    ]);
  });

  it("says a move the Waivers page showed just as its row says it, and asks nothing", async () => {
    const move = {
      add: ANN,
      drop: man("99", "Cal Third"),
      toIr: null,
      gain: 5.4,
      weeks: 5,
      bid: 7,
      addable: "claim",
      after: [],
    };
    const advice = {
      week: 4,
      lookAgain: null,
      moves: [{ ...move, add: BOB, gain: 9 }, move],
      streams: [],
      alerts: [],
      roster: [],
      starters: [],
      trending: [],
    };
    const store = new Map([
      ...Object.entries(KEPT),
      ["ontheclock.dashboard.v1", JSON.stringify({ token: "k" })],
    ]);
    const storage = {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => void store.set(key, value),
      removeItem: (key: string) => void store.delete(key),
    };
    const whose = { storage, token: "k", platform: "sleeper", leagueId: LEAGUE, username: "me" };
    keptAdvice(whose as never).keep({ kind: "ok", advice: advice as never }, Date.now());
    const fetch = serve({});
    open(fetch, "sleeper", Object.fromEntries(store));
    const text = (await block()).textContent ?? "";
    for (const words of ["+5.4 pts", "next 5 weeks", "Drop Cal Third", "On waivers"])
      expect(text).toContain(words);
    expect(asked(fetch, "/swap")).toEqual([]);
  });

  it("keeps its place while it is asked for", async () => {
    let answer = (_: unknown): void => undefined;
    const held = new Promise((done) => (answer = done));
    const fetch = serve({});
    open((url, init) =>
      url.includes("/swap")
        ? held.then(() => ({ status: 200, json: () => Promise.resolve(SWAP) }))
        : fetch(url, init),
    );
    await waitFor(() => expect(document.querySelector(".otv-help[data-wait]")).not.toBeNull());
    answer(null);
    await block();
    expect(document.querySelector(".otv-help[data-wait]")).toBeNull();
  });

  it.each([500, 404, 409, 429, { odd: true }])(
    "is not there when the read fails (%s)",
    async (swap) => {
      const fetch = serve({ swap });
      open(fetch);
      await waitFor(() => expect(asked(fetch, "/swap")).toHaveLength(1));
      await gone();
      expect(screen.getByText("Free in your league")).toBeTruthy();
      expect(screen.getByRole("link", { name: "Open your team on Sleeper" })).toBeTruthy();
    },
  );

  it.each<[string, Partial<PlayerView>]>([
    ["yours", { status: "yours" }],
    ["on another team", { status: "taken", owner: "Punt Intended" }],
    ["out of season", { ahead: null }],
  ])("asks nothing for a player who is %s", async (_, over) => {
    const fetch = serve({ view: { ...VIEW, ...over } });
    open(fetch);
    await waitFor(() =>
      expect(document.querySelector(".otv-body:not([data-wait])")).not.toBeNull(),
    );
    await gone();
    expect(asked(fetch, "/swap")).toEqual([]);
  });

  it("asks nothing in a Yahoo league", async () => {
    const fetch = serve({});
    open(fetch, "yahoo", {
      [YAHOO_CHOICE_KEY]: JSON.stringify({ leagueId: "470.l.1", username: "" }),
    });
    await waitFor(() =>
      expect(document.querySelector(".otv-body:not([data-wait])")).not.toBeNull(),
    );
    expect(document.querySelector(".otv-help")).toBeNull();
    expect(asked(fetch, "/swap")).toEqual([]);
  });

  it("asks nothing in a best ball league", async () => {
    const fetch = serve({});
    open(fetch, "sleeper", {
      ...KEPT,
      [KIND_KEY]: JSON.stringify({ [`sleeper:${LEAGUE}`]: "best" }),
    });
    await screen.findByText("Free in your league");
    await gone();
    expect(asked(fetch, "/swap")).toEqual([]);
  });

  it("is not there where pickups are switched off, and is on a day that only locks adds", async () => {
    const swap = { ...SWAP, addable: "no" };
    const advice = {
      week: 4,
      moves: [],
      alerts: [],
      roster: [],
      starters: [],
      trending: [],
      streams: [],
    };
    const off = serve({ swap, waivers: { ...advice, addsOff: true } });
    open(off);
    await waitFor(() => expect(asked(off, "/waivers")).toHaveLength(1));
    await gone();
    cleanup();
    open(serve({ swap, waivers: advice }));
    expect((await block()).textContent).toContain("Can't add today");
  });
});
