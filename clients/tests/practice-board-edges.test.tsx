/** The practice board: what it says at each moment, what it asks the server for and when, and
 * the taps that must not lose or send anything by accident. */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { useState } from "preact/hooks";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { AuctionOut, DraftPick, DraftSnapshot } from "../src/core/api.gen";
import { buildView } from "../src/core/view";
import { AdvisedButton, advisedPlayer } from "../src/practice/Advised";
import { AuctionBox, Bidding } from "../src/practice/Auction";
import { Board, PicksSoFar, useSender } from "../src/practice/Board";
import { Covered } from "../src/practice/Covered";
import { boardRows, DraftBoard, shortName } from "../src/practice/DraftBoard";
import type { Client, PracticePick, PracticePlayer, PracticeState } from "../src/practice/load";
import { TURN_ID } from "../src/practice/place";
import type { Session } from "../src/practice/session";
import { auctionOption, auctionState, demoState, NOW } from "./helpers";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const PLAYERS: readonly PracticePlayer[] = [
  { playerId: "1", name: "Ja'Marr Chase", position: "WR", nflTeam: "CIN", adp: 2.14 },
  { playerId: "2", name: "Free Agent", position: "RB", nflTeam: null, adp: 180 },
];

const own = (pickNo: number, name: string, extra: Partial<PracticePick> = {}): PracticePick => ({
  pickNo,
  round: Math.ceil(pickNo / 8),
  team: "You",
  isYou: true,
  kept: false,
  name,
  position: "RB",
  price: null,
  playerId: name,
  nflTeam: "ATL",
  ...extra,
});

function state(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: `practice-${"ab12".repeat(8)}`,
    slot: 3,
    managerId: "m3",
    teams: 8,
    rounds: 15,
    picksMade: 2,
    totalPicks: 120,
    complete: false,
    yourTurn: true,
    clock: { pickNo: 3, round: 1, roundPick: 3, slot: 3, managerId: "m3" },
    clockTeam: "You",
    recent: [],
    mine: [],
    leaguemates: [],
    notes: [],
    auction: null,
    byHand: false,
    entered: [],
    canUndo: false,
    ...extra,
  };
}

const block = { playerId: "a2", name: "Player A", position: "RB", nflTeam: "SF", nominator: "T1" };
const auction = (extra: Partial<AuctionOut> = {}): AuctionOut => ({
  budget: 200,
  budgetLeft: 160,
  maxBid: 146,
  spotsLeft: 15,
  phase: "bid",
  block,
  lastSale: null,
  ...extra,
});
const inAuction = (more: Partial<AuctionOut> = {}, extra: Partial<PracticeState> = {}) =>
  state({ clock: null, clockTeam: null, yourTurn: false, auction: auction(more), ...extra });

type Reply = { status: number; body?: unknown };

function server(
  reply: (path: string, body: unknown) => Reply | Promise<Reply> = () => ({ status: 200 }),
) {
  const sent: { path: string; query: URLSearchParams; body: unknown }[] = [];
  const api: Client = {
    baseUrl: "https://otc.example",
    token: "k",
    fetch: async (url, init) => {
      const { pathname, searchParams } = new URL(url);
      const path = pathname.split("/").at(-1) ?? "";
      const body: unknown = init.body === undefined ? null : JSON.parse(init.body);
      sent.push({ path, query: searchParams, body });
      const got = path === "players" ? null : await reply(path, body);
      const at =
        got ??
        (await (listed ?? (() => ({ status: 200, body: { players: [...PLAYERS] } })))(
          searchParams,
        ));
      return { status: at.status, json: () => Promise.resolve(at.body ?? {}) };
    },
  };
  let listed: ((query: URLSearchParams) => Reply | Promise<Reply>) | null = null;
  return {
    api,
    sent,
    list: (answer: typeof listed) => (listed = answer),
    asked: () => sent.filter((s) => s.path === "players"),
    acts: () => sent.filter((s) => s.path !== "players"),
  };
}

type Auto = Session["auto"];
function session(auto: Partial<Auto> = {}, extra: Partial<Session> = {}): Session {
  return {
    told: { snapshot: null, report: null, noReport: false, bid: null, top: null },
    tell: () => undefined,
    auto: {
      on: false,
      mode: null,
      from: 0,
      skipped: null,
      start: () => undefined,
      skip: () => undefined,
      stop: () => undefined,
      arrive: () => undefined,
      ...auto,
    },
    alone: { on: false, can: true, set: () => undefined },
    past: [],
    result: null,
    ...extra,
  };
}

interface PageProps {
  readonly api: Client;
  readonly start: PracticeState;
  readonly session?: Session;
  readonly onNew?: () => void;
  readonly onGone?: (status: number) => void;
}
/** The board with its own draft; `next` puts another one on it, as the page would. */
let next: (draft: PracticeState) => void = () => undefined;
function Page(props: PageProps) {
  const [draft, setDraft] = useState(props.start);
  next = (d) => void act(() => setDraft(d));
  return (
    <Board
      api={props.api}
      draft={draft}
      onNew={props.onNew ?? (() => undefined)}
      sender={useSender(props.api, setDraft, props.onGone)}
      session={props.session ?? session()}
    />
  );
}

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>("button", { name });
const press = (name: string | RegExp) => fireEvent.click(button(name));
const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const search = (value: string) =>
  fireEvent.input(screen.getByRole("searchbox", { name: "Search players" }), { target: { value } });
const turn = () => document.getElementById(TURN_ID)?.textContent?.trim();

describe("the line that says whose turn it is", () => {
  const line = (draft: PracticeState): string | undefined => {
    render(<Page api={server().api} start={draft} />);
    return turn();
  };

  it("names the pick, and who makes it", () => {
    expect(line(state())).toBe("You're on the clock. Round 1, pick 3 (3 overall)");
    cleanup();
    expect(line(state({ yourTurn: false, clockTeam: "Team 4" }))).toBe(
      "Team 4 is picking. Round 1, pick 3 (3 overall)",
    );
    cleanup();
    expect(line(state({ yourTurn: false, clockTeam: null, clock: null }))).toBe(
      "Another team is picking.",
    );
  });

  it("counts an auction's sales from one", () => {
    expect(line(inAuction())).toBe("Sale 3 of 120");
  });

  it("says the draft is over, and leaves nothing to press", () => {
    render(<Page api={server().api} start={state({ complete: true })} />);
    expect(screen.getByText(/^Draft complete\. Your grade and season odds/)).toBeTruthy();
    expect(screen.queryAllByRole("button")).toEqual([]);
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(screen.getByRole("region", { name: "Draft board" })).toBeTruthy();
  });
});

describe("the list of players left", () => {
  beforeEach(() => vi.useFakeTimers());

  it("shows position, team and average pick, without a gap for a man with no team", async () => {
    render(<Page api={server().api} start={state()} />);
    await wait(0);
    const rows = within(screen.getByRole("list", { name: "Players left" })).getAllByRole(
      "listitem",
    );
    expect(rows[0]?.querySelector("small")?.textContent).toBe("WR CIN · Pick 1.02");
    expect(rows[1]?.querySelector("small")?.textContent).toBe("RB Pick 23.04");
  });

  it("is asked for at once, then a moment after the last key, and once a pick is in", async () => {
    const { api, asked } = server();
    render(<Page api={api} start={state()} />);
    await wait(0);
    expect(asked()).toHaveLength(1);
    search("c");
    await wait(200);
    search("ch");
    await wait(249);
    expect(asked()).toHaveLength(1);
    await wait(1);
    expect(asked()).toHaveLength(2);
    expect(asked()[1]?.query.get("q")).toBe("ch");
    next(state({ picksMade: 13 }));
    await wait(250);
    expect(asked()).toHaveLength(3);
  });

  it("asks for one position at a time, and shows which", async () => {
    const { api, asked } = server();
    render(<Page api={api} start={state()} />);
    const chips = within(screen.getByRole("group", { name: "Position" })).getAllByRole("button");
    expect(chips.map((c) => c.textContent)).toEqual(["All", "QB", "RB", "WR", "TE", "K", "DEF"]);
    const pressed = () => chips.filter((c) => c.getAttribute("aria-pressed") === "true");
    expect(pressed().map((c) => c.textContent)).toEqual(["All"]);
    press("TE");
    await wait(0);
    expect(pressed().map((c) => c.textContent)).toEqual(["TE"]);
    expect(asked().at(-1)?.query.get("position")).toBe("TE");
    press("All");
    await wait(0);
    expect(asked().at(-1)?.query.get("position")).toBeNull();
  });

  it("never shows a slow answer over a newer one", async () => {
    const { api, list } = server();
    let late: (reply: Reply) => void = () => undefined;
    list((q) =>
      q.get("q") === null
        ? new Promise<Reply>((give) => (late = give))
        : { status: 200, body: { players: [PLAYERS[1]] } },
    );
    render(<Page api={api} start={state()} />);
    await wait(0);
    search("free");
    await wait(250);
    expect(screen.getByText("Free Agent")).toBeTruthy();
    late({ status: 200, body: { players: [PLAYERS[0]] } });
    await wait(0);
    expect(screen.getByText("Free Agent")).toBeTruthy();
    expect(screen.queryByText("Ja'Marr Chase")).toBeNull();
  });

  it("says why it could not be read, until it can", async () => {
    const { api, list } = server();
    list(() => ({ status: 429, body: { detail: "Too many requests." } }));
    render(<Page api={api} start={state()} />);
    await wait(0);
    expect(screen.getByRole("alert").textContent).toBe("Too many requests.");
    list(null);
    press("WR");
    await wait(0);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Ja'Marr Chase")).toBeTruthy();
  });

  it("is left alone while the draft is finished for the person, and once it is over", async () => {
    const one = server();
    render(<Page api={one.api} start={state()} session={session({ on: true, mode: "finish" })} />);
    const two = server();
    render(<Page api={two.api} start={state({ complete: true })} />);
    await wait(1000);
    expect([one.asked(), two.asked()]).toEqual([[], []]);
  });

  it("is a stop for the keyboard only when none of its buttons is", async () => {
    render(<Page api={server().api} start={state({ yourTurn: false })} />);
    await wait(0);
    const list = () => screen.getByRole("list", { name: "Players left" });
    expect(list().tabIndex).toBe(0);
    expect(button("Draft Ja'Marr Chase").disabled).toBe(true);
    next(state());
    await wait(0);
    expect(list().getAttribute("tabindex")).toBeNull();
    expect(button("Draft Ja'Marr Chase").disabled).toBe(false);
  });

  it("says how many are left after a search, and nothing when only a pick changed it", async () => {
    render(<Page api={server().api} start={state()} />);
    const said = () => document.querySelector(".otp-filters .otp-sr")?.textContent;
    await wait(2000);
    expect(said()).toBe("");
    press("WR");
    await wait(0);
    await wait(500);
    expect(said()).toBe("2 players");
    next(state({ picksMade: 13 }));
    await wait(2000);
    expect(said()).toBe("2 players");
  });
});

describe("picking from the list", () => {
  it("holds every Draft button while a pick is on its way, and shows a refusal", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    const gone = vi.fn();
    const { api, acts } = server((path) =>
      path === "pick" ? new Promise<Reply>((give) => (answer = give)) : { status: 500 },
    );
    render(<Page api={api} start={state()} onGone={gone} />);
    await screen.findByText("Ja'Marr Chase");
    press("Draft Ja'Marr Chase");
    expect(button("Draft Free Agent").disabled).toBe(true);
    expect(acts()).toHaveLength(1);
    void act(() => answer({ status: 409, body: { detail: "He is gone." } }));
    expect((await screen.findByRole("alert")).textContent).toBe("He is gone.");
    expect(button("Draft Free Agent").disabled).toBe(false);
    expect(gone).toHaveBeenCalledWith(409);
    press("Draft Free Agent");
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("drops an old refusal when a new key is in", async () => {
    const { api } = server(() => ({ status: 409, body: { detail: "He is gone." } }));
    const { rerender } = render(<Page api={api} start={state()} />);
    await screen.findByText("Ja'Marr Chase");
    press("Draft Ja'Marr Chase");
    await screen.findByText("He is gone.");
    rerender(<Page api={{ ...api, token: "new" }} start={state()} />);
    await waitFor(() => expect(screen.queryByText("He is gone.")).toBeNull());
  });

  it("puts a player up only with an amount the person can pay, and empties the box after", async () => {
    const nominate = { phase: "nominate", block: null } as const;
    const { api, acts } = server(() => ({
      status: 200,
      body: inAuction(nominate, { picksMade: 3 }),
    }));
    render(<Page api={api} start={inAuction(nominate)} />);
    await screen.findByText("Ja'Marr Chase");
    const most = () => screen.getByLabelText<HTMLInputElement>("The most you'll pay");
    expect(most().placeholder).toBe("$1 to $146");
    for (const bad of ["", "0", "147", "ten"]) {
      fireEvent.input(most(), { target: { value: bad } });
      press("Put up Ja'Marr Chase");
      expect((await screen.findByRole("alert")).textContent).toBe(
        "First say the most you'll pay: $1 to $146.",
      );
      // The list is long: the box is brought into sight, ready to type in.
      expect(document.activeElement).toBe(most());
    }
    expect(acts()).toEqual([]);
    fireEvent.input(most(), { target: { value: "146" } });
    press("Put up Ja'Marr Chase");
    await waitFor(() => expect(most().value).toBe(""));
    expect(acts()[0]?.body).toEqual({ playerId: "1", maxBid: 146 });
  });

  it("offers no player and no amount while another is up for bids (the bid is under the advice)", async () => {
    render(<Page api={server().api} start={inAuction()} />);
    await screen.findByText("Ja'Marr Chase");
    expect(button("Put up Ja'Marr Chase").disabled).toBe(true);
    expect(screen.queryByLabelText("The most you'll pay")).toBeNull();
  });
});

describe("New draft", () => {
  it("counts what would be lost, in a snake draft and in an auction", () => {
    const words = (draft: PracticeState): string | null | undefined => {
      cleanup();
      render(<Page api={server().api} start={draft} />);
      press("New draft");
      return document.getElementById("otp-leave-text")?.textContent;
    };
    const [one, two] = [own(3, "A"), own(14, "B")];
    expect(words(state({ mine: [one] }))).toBe("Leave this draft? Your 1 player is lost.");
    expect(words(state({ mine: [one, two] }))).toBe("Leave this draft? Your 2 players are lost.");
    expect(words(inAuction({}, { mine: [one] }))).toBe(
      "Leave this auction? Your 1 player and $160 left are lost.",
    );
  });

  it("stays open for any key but Escape, and takes no focus when the board opens", () => {
    render(<Page api={server().api} start={state({ mine: [own(3, "A")] })} />);
    expect(document.activeElement).toBe(document.body);
    press("New draft");
    const ask = screen.getByRole("group", { name: /^Leave this draft/ });
    fireEvent.keyDown(ask, { key: "Enter" });
    expect(screen.queryByRole("button", { name: "Stay" })).not.toBeNull();
    fireEvent.keyDown(ask, { key: "Escape" });
    expect(screen.queryByRole("button", { name: "Stay" })).toBeNull();
  });

  it("is not there once the draft is finished: the site's menu is", () => {
    render(<Page api={server().api} start={state({ complete: true, mine: [own(3, "A")] })} />);
    expect(screen.queryByRole("button", { name: "New draft" })).toBeNull();
  });
});

describe("the toolbar", () => {
  const note = () => document.querySelector(".otp-tools .otp-note")?.textContent;
  const shown = (draft: PracticeState, auto: Partial<Auto> = {}, extra: Partial<Session> = {}) => {
    cleanup();
    render(<Page api={server().api} start={draft} session={session(auto, extra)} />);
  };

  it("says what Skip ahead did, and only for the sale it stopped at", () => {
    const skipped = { from: 1, to: 2 };
    shown(inAuction(), { skipped });
    expect(note()).toBe("Passed on 1 player. Player A is within reach.");
    shown(inAuction({ phase: "nominate", block: null }), { skipped: { from: 0, to: 2 } });
    expect(note()).toBe("Passed on 2 players. It is your turn to put a player up.");
    shown(inAuction({}, { picksMade: 3 }), { skipped });
    expect(note()).toBe("");
    shown(inAuction(), { skipped: { from: 2, to: 2 } });
    expect(note()).toBe("");
    shown(inAuction());
    expect(note()).toBe("");
  });

  it("says what is running, and offers Stop", () => {
    const stop = vi.fn();
    shown(inAuction(), { on: true, mode: "skip", stop });
    expect(note()).toMatch(/^Passing until a player/);
    expect(screen.queryByRole("button", { name: "Skip ahead" })).toBeNull();
    press("Stop");
    expect(stop).toHaveBeenCalledWith(null);
    shown(state(), { on: true, mode: "finish" });
    expect(note()).toMatch(/^Taking your top pick each turn/);
    expect(screen.queryByText(/players sold/)).toBeNull();
  });

  it("leaves out whoever was taken while the draft is finished for you", async () => {
    const first = PLAYERS[0];
    if (first === undefined) throw new Error("no players");
    const picks = (ids: readonly string[]) =>
      ({ picks: ids.map((platformId) => ({ player: { platformId } })) }) as unknown as NonNullable<
        Session["told"]["snapshot"]
      >;
    const { api } = server();
    const at = (on: boolean, ids: readonly string[]) => (
      <Page
        api={api}
        start={state()}
        session={session(
          { on, mode: on ? "finish" : null },
          { told: { snapshot: picks(ids), report: null, noReport: false, bid: null, top: null } },
        )}
      />
    );
    cleanup();
    const { rerender } = render(at(false, []));
    await screen.findByText(first.name);
    rerender(at(true, [`sleeper:${first.playerId}`]));
    expect(screen.queryByText(first.name)).toBeNull();
    rerender(
      at(
        true,
        PLAYERS.map((p) => p.playerId),
      ),
    );
    expect(screen.getByText(/show here again after you press Stop/)).toBeDefined();
  });

  it("says how far an auction is while it is finished, without announcing every sale", () => {
    const draft = inAuction({}, { picksMade: 43, totalPicks: 128 });
    shown(draft, { on: true, mode: "finish" });
    const far = screen.getByText("43 of 128 players sold. An auction takes a few minutes.");
    expect(far.closest('[role="status"]')).toBeNull();
    shown(draft, { on: true, mode: "skip" });
    expect(screen.queryByText(/players sold/)).toBeNull();
  });

  it("starts what its buttons say", () => {
    const [start, skip] = [vi.fn(), vi.fn()];
    shown(inAuction(), { start, skip });
    press("Skip ahead");
    expect([skip.mock.calls.length, start.mock.calls.length]).toEqual([1, 0]);
    press("Finish for me");
    expect(start).toHaveBeenCalledOnce();
    // An auction takes minutes: the board is shown filling, not a list that stays still.
    expect(button("Draft board").getAttribute("aria-pressed")).toBe("true");
    for (const draft of [state(), inAuction({ phase: "nominate", block: null })]) {
      shown(draft);
      expect(screen.queryByRole("button", { name: "Skip ahead" })).toBeNull();
    }
  });

  it("hides the advice once, and only where the draft can do without it", () => {
    const set = vi.fn();
    shown(state(), {}, { alone: { on: false, can: true, set } });
    press("Hide advice");
    expect(set).toHaveBeenCalledWith(true);
    expect(document.activeElement?.id).toBe(TURN_ID);
    for (const alone of [
      { on: true, can: true, set },
      { on: false, can: false, set },
    ]) {
      shown(state(), {}, { alone });
      expect(screen.queryByRole("button", { name: "Hide advice" })).toBeNull();
    }
  });

  it("switches between the list and the whole board, and keeps what was typed", async () => {
    shown(state());
    search("cha");
    expect(button("Players").getAttribute("aria-pressed")).toBe("true");
    press("Draft board");
    expect(button("Draft board").getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(screen.getByRole("region", { name: "Draft board" })).toBeTruthy();
    press("Players");
    expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe("cha");
    await screen.findByText("Ja'Marr Chase");
  });
});

describe("the player taken back", () => {
  it("is named until the next pick, and the button waits while one is sent", async () => {
    const mine = [own(3, "First"), own(14, "Second")];
    const before = state({ mine, canUndo: true, picksMade: 14 });
    const after = state({ mine: mine.slice(0, 1), canUndo: true, picksMade: 13 });
    const { api } = server(() => ({ status: 200, body: after }));
    render(<Page api={api} start={before} />);
    press("Undo your pick of Second");
    expect(button("Undo your pick of Second").disabled).toBe(true);
    await screen.findByText(/^Second is back on the board/);
    next(state({ mine: [mine[0]!, own(14, "Third")], canUndo: true, picksMade: 14 }));
    expect(screen.queryByText(/is back on the board/)).toBeNull();
  });
});

describe("the team and the latest picks", () => {
  const recent = [own(3, "Mine"), own(4, "Theirs", { isYou: false, kept: false, team: "Team 4" })];
  const names = (label: string) =>
    within(screen.getByRole("region", { name: label }))
      .getAllByRole("listitem")
      .map((li) => li.querySelector(".otp-name")?.textContent);

  it("puts the latest first, and says NFL teams for the person's own", () => {
    render(<PicksSoFar draft={state({ recent, mine: [own(3, "Mine")] })} />);
    expect(names("Latest picks")).toEqual(["TheirsRB Team 4", "MineRB You"]);
    expect(names("Your team")).toEqual(["MineRB ATL"]);
    const own3 = within(screen.getByRole("region", { name: "Your team" }));
    expect(own3.getByTitle("Pick 3 overall").textContent).toBe("1.03");
    expect(own3.getByRole("listitem").classList.contains("otp-me")).toBe(true);
  });

  it("leaves out an empty list, and the latest beside the whole board", () => {
    render(<PicksSoFar draft={state()} />);
    expect(screen.queryAllByRole("region")).toEqual([]);
    cleanup();
    render(<PicksSoFar draft={state({ recent })} latest={false} />);
    expect(screen.queryByRole("region", { name: "Latest picks" })).toBeNull();
  });
});

describe("the whole board", () => {
  const pick = (pickNo: number, round: number, slot: number, extra: object = {}) =>
    ({
      pickNo,
      round,
      roundPick: slot,
      draftSlot: slot,
      auctionAmount: null,
      manager: { draftSlot: slot },
      player: { name: "Bijan Robinson", position: "RB", playerKey: "sleeper:9509" },
      ...extra,
    }) as DraftPick;
  const teams = [1, 2].map((slot) => ({
    slot,
    name: `T${slot}`,
    budgetLeft: null,
    spotsLeft: null,
  }));
  const small = (extra: Partial<PracticeState> = {}) =>
    state({
      teams: 2,
      rounds: 3,
      slot: 2,
      leaguemates: teams,
      clock: { pickNo: 4, round: 2, roundPick: 2, slot: 1, managerId: "m1" },
      ...extra,
    });
  const board = (draft: PracticeState, picks: readonly DraftPick[]) =>
    render(<DraftBoard draft={draft} snapshot={{ picks } as unknown as DraftSnapshot} />);
  const cells = () =>
    screen
      .getAllByRole("row")
      .slice(1)
      .map((r) => within(r).getAllByRole("cell"));

  it("writes each pick with its position and place, and marks only the pick under way", () => {
    board(small(), [
      pick(1, 1, 1),
      pick(2, 1, 2, {
        player: { name: "Someone", position: null, playerKey: "sleeper:1" },
        auctionAmount: 7,
      }),
    ]);
    const [first, second, third] = cells();
    expect(first?.map((c) => c.textContent)).toEqual(["B. RobinsonRB1.01", "Someone?$7"]);
    expect(first?.map((c) => c.dataset.pos)).toEqual(["RB", undefined]);
    expect(first?.map((c) => c.dataset.mine)).toEqual([undefined, ""]);
    expect(second?.map((c) => c.textContent)).toEqual(["On the clock", ""]);
    expect(third?.map((c) => c.textContent)).toEqual(["", ""]);
    expect(screen.getAllByRole("rowheader").map((h) => h.textContent)).toEqual(["1", "2", "3"]);
  });

  it("calls an auction's rows players, with nobody on the clock", () => {
    board(small({ auction: auction() }), []);
    expect(screen.getAllByRole("columnheader")[0]?.textContent).toBe("Player");
    expect(screen.queryByText("On the clock")).toBeNull();
  });

  it("puts a bought player under his buyer, and a stray pick nowhere", () => {
    const bought = pick(1, 1, 1, { manager: { draftSlot: 2 } });
    const unknown = pick(2, 1, 1, { manager: { draftSlot: null } });
    expect(boardRows([bought, unknown], 2, 1, true)).toEqual([[unknown, bought]]);
    expect(boardRows([bought], 2, 1, false)).toEqual([[bought, undefined]]);
    for (const slot of [0, 3])
      expect(boardRows([pick(1, 1, slot)], 2, 1, false)).toEqual([[undefined, undefined]]);
    expect(boardRows([pick(9, 5, 1)], 2, 1, false)).toEqual([[undefined, undefined]]);
  });

  it("scrolls the box to the person's column and the round under way", () => {
    const size = (name: string, value: (el: Element) => number) => {
      const old = Object.getOwnPropertyDescriptor(HTMLElement.prototype, name);
      Object.defineProperty(HTMLElement.prototype, name, {
        configurable: true,
        get(this: HTMLElement) {
          return value(this);
        },
      });
      return () => {
        if (old === undefined)
          delete (HTMLElement.prototype as unknown as Record<string, unknown>)[name];
        else Object.defineProperty(HTMLElement.prototype, name, old);
      };
    };
    const undo = [
      size("offsetLeft", (el) => (el.matches("[data-mine]") ? 500 : 0)),
      size("offsetWidth", () => 100),
      size("offsetTop", (el) =>
        el.matches("tbody tr") ? 40 * ([...el.parentElement!.children].indexOf(el) + 1) : 0,
      ),
      size("clientWidth", () => 300),
      size("clientHeight", () => 60),
    ];
    try {
      const { rerender } = board(small(), []);
      const box = screen.getByRole("region", { name: "Draft board" });
      expect([box.scrollLeft, box.scrollTop]).toEqual([400, 50]);
      const later = { pickNo: 5, round: 3, roundPick: 1, slot: 1, managerId: "m1" };
      box.scrollLeft = 7;
      rerender(<DraftBoard draft={small({ clock: later })} snapshot={null} />);
      expect([box.scrollLeft, box.scrollTop]).toEqual([7, 90]);
    } finally {
      for (const put of undo) put();
    }
  });

  it("keeps a one-word name and a defense whole", () => {
    expect(shortName("Bowers", "TE")).toBe("Bowers");
    expect(shortName("Amon-Ra St. Brown", "WR")).toBe("A. St. Brown");
    expect(shortName("New York Jets", "DEF")).toBe("New York Jets");
  });
});

describe("the auction's box", () => {
  function box(
    more: Partial<AuctionOut> = {},
    props: Partial<Parameters<typeof AuctionBox>[0]> = {},
  ) {
    let answer: (reply: Reply) => void = () => undefined;
    const { api, acts } = server(() => new Promise<Reply>((give) => (answer = give)));
    const onChange = vi.fn();
    const at = (change: Partial<AuctionOut> = {}, extra: typeof props = {}) => (
      <AuctionBox
        api={api}
        draft={inAuction()}
        auction={auction({ ...more, ...change })}
        onChange={onChange}
        advised={null}
        waiting={false}
        {...props}
        {...extra}
      />
    );
    const { rerender } = render(at());
    return {
      acts,
      onChange,
      again: (change: Partial<AuctionOut>, extra: typeof props = {}) => rerender(at(change, extra)),
      api,
      answer: (reply: Reply) =>
        act(async () => {
          answer(reply);
          await new Promise((r) => setTimeout(r, 0));
        }),
    };
  }
  const money = () => document.querySelector(".otp-money")?.textContent;
  const typed = () => screen.getByLabelText<HTMLInputElement>("The most you'll pay");
  const type = (value: string) => fireEvent.input(typed(), { target: { value } });

  it("says the money and the spots, one or many", () => {
    box();
    expect(money()).toBe("$160 of $200 left · 15 spots to fill · most you can bid $146");
    cleanup();
    box({ spotsLeft: 1 });
    expect(money()).toContain("1 spot to fill");
  });

  it("says the last sale and what the person did about it", () => {
    const sale = { name: "Puka Nacua", team: "Team 2", price: 51, yourBid: null };
    const last = () => screen.queryByText(/^Last sale/)?.textContent;
    const { again } = box();
    expect(last()).toBeUndefined();
    const say = (yourBid: number | null) => {
      again({ lastSale: { ...sale, yourBid } });
      return last();
    };
    expect(say(null)).toBe("Last sale: Puka Nacua to Team 2 for $51.");
    expect(say(0)).toBe("Last sale: Puka Nacua to Team 2 for $51. You passed.");
    expect(say(50)).toBe("Last sale: Puka Nacua to Team 2 for $51. You bid $50.");
  });

  it("says who is up and who put him up", () => {
    const { again } = box();
    const up = () => document.querySelector(".otp-up p")?.textContent;
    expect(up()).toBe("Up for bids: Player A RB SF, put up by T1");
    again({ block: { ...block, nflTeam: null, nominator: null } });
    expect(up()).toBe("Up for bids: Player A RB, put up by a team");
    again({ phase: "nominate", block: null });
    expect(up()).toBeUndefined();
  });

  it("sends one bid at a time, empties the box, and passes on what came back", async () => {
    const { acts, onChange, answer } = box();
    expect(button(/^Bid/).textContent).toBe("Bid");
    type("20");
    press("Bid up to $20");
    // They look switched off but keep the keyboard's place.
    const off = [button(/^Bid/), button("Pass")].map((b) => b.getAttribute("aria-disabled"));
    expect(off).toEqual(["true", "true"]);
    fireEvent.submit(screen.getByRole("form", { name: "Up for bids" }));
    expect(acts()).toHaveLength(1);
    const sold = inAuction({}, { picksMade: 3 });
    await answer({ status: 200, body: sold });
    expect(onChange).toHaveBeenCalledWith(sold);
    expect(typed().value).toBe("");
    expect(button("Pass").getAttribute("aria-disabled")).toBe("false");
  });

  it("says a refusal, drops it at the next bid and for a new key", async () => {
    const { answer, again, api, onChange } = box();
    type("20");
    press("Bid up to $20");
    await answer({ status: 409, body: { detail: "He was sold." } });
    expect(screen.getByRole("alert").textContent).toBe("He was sold.");
    press("Pass");
    expect(screen.queryByRole("alert")).toBeNull();
    await answer({ status: 409, body: { detail: "Sold too." } });
    again({}, { api: { ...api, token: "new" } });
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(onChange).not.toHaveBeenCalled();
  });

  it("tells the page about a lost draft, or says so itself when nobody listens", async () => {
    const onGone = vi.fn();
    const one = box({}, { onGone });
    press("Pass");
    await one.answer({ status: 404 });
    expect(onGone).toHaveBeenCalledWith(404);
    expect(screen.queryByRole("alert")).toBeNull();
    cleanup();
    onGone.mockClear();
    const two = box({}, { onGone });
    press("Pass");
    await two.answer({ status: 409, body: { detail: "Sold." } });
    expect(onGone).not.toHaveBeenCalled();
    cleanup();
    const three = box();
    press("Pass");
    await three.answer({ status: 404 });
    expect(screen.getByRole("alert").textContent).toContain("ended");
  });

  it("starts an empty box, with nothing said, for the next player", () => {
    const { again } = box();
    type("999");
    press(/^Bid/);
    expect(screen.getByRole("alert").textContent).toBe(
      "Type a whole number of dollars, at most $146, or pass.",
    );
    again({ block: { ...block, playerId: "a3", name: "Player B" } });
    expect(typed().value).toBe("");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("bids the panel's number only from an empty box, and none when it says let him go", () => {
    box({}, { advised: 30 });
    expect(button(/^Bid/).textContent).toBe("Bid up to $30");
    type("  ");
    expect(button(/^Bid/).textContent).toBe("Bid up to $30");
    type("x");
    expect(button(/^Bid/).textContent).toBe("Bid");
    cleanup();
    box({}, { advised: 0 });
    expect(button(/^Bid/).textContent).toBe("Bid");
  });

  it("sends nothing by Enter while the draft is finished for the person", () => {
    const { acts } = box({}, { waiting: true, advised: 30 });
    fireEvent.submit(screen.getByRole("form", { name: "Up for bids" }));
    expect(acts()).toEqual([]);
  });

  it("is empty when the server says bids are open on nobody", () => {
    box({ block: null });
    expect(screen.queryByRole("form")).toBeNull();
  });

  it("under the advice, bids the panel's number unless the draft is finished for the person", () => {
    const told = { snapshot: null, report: null, noReport: false, bid: 30, top: null };
    const at = (draft: PracticeState, auto: Partial<Auto> = {}) => (
      <Bidding
        api={server().api}
        draft={draft}
        session={session(auto, { told })}
        onChange={() => undefined}
        onGone={() => undefined}
      />
    );
    const { rerender } = render(at(inAuction()));
    expect(button(/^Bid/).textContent).toBe("Bid up to $30");
    rerender(at(inAuction(), { on: true, mode: "finish" }));
    expect(button(/^Bid/).textContent).toBe("Bid");
    expect(button("Pass").disabled).toBe(true);
    rerender(at(inAuction({}, { complete: true })));
    expect(screen.queryByRole("region", { name: "Auction" })).toBeNull();
    rerender(at(state()));
    expect(screen.queryByRole("region", { name: "Auction" })).toBeNull();
  });

  it("makes Pass the button to press when the panel lets him go, until a number is typed", () => {
    const pass = () => document.querySelector(".otp-actions")?.getAttribute("data-pass");
    const { again } = box({}, { advised: 0 });
    expect(pass()).toBe("true");
    type("12");
    expect(pass()).toBe("false");
    type(" ");
    expect(pass()).toBe("true");
    again({}, { advised: 30 });
    expect(pass()).toBe("false");
    again({}, { advised: null });
    expect(pass()).toBe("false");
  });
});

describe("the button for the advised player", () => {
  const up = (options: readonly object[], nominate: readonly object[]) =>
    buildView(auctionState({ options, nominate }), 7, NOW);
  const nominating = inAuction({ phase: "nominate", block: null, maxBid: 100 }, { picksMade: 30 });

  it("never offers less than a dollar", () => {
    const view = up([auctionOption("a1", 0, 1, 0)], []);
    expect(advisedPlayer(view, nominating, 30)?.most).toBe(1);
  });

  it("offers nobody from an empty sheet, or without one", () => {
    const view = up([], []);
    expect(advisedPlayer(view, nominating, 30)).toBeNull();
    const snake = buildView(demoState({ picksMade: 30 }), 7, NOW);
    expect(advisedPlayer(snake, nominating, 30)).toBeNull();
  });

  it("gives focus to the turn line when it goes away under the person's finger, only then", () => {
    const view = buildView(demoState({ picksMade: 30 }), 7, NOW);
    const mine = state({ picksMade: 30 });
    const at = (draft: PracticeState) => (
      <>
        <div id={TURN_ID} tabIndex={-1} />
        <input aria-label="other" />
        <AdvisedButton
          api={server().api}
          draft={draft}
          view={view}
          boardPicks={30}
          busy={false}
          onSend={() => undefined}
        />
      </>
    );
    const theirs = state({ picksMade: 30, yourTurn: false });
    const { rerender } = render(at(mine));
    rerender(at(theirs));
    expect(document.activeElement).toBe(document.body);
    rerender(at(mine));
    press(/^Draft /);
    rerender(at(theirs));
    return waitFor(() => expect(document.activeElement?.id).toBe(TURN_ID)).then(() => {
      rerender(at(mine));
      press(/^Draft /);
      screen.getByLabelText("other").focus();
      rerender(at(theirs));
      return waitFor(() => {
        expect(screen.queryByRole("button")).toBeNull();
        expect(document.activeElement).toBe(screen.getByLabelText("other"));
      });
    });
  });
});

describe("the card over hidden advice", () => {
  it("says so and shows the advice again when asked", () => {
    const onShow = vi.fn();
    render(<Covered onShow={onShow} />);
    expect(screen.getByRole("heading", { name: "Advice is hidden" })).toBeTruthy();
    press("Show the advice");
    expect(onShow).toHaveBeenCalledOnce();
  });
});
