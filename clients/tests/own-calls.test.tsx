/** The person's own calls on players (#3111): the sums, the control in the player view, the
 * Board's line and marks, the cheat sheet's, and what is never written without the mark. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import { chartOf } from "../src/board/tier-chart";
import { boardFacts } from "../src/board/facts";
import { injuryText } from "../src/board/model";
import { CallsLine, CallsOverLine } from "../src/calls/CallsLine";
import {
  bothPoints,
  calledPoints,
  callWords,
  HOW_GOOD,
  listedOf,
  placeWith,
} from "../src/calls/calls";
import { SAVE_AFTER_MS, YourCall } from "../src/calls/YourCall";
import { Sheet } from "../src/cheatsheet/CheatSheetApp";
import { keptHtml } from "../src/cheatsheet/kept-sheet";
import { sheetFileText } from "../src/cheatsheet/sheet-file";
import { isUnavailable, rowsOf, tiersByPosition, type Row } from "../src/cheatsheet/sheet";
import { lastBoardPath } from "../src/core/early";
import type { BoardOut, BoardPlayer, Call, OwnCalls } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { tierCard } from "../src/share/tier-card";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import sheetFixture from "./fixtures/sheet-12x16.json";

const FOUR: Call = { misses: 4, better: "worse" };

const player = (n: number, more: Partial<BoardPlayer> = {}): BoardPlayer => ({
  playerId: `sleeper:${n}`,
  name: `Made Up${n}`,
  position: "RB",
  team: "KC",
  points: 250 - 10 * n,
  value: 100 - 10 * n,
  valueRank: n,
  overallTier: 1,
  positionTier: 1,
  adp: n,
  adpGap: 0,
  label: null,
  adpChange: null,
  injury: null,
  bye: null,
  ...more,
});

const LISTED = [1, 2, 3, 4].map((n) => player(n));

const boardOf = (players: readonly BoardPlayer[], more: Partial<BoardOut> = {}): BoardOut => ({
  season: "2027",
  standsInFor: null,
  picksFrom: "sleeper",
  unread: false,
  source: "madeup",
  teams: 10,
  ppr: 1,
  passTd: 4,
  superflex: false,
  listField: "adp_ppr",
  adpSeason: null,
  researchUsed: false,
  adpDays: null,
  historyDays: 1,
  replacement: { RB: 150 },
  players,
  ...more,
});

/** The server's part, made small: it keeps the calls and counts them when asked. */
class Server {
  readonly kept = new Map<string, Call>();
  readonly asked: string[] = [];
  open = true;
  most = 40;
  over: BoardOut["callsOver"];
  fail: string | null = null;
  readonly fetch = vi.fn((url: string, init: { method?: string; body?: string }) => {
    const path = url.replace("https://x.test", "");
    this.asked.push(`${init.method ?? "GET"} ${path}`);
    const say = (status: number, body: unknown) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (path.startsWith("/api/v1/own-calls")) {
      if (this.fail !== null) return say(409, { detail: this.fail });
      if (init.method === "DELETE") this.over = undefined;
      if (init.method === "PUT") {
        const id = decodeURIComponent(path.split("/").at(-1) ?? "");
        const call = JSON.parse(init.body ?? "null") as Call;
        if (call.misses === 0 && call.better === "same") this.kept.delete(id);
        else this.kept.set(id, call);
      }
      return say(200, this.calls());
    }
    if (path.startsWith("/api/v1/board?")) return say(200, this.board(path.includes("own_calls")));
    return say(200, []);
  });
  calls(): OwnCalls {
    const calls = [...this.kept].map(([playerId, call]) => ({ playerId, call }));
    return { season: "2027", open: this.open, most: this.most, calls, earlier: null };
  }
  board(own: boolean): BoardOut {
    const counted = LISTED.map((p) => {
      const call = own ? this.kept.get(p.playerId) : undefined;
      if (call === undefined) return p;
      return { ...p, call, listedPoints: p.points, points: calledPoints(p.points, call) };
    });
    const ranked = [...counted].sort((a, b) => b.points - a.points);
    return boardOf(
      ranked.map((p, i) => ({ ...p, valueRank: i + 1 })),
      own && this.over !== undefined ? { callsOver: this.over } : {},
    );
  }
}

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem = (key: string): string | null => this.data.get(key) ?? null;
  setItem = (key: string, value: string): void => void this.data.set(key, value);
  removeItem = (key: string): void => void this.data.delete(key);
}

beforeEach(() => {
  vi.stubGlobal("fetch", () => Promise.reject(new Error("no network in tests")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const text = (): string => document.body.textContent ?? "";

describe("the sums", () => {
  it("are the server's", () => {
    // As tests/unit/test_own_calls.py has them.
    expect(calledPoints(170, { misses: 7, better: "same" })).toBeCloseTo(100);
    expect(calledPoints(241, FOUR)).toBeCloseTo(165.9, 1);
    expect(calledPoints(200, { misses: 17, better: "much_better" })).toBe(0);
    expect(HOW_GOOD.map((h) => h.times)).toEqual([0.8, 0.9, 1, 1.1, 1.2]);
  });

  it("say a call in words", () => {
    expect(callWords(FOUR)).toBe("Misses 4 games, a bit worse");
    expect(callWords({ misses: 1, better: "same" })).toBe("Misses 1 game");
    expect(callWords({ misses: 0, better: "much_better" })).toBe("A lot better");
    expect(callWords({ misses: 0, better: "same" })).toBe("");
  });

  it("place him at his position alone", () => {
    const others = [...LISTED, player(9, { position: "WR", points: 400 })];
    const him = LISTED[0] as BoardPlayer;
    expect(placeWith(others, him, 240, listedOf)).toBe("RB1");
    expect(placeWith(others, him, 215, listedOf)).toBe("RB3");
  });
});

function control(server: Server, more: Partial<Parameters<typeof YourCall>[0]> = {}) {
  const onSaved = vi.fn();
  const view = render(
    <YourCall
      playerId="sleeper:1"
      players={LISTED}
      server={{ fetch: server.fetch, serverUrl: "https://x.test", token: "" }}
      onSaved={onSaved}
      {...more}
    />,
  );
  return { onSaved, ...view };
}
const puts = (server: Server): string[] => server.asked.filter((a) => a.startsWith("PUT"));
const more = (): Promise<HTMLElement> => screen.findByRole("button", { name: "One game more" });

describe("Your call", () => {
  it("shows both numbers at once and saves once after several presses", async () => {
    const server = new Server();
    const { onSaved } = control(server);
    const button = await more();
    for (let i = 0; i < 4; i += 1) fireEvent.click(button);
    fireEvent.click(screen.getByLabelText("A bit worse"));
    expect(text()).toContain("Listed240 points, RB1");
    expect(text()).toContain("Yours165 points, RB4");
    expect(text()).toContain("Your opinion, not our forecast.");
    expect(puts(server)).toEqual([]);
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(puts(server)).toEqual(["PUT /api/v1/own-calls/sleeper%3A1"]);
    expect(server.kept.get("sleeper:1")).toEqual(FOUR);
  });

  it("is saved when the view is closed right after a press", async () => {
    const server = new Server();
    const { onSaved, unmount } = control(server);
    fireEvent.click(await more());
    unmount();
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(server.kept.get("sleeper:1")).toEqual({ misses: 1, better: "same" });
  });

  it("goes back to the listed number with Put back", async () => {
    const server = new Server();
    server.kept.set("sleeper:1", FOUR);
    control(server);
    fireEvent.click(await screen.findByRole("button", { name: "Put back" }));
    expect(screen.queryByRole("button", { name: "Put back" })).toBeNull();
    await waitFor(() => expect(server.kept.size).toBe(0), { timeout: 4 * SAVE_AFTER_MS });
  });

  it("stops at no games and at all of them", async () => {
    const server = new Server();
    server.kept.set("sleeper:1", { misses: 16, better: "same" });
    control(server);
    await screen.findByRole("button", { name: "Put back" });
    fireEvent.click(await more());
    expect((await more()).hasAttribute("disabled")).toBe(true);
    expect(text()).toContain("Yours0 points");
  });

  it("says that an injury may be in the listed number already", async () => {
    control(new Server(), { players: [player(1, { injury: "Questionable" })] });
    await more();
    expect(text()).toContain("His listed number may already count some of his injury.");
  });

  it("is closed once the season has started, and says so", async () => {
    const server = new Server();
    server.open = false;
    control(server);
    await screen.findByText(/The 2027 season has started, so calls are closed/);
    expect(screen.queryByRole("button", { name: "One game more" })).toBeNull();
  });

  it("offers no 41st call, and still lets the 40th be changed", async () => {
    const server = new Server();
    server.most = 1;
    server.kept.set("sleeper:2", FOUR);
    const first = control(server);
    await screen.findByText(/You have a call on 1 players, which is the most/);
    first.unmount();
    control(server, { playerId: "sleeper:2" });
    await more();
  });

  it("says why a call didn't save and shows what is kept", async () => {
    const server = new Server();
    const { onSaved } = control(server);
    fireEvent.click(await more());
    server.fail = "The season has started. Calls are closed.";
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Your call didn't save. The season has started. Calls are closed.",
    );
    expect(screen.getByRole("status", { hidden: true }).textContent).toBe("0");
    expect(onSaved).not.toHaveBeenCalled();
  });

  it("can be read again when the first read failed", async () => {
    const server = new Server();
    server.fail = "Not now.";
    control(server);
    const again = await screen.findByRole("button", { name: "Try again", hidden: true });
    server.fail = null;
    fireEvent.click(again);
    await more();
  });
});

function open(server: Server, store = new Store()): Store {
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
  saveSetup(store, { ...DEFAULT_SETUP, teams: 10 });
  render(<BoardApp serverUrl="https://x.test" storage={store} fetch={server.fetch} />);
  return store;
}
const lists = (server: Server): string[] =>
  server.asked.filter((a) => a.startsWith("GET /api/v1/board?"));

describe("the Board", () => {
  it("says nothing of calls while there are none", async () => {
    open(new Server());
    await screen.findByText("Made Up1");
    expect(text()).not.toMatch(/your own call|Yours:/i);
  });

  it("marks a called player with both numbers and counts them over the list", async () => {
    const server = new Server();
    server.kept.set("sleeper:1", FOUR);
    server.kept.set("sleeper:2", { misses: 1, better: "same" });
    const store = open(server);
    await screen.findByText(/2 of your own calls count here/);
    expect(text()).toContain("Yours: 165 (listed 240)");
    expect(text()).not.toContain("165 pts");
    expect(lastBoardPath(store)).toContain("own_calls=true");
  });

  it("leaves them out for a look, without an empty list between, and counts them again", async () => {
    const server = new Server();
    server.kept.set("sleeper:1", FOUR);
    const store = open(server);
    await screen.findByText(/Your own call on 1 player counts here/);
    const asked = lastBoardPath(store);
    fireEvent.click(screen.getByRole("button", { name: "Show without" }));
    screen.getByText("Made Up1");
    await screen.findByText(/Your own calls are left out/);
    await waitFor(() => expect(text()).not.toContain("(listed"));
    expect(lists(server).at(-1)).not.toContain("own_calls");
    // The next visit counts them.
    expect(lastBoardPath(store)).toBe(asked);
    fireEvent.click(screen.getByRole("button", { name: "Count them" }));
    await waitFor(() => expect(text()).toContain("(listed 240)"));
  });

  it("says once that last season's are gone", async () => {
    const server = new Server();
    server.over = { season: "2026", count: 3, gone: true };
    open(server);
    await screen.findByText(/Your 3 calls for 2026 are gone: a call lasts one season/);
    fireEvent.click(screen.getByRole("button", { name: "Got it" }));
    await waitFor(() => expect(text()).not.toContain("are gone"));
    expect(server.asked).toContain("DELETE /api/v1/own-calls/earlier");
  });

  it("asks for a player's view by the list as it is now", () => {
    const him = LISTED[0] as BoardPlayer;
    const before = boardFacts(him, boardOf(LISTED), () => undefined);
    const now = boardOf([{ ...him, call: FOUR, listedPoints: 240, points: 165.2 }]);
    const tile = before.by?.(now)?.tiles.find((t) => t.name === "Projected");
    expect(tile).toEqual({
      name: "Projected",
      value: "165",
      under: "yours, listed 240",
      // The hover card shows no small line.
      alone: "yours 165 (listed 240)",
    });
    expect(before.by?.(boardOf([]))).toBeNull();
  });

  it("says why a player on injured reserve is in the tiers", () => {
    expect(injuryText(player(1, { injury: "IR", call: FOUR }))).toBe(
      "Made Up1 is listed IR: in the tiers by your own call.",
    );
  });
});

describe("the lines over a list", () => {
  it("say a season that has started, for one call and for more", () => {
    const over = { season: "2027", count: 1, gone: false };
    const { rerender } = render(<CallsOverLine over={over} onGotIt={() => undefined} />);
    expect(text()).toBe("The 2027 season has started, so your 1 call no longer counts.");
    rerender(<CallsOverLine over={{ ...over, count: 2 }} onGotIt={() => undefined} />);
    expect(text()).toBe("The 2027 season has started, so your 2 calls no longer count.");
  });

  it("say nothing with nothing to say", () => {
    render(<CallsLine count={0} off={false} onSwitch={() => undefined} />);
    render(<CallsOverLine over={undefined} onGotIt={() => undefined} />);
    expect(text()).toBe("");
  });
});

/** The words a picture writes. */
function written(draw: (x: never) => void): string[] {
  const words: string[] = [];
  const known: Record<string, unknown> = {
    fillText: (word: string) => words.push(word),
    measureText: (word: string) => ({ width: word.length * 10 }),
    createRadialGradient: () => ({ addColorStop: () => undefined }),
  };
  draw(
    new Proxy(known, {
      get: (own, key: string) => own[key] ?? (() => undefined),
      set: () => true,
    }) as never,
  );
  return words;
}

describe("a picture of the tiers", () => {
  const about = { position: "RB" as const, kept: () => false };
  const card = (players: readonly BoardPlayer[]): string[] =>
    written(
      tierCard({ chart: chartOf(players, about), position: "RB", season: "2027" }).draw,
    );

  it("marks a called number and says what the mark is", () => {
    const words = card([player(1), player(2, { call: FOUR, listedPoints: 330 })]);
    expect(words.filter((w) => w === "◆")).toHaveLength(1);
    expect(words).toContain("◆ my own call, not a projection");
  });

  it("is as before without one", () => {
    expect(card(LISTED).join()).not.toContain("◆");
  });
});

// ------------------------------------------------------------------ the cheat sheet

const made = {
  snapshot: {
    picks: [],
    context: {
      season: "2027",
      settings: { teams: 12, rounds: 16, draftType: "snake", reversalRound: 0 },
      slotToManagerId: {},
      tradedPicks: [],
      managers: [],
      roster: { slots: { QB: 1, RB: 2, WR: 2, TE: 1, K: 1, DEF: 1 }, positionLimits: {} },
    },
  },
  advice: {
    advice: { auction: null, advice: { options: [] } },
    projections: { season: "2027", standsInFor: null, readAt: "2027-08-20T12:00:00Z" },
  },
  availability: sheetFixture.availability,
  board: sheetFixture.board,
} as unknown as Parameters<typeof Sheet>[0]["made"]["sheet"];
/** The sheet with a call on its best back. */
const HIM = made.board.find((p) => p.position === "RB") as (typeof made.board)[number];
const calledSheet = {
  ...made,
  board: made.board.map((p) =>
    p === HIM
      ? { ...p, name: "Called Back", injury: "IR", call: FOUR, listedPoints: p.points + 60 }
      : p,
  ),
};
const BOTH = bothPoints({ points: HIM.points, listedPoints: HIM.points + 60 });

describe("the cheat sheet", () => {
  const rows = rowsOf(calledSheet.advice, calledSheet.board);
  const him = rows.find((r) => r.id === HIM.playerId) as Row;

  it("keeps a called player in the tiers whatever his status, as the server does", () => {
    expect(isUnavailable(him)).toBe(false);
    expect(isUnavailable({ ...him, call: undefined } as unknown as Row)).toBe(true);
    const backs = tiersByPosition(rows, calledSheet.snapshot.context).find(
      (g) => g.position === "RB",
    );
    expect(backs?.out).not.toContain(him);
  });

  it("prints the mark, both numbers, the key, and a way to leave them out", () => {
    const onCalls = vi.fn();
    render(<Sheet made={{ sheet: calledSheet, slot: 1 }} onCalls={onCalls} />);
    const row = screen.getAllByText("Called Back")[0]?.closest(".cs-player") as HTMLElement;
    within(row).getByRole("img", { name: "your own call" });
    expect(row.textContent).toContain(BOTH);
    expect(text()).toContain("◆ your own call, not a projection of ours");
    expect(text()).toContain("Your own call on 1 player counts here.");
    fireEvent.click(screen.getByRole("button", { name: "Show without" }));
    expect(onCalls).toHaveBeenCalledWith(true);
  });

  it("has no word of it without a call", () => {
    render(<Sheet made={{ sheet: made, slot: 1 }} onCalls={() => undefined} />);
    expect(text()).not.toMatch(/◆|own call/);
  });

  it("carries the mark to the kept page and the numbers to the spreadsheet", () => {
    const file = sheetFileText({
      rows,
      context: calledSheet.snapshot.context,
      standsIn: false,
      auction: false,
      tags: new Map(),
    });
    expect(file).toContain("Projected points,Listed points,Your call");
    expect(file).toContain('"Misses 4 games, a bit worse"');
    const html = keptHtml({
      title: "Made up",
      facts: [],
      made: "today",
      auction: false,
      groups: [{ position: "RB", tiers: [{ number: 1, rows: [him] }], out: [] }],
      windows: [],
      placed: [],
      notes: [],
      file: { name: "a.csv", text: "" },
      markOf: () => undefined,
    });
    expect(html).toContain(`<b aria-label="your own call">◆</b> ${BOTH}`);
  });
});
