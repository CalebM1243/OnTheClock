/** The draft board grid, "Finish for me" and the bid the panel advises. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { useState } from "preact/hooks";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { AuctionOut, DraftPick, DraftSnapshot } from "../src/core/api.gen";
import { buildView, type PanelView } from "../src/core/view";
import { AuctionBox } from "../src/practice/Auction";
import {
  advisedBid,
  Autopilot,
  GAVE_UP,
  GIVE_UP_MS,
  NO_NUMBER_MS,
  PACE_MS,
  withinReach,
} from "../src/practice/Autopilot";
import { Board, useSender } from "../src/practice/Board";
import { shortName } from "../src/core/short-name";
import { boardRows, DraftBoard } from "../src/practice/DraftBoard";
import type { Client, PracticeState } from "../src/practice/load";
import type { Session } from "../src/practice/session";
import { NOW, auctionState, demoState } from "./helpers";

afterEach(cleanup);

const pick = (pickNo: number, round: number, slot: number, amount: number | null = null) =>
  ({
    pickNo,
    round,
    roundPick: ((pickNo - 1) % 3) + 1,
    draftSlot: slot,
    auctionAmount: amount,
    manager: { draftSlot: slot },
    player: { name: `Player Number${pickNo}`, position: "RB", playerKey: "sleeper:1" },
  }) as DraftPick;

const press = (button: HTMLElement): Promise<void> =>
  act(async () => {
    fireEvent.click(button);
    await Promise.resolve();
  });

const block = { playerId: "a2", name: "Player a2", position: "RB", nflTeam: "SF", nominator: "T1" };

function auction(extra: Partial<AuctionOut> = {}): AuctionOut {
  return {
    budget: 200,
    budgetLeft: 112,
    maxBid: 100,
    spotsLeft: 13,
    phase: "bid",
    block,
    lastSale: null,
    ...extra,
  };
}

function practice(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: `practice-${"ab12".repeat(8)}`,
    slot: 7,
    teams: 12,
    rounds: 16,
    picksMade: 30,
    totalPicks: 192,
    complete: false,
    yourTurn: true,
    clock: { pickNo: 31, round: 3, roundPick: 7, slot: 7, managerId: "m7" },
    mine: [],
    leaguemates: [],
    auction: null,
    ...extra,
  } as PracticeState;
}

describe("the draft board", () => {
  it("puts snake picks under their team and round, auction buys in order", () => {
    const snake = boardRows([pick(1, 1, 1), pick(3, 1, 3), pick(4, 2, 3)], 3, 2, false);
    expect(snake.map((row) => row.map((p) => p?.pickNo ?? 0))).toEqual([
      [1, 0, 3],
      [0, 0, 4],
    ]);
    const sales = boardRows([pick(1, 1, 2, 40), pick(2, 1, 2, 9), pick(3, 1, 1, 5)], 3, 2, true);
    expect(sales.map((row) => row.map((p) => p?.pickNo ?? 0))).toEqual([
      [3, 1, 0],
      [0, 2, 0],
    ]);
    // Never outside the grid, whatever the server sends.
    expect(
      boardRows([pick(9, 7, 1), pick(1, 1, 9)], 3, 2, false)
        .flat()
        .some(Boolean),
    ).toBe(false);
  });

  it("shortens names but not a defense's", () => {
    expect(shortName("Amon-Ra St. Brown", "WR")).toBe("A. St. Brown");
    expect(shortName("Los Angeles Rams", "DEF")).toBe("Los Angeles Rams");
    expect(shortName("Hollywood", "WR")).toBe("Hollywood");
  });

  it("says who is on the clock, and names teams and rounds for a screen reader", () => {
    const draft = practice({
      teams: 3,
      rounds: 2,
      slot: 2,
      clock: { pickNo: 2, round: 1, roundPick: 2, slot: 2, managerId: "m2" },
      leaguemates: [1, 2, 3].map((slot) => ({
        slot,
        name: slot === 2 ? "You" : `Team ${slot}`,
        budgetLeft: null,
        spotsLeft: null,
      })),
    });
    render(
      <DraftBoard
        draft={draft}
        snapshot={{ picks: [pick(1, 1, 1)] } as unknown as DraftSnapshot}
      />,
    );
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual([
      "Round",
      "Team 1",
      "You",
      "Team 3",
    ]);
    expect(screen.getByText("On the clock").closest("td")?.dataset.mine).toBe("");
    expect(screen.getByText("P. Number1")).toBeTruthy();
    cleanup();
    render(<DraftBoard draft={{ ...draft, complete: true }} snapshot={null} />);
    expect(screen.queryByText("On the clock")).toBeNull();
  });
});

const snakeView = (): PanelView => buildView(demoState({ picksMade: 30 }), 7, NOW);

function withBlock(extra: object | null): PanelView {
  const view = buildView(auctionState(), 7, NOW);
  const onBlock = extra === null ? null : { playerId: "a2", verdict: "bid", bidUpTo: 30, ...extra };
  return {
    ...view,
    advice: { ...view.advice, auction: { ...view.advice.auction, onBlock } },
  } as unknown as PanelView;
}

describe("the bid the panel advises", () => {
  const draft = practice({ clock: null, auction: auction() });

  it("is for the player up now, within the money, and 0 to let him go", () => {
    expect(advisedBid(withBlock({}), draft)).toBe(30);
    expect(advisedBid(withBlock({ playerId: "sleeper:a2" }), draft)).toBe(30);
    expect(advisedBid(withBlock({ bidUpTo: 150 }), draft)).toBe(100);
    expect(advisedBid(withBlock({ verdict: "letGo" }), draft)).toBe(0);
    expect(advisedBid(withBlock({ playerId: "a3" }), draft)).toBeNull();
    expect(advisedBid(withBlock(null), draft)).toBeNull();
    expect(
      advisedBid(withBlock({}), { ...draft, auction: auction({ phase: "nominate" }) }),
    ).toBeNull();
  });

  function box(advised: number | null, waiting = false) {
    const fetch = vi.fn((_url: string, _init: { body?: string }) =>
      Promise.resolve({ status: 200, json: () => Promise.resolve(draft) }),
    );
    render(
      <AuctionBox
        api={{ fetch, baseUrl: "https://otc.example", token: "k" }}
        draft={draft}
        auction={auction()}
        advised={advised}
        waiting={waiting}
        onChange={() => undefined}
      />,
    );
    return fetch;
  }
  const sent = (fetch: ReturnType<typeof box>): unknown =>
    JSON.parse(fetch.mock.calls[0]?.[1].body ?? "null");

  it("one tap bids it; a number typed wins", async () => {
    const one = box(30);
    await press(screen.getByRole("button", { name: "Bid up to $30" }));
    expect(sent(one)).toEqual({ maxBid: 30 });
    cleanup();
    const two = box(30);
    fireEvent.input(screen.getByLabelText("The most you'll pay"), { target: { value: "12" } });
    await press(screen.getByRole("button", { name: /^Bid/ }));
    expect(sent(two)).toEqual({ maxBid: 12 });
  });

  it("without a number to bid, an empty box is still refused", async () => {
    const none = box(0);
    await press(screen.getByRole("button", { name: /^Bid/ }));
    expect(none).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("Type a whole number");
    cleanup();
    box(30, true);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Pass" }).disabled).toBe(true);
  });
});

describe("Finish for me", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());
  const api = {} as Client;
  const wait = (ms: number): Promise<void> =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  function pilot(extra: object = {}) {
    const onSend = vi.fn();
    const onStop = vi.fn();
    const onArrive = vi.fn();
    const at = (more: object = {}) => (
      <Autopilot
        api={api}
        mode="finish"
        from={-1}
        draft={practice()}
        view={snakeView()}
        boardPicks={30}
        busy={false}
        onSend={onSend}
        onStop={onStop}
        onArrive={onArrive}
        {...extra}
        {...more}
      />
    );
    return { onSend, onStop, onArrive, at, ...render(at()) };
  }

  it("plays each turn once, at its own pace", async () => {
    const { onSend, at, rerender } = pilot();
    await wait(PACE_MS - 1);
    expect(onSend).not.toHaveBeenCalled();
    await wait(1);
    expect(onSend).toHaveBeenCalledOnce();
    // The answer is out, then back, for the same board: never the same pick again.
    rerender(at({ busy: true }));
    rerender(at({ busy: false }));
    await wait(PACE_MS * 3);
    expect(onSend).toHaveBeenCalledOnce();
  });

  it("does nothing when it is off, stopped in time, or the panel is behind", async () => {
    const off = pilot({ mode: null });
    const behind = pilot({ boardPicks: 29 });
    const stopped = pilot();
    stopped.rerender(stopped.at({ mode: null }));
    await wait(PACE_MS * 2);
    for (const one of [off, behind, stopped]) expect(one.onSend).not.toHaveBeenCalled();
  });

  it("gives up when no advice comes, and says so", async () => {
    const { onSend, onStop } = pilot({ boardPicks: 29 });
    await wait(GIVE_UP_MS);
    expect(onSend).not.toHaveBeenCalled();
    expect(onStop).toHaveBeenCalledWith(GAVE_UP);
  });

  it("bids in an auction, and passes on a player to let go", async () => {
    const draft = practice({ clock: null, auction: auction() });
    const { onSend } = pilot({ draft, view: withBlock({ verdict: "letGo" }) });
    await wait(PACE_MS);
    expect(onSend).toHaveBeenCalledOnce();
  });
});

describe("Skip ahead", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());
  const wait = (ms: number): Promise<void> =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  const draft = practice({ clock: null, auction: auction() });

  function skip(view: PanelView, extra: Partial<PracticeState> = {}, from = 20, boardPicks = 30) {
    const bodies: unknown[] = [];
    const api: Client = {
      baseUrl: "https://x.example",
      token: "",
      fetch: (url, init) => {
        bodies.push([url.split("/").at(-1), JSON.parse(String(init?.body))]);
        return Promise.resolve(new Response("{}"));
      },
    };
    const onStop = vi.fn();
    const onArrive = vi.fn();
    render(
      <Autopilot
        api={api}
        mode="skip"
        from={from}
        draft={{ ...draft, ...extra }}
        view={view}
        boardPicks={boardPicks}
        busy={false}
        onSend={(call) => void call()}
        onStop={onStop}
        onArrive={onArrive}
      />,
    );
    return { bodies, onStop, onArrive };
  }
  const PASS = [["bid", { maxBid: 0 }]];

  it("counts a player as within reach when his likely price is no more than the most to bid", () => {
    expect(withinReach(withBlock({ bidUpTo: 30, likelyPrice: 30 }), draft)).toBe(true);
    expect(withinReach(withBlock({ bidUpTo: 30, likelyPrice: 31 }), draft)).toBe(false);
    expect(withinReach(withBlock({ bidUpTo: 30, likelyPrice: null }), draft)).toBe(true);
    expect(withinReach(withBlock({ verdict: "letGo", bidUpTo: 9, likelyPrice: 2 }), draft)).toBe(
      false,
    );
  });

  it("passes, never bids, on a player out of reach", async () => {
    const { bodies, onArrive } = skip(withBlock({ bidUpTo: 18, likelyPrice: 52 }));
    await wait(PACE_MS);
    expect(bodies).toEqual(PASS);
    expect(onArrive).not.toHaveBeenCalled();
  });

  it("stops at one within reach, and on the turn to put a player up, sending nothing", async () => {
    const reach = skip(withBlock({ bidUpTo: 30, likelyPrice: 25 }));
    const turn = skip(withBlock(null), { auction: auction({ phase: "nominate", block: null }) });
    await wait(PACE_MS);
    for (const one of [reach, turn]) {
      expect(one.onArrive).toHaveBeenCalledOnce();
      expect(one.bodies).toEqual([]);
    }
  });

  it("passes on the player it was pressed for, whatever he is worth", async () => {
    const { bodies } = skip(withBlock({ bidUpTo: 30, likelyPrice: 25 }), {}, 30);
    await wait(PACE_MS);
    expect(bodies).toEqual(PASS);
  });

  it("waits for the panel, and a little for a number that may be on its way", async () => {
    const late = skip(withBlock({ bidUpTo: 18, likelyPrice: 52 }), {}, 20, 29);
    const none = skip(withBlock({ verdict: "letGo", bidUpTo: null, likelyPrice: null }));
    await wait(NO_NUMBER_MS - 1);
    expect(none.bodies).toEqual([]);
    await wait(1);
    expect(none.bodies).toEqual(PASS);
    await wait(GIVE_UP_MS);
    expect(late.bodies).toEqual([]);
    expect(late.onStop).toHaveBeenCalledWith(GAVE_UP);
  });
});

describe("taking the last pick back", () => {
  const mine = [
    { pickNo: 7, round: 1, slot: 7, team: "You", name: "First Man", position: "RB", isYou: true },
    { pickNo: 18, round: 2, slot: 7, team: "You", name: "Second Man", position: "WR", isYou: true },
  ] as unknown as PracticeState["mine"];
  const before = practice({ mine, canUndo: true, notes: [], recent: [] });
  const session = (on: boolean): Session => ({
    told: { snapshot: null, report: null, noReport: false, bid: null, top: null },
    tell: () => undefined,
    auto: {
      on,
      mode: on ? "finish" : null,
      from: 0,
      skipped: null,
      start: () => undefined,
      skip: () => undefined,
      stop: () => undefined,
      arrive: () => undefined,
    },
    alone: { on: false, can: true, set: () => undefined },
    past: [],
    result: null,
  });

  function Page(props: { readonly api: Client; readonly start: PracticeState; on?: boolean }) {
    const [draft, setDraft] = useState(props.start);
    return (
      <Board
        api={props.api}
        draft={draft}
        onNew={() => undefined}
        sender={useSender(props.api, setDraft)}
        session={session(props.on ?? false)}
      />
    );
  }

  const server = (after: PracticeState, status = 200) => {
    const seen: { url: string; body: string }[] = [];
    const api: Client = {
      baseUrl: "https://x.example",
      token: "",
      fetch: (url, init) => {
        if (!url.endsWith("/undo"))
          return Promise.resolve(new Response(JSON.stringify({ players: [] })));
        seen.push({ url, body: init?.body ?? "" });
        const body = status === 200 ? after : { detail: "The board has moved on." };
        return Promise.resolve(new Response(JSON.stringify(body), { status }));
      },
    };
    return { api, seen };
  };
  const undo = () => screen.queryByRole("button", { name: "Undo your pick of Second Man" });

  it("asks for the pick the page believes is last, and says the rest may differ", async () => {
    const after = { ...before, mine: mine.slice(0, 1), picksMade: 17 };
    const { api, seen } = server(after);
    render(<Page api={api} start={before} />);
    fireEvent.click(undo()!);
    expect(document.activeElement?.id).toBe("otp-turn");
    await screen.findByText(/Second Man is back on the board\. The other teams may pick/);
    expect(JSON.parse(seen[0]!.body)).toEqual({ lastPickNo: 30 });
    expect(undo()).toBeNull();
    expect(screen.getByRole("button", { name: "Undo your pick of First Man" })).toBeTruthy();
  });

  it("says why when the server refuses, and keeps the board", async () => {
    render(<Page api={server(before, 409).api} start={before} />);
    fireEvent.click(undo()!);
    expect((await screen.findByRole("alert")).textContent).toBe("The board has moved on.");
    expect(undo()).not.toBeNull();
    expect(screen.queryByText(/is back on the board/)).toBeNull();
  });

  it("is away with nothing to take back, and waits while the draft is finished for you", () => {
    render(<Page api={server(before).api} start={{ ...before, canUndo: false }} />);
    expect(undo()).toBeNull();
    cleanup();
    render(<Page api={server(before).api} start={before} on />);
    expect((undo() as HTMLButtonElement).disabled).toBe(true);
  });
});
