/** The person's word on who makes a team's picks: the request, the state it leaves,
 * how the panel shows it, and the worker passing it on with the token. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  PRESENCE_TIMEOUT_MS,
  presencePath,
  readSaid,
  sayPresence,
  type FetchLike,
  type PresenceDeps,
} from "../src/core/presence";
import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { readToWorker, type ToPage } from "../src/extension/protocol";
import { DraftRelay, type ClientLike, type PagePort } from "../src/extension/relay";
import { Panel } from "../src/ui/Panel";
import { NOW, auctionState, demoState, settle } from "./helpers";

afterEach(cleanup);

const ESPN_FEED = `espn-${"a".repeat(32)}`;
/** Slot 9 of the demo draft is the team the model thinks is on autopick. */
const AUTOPICK_TEAM = "Screen Pass Society";

type Reply = Awaited<ReturnType<FetchLike>>;

function reply(status: number, body: unknown = {}): Reply {
  return { ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) };
}

function deps(fetch: FetchLike, token = "tok"): PresenceDeps {
  return {
    fetch,
    baseUrl: "https://example.test",
    token,
    setTimeout: (callback, ms) => setTimeout(callback, ms),
    clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  };
}

describe("sayPresence", () => {
  it("puts the word to the draft's route, with the token, and reads what now holds", async () => {
    const fetch = vi.fn<FetchLike>(() =>
      Promise.resolve(reply(200, { teams: [{ slot: 9, presence: "autopick" }] })),
    );
    const result = await sayPresence(deps(fetch), "123", 9, "autopick");
    expect(result).toEqual({ ok: true, teams: [{ slot: 9, presence: "autopick" }] });
    const [url, init] = fetch.mock.calls[0]!;
    expect(url).toBe("https://example.test/api/v1/sleeper/drafts/123/presence?slot=9");
    expect(init.method).toBe("PUT");
    expect(init.headers).toEqual({
      "Content-Type": "application/json",
      Authorization: "Bearer tok",
    });
    expect(JSON.parse(init.body)).toEqual({ presence: "autopick" });
  });

  it("sends no Authorization header without a token", async () => {
    const fetch = vi.fn<FetchLike>(() => Promise.resolve(reply(200, { teams: [] })));
    await sayPresence(deps(fetch, ""), "123", 2, "auto");
    expect(fetch.mock.calls[0]![1].headers).toEqual({ "Content-Type": "application/json" });
  });

  it("uses the ESPN route for an ESPN feed", () => {
    expect(presencePath(ESPN_FEED, 3)).toBe(`/api/v1/espn/feeds/${ESPN_FEED}/presence?slot=3`);
    expect(presencePath("42", 12)).toBe("/api/v1/sleeper/drafts/42/presence?slot=12");
  });

  it.each([
    [401, "access key"],
    [404, "aren't following this draft"],
    [429, "busy right now"],
    [503, "(503)"],
  ])("says what a %i means", async (status, words) => {
    const result = await sayPresence(
      deps(() => Promise.resolve(reply(status, { detail: "x" }))),
      "1",
      1,
      "present",
    );
    expect(result.ok).toBe(false);
    expect(!result.ok && result.detail).toContain(words);
  });

  it("says so when the server can't be reached or answers nonsense", async () => {
    const down = await sayPresence(
      deps(() => Promise.reject(new TypeError("x"))),
      "1",
      1,
      "auto",
    );
    expect(down).toEqual({
      ok: false,
      detail: "We can't connect. Check your internet, then try again.",
    });
    const odd = await sayPresence(
      deps(() => Promise.resolve(reply(200, ["no"]))),
      "1",
      1,
      "auto",
    );
    expect(odd).toEqual({
      ok: false,
      detail: "Something went wrong on our side. Reload the page.",
    });
  });

  it("gives up on a server that does not answer", async () => {
    vi.useFakeTimers();
    try {
      const fetch: FetchLike = (_url, init) =>
        new Promise((_resolve, reject) =>
          init.signal.addEventListener("abort", () => reject(new Error("aborted"))),
        );
      const pending = sayPresence(deps(fetch), "1", 1, "auto");
      await vi.advanceTimersByTimeAsync(PRESENCE_TIMEOUT_MS);
      expect(await pending).toEqual({
        ok: false,
        detail: "We can't connect. Check your internet, then try again.",
      });
    } finally {
      vi.useRealTimers();
    }
  });

  it("reads only a well-formed answer", () => {
    expect(readSaid({ teams: [] })).toEqual([]);
    expect(readSaid(null)).toBeNull();
    expect(readSaid({ teams: "x" })).toBeNull();
    expect(readSaid({ teams: [null] })).toBeNull();
    expect(readSaid({ teams: [{ slot: 0, presence: "auto" }] })).toBeNull();
    expect(readSaid({ teams: [{ slot: 1, presence: "away" }] })).toBeNull();
    expect(readSaid({ teams: Array.from({ length: 65 }, () => ({})) })).toBeNull();
  });
});

describe("the word in the state and the view", () => {
  function opponents(state: DraftState) {
    return buildView(state, 7, NOW).opponents;
  }

  it("shows the report's word until the person says something, then the server's answer", () => {
    let state = demoState({ picksMade: 26 });
    expect(opponents(state).canSay).toBe(true);
    expect(opponents(state).rows.every((row) => row.presence === "auto")).toBe(true);
    const nine = opponents(state).rows.find((row) => row.slot === 9)!;
    expect(nine.name).toBe(AUTOPICK_TEAM);

    state = reduce(state, { kind: "saying", slot: 9 });
    expect(opponents(state).rows.find((row) => row.slot === 9)!.saying).toBe(true);
    expect(opponents(state).rows.find((row) => row.slot === 3)!.saying).toBe(false);

    state = reduce(state, { kind: "said", teams: [{ slot: 9, presence: "autopick" }] });
    const rows = opponents(state).rows;
    expect(rows.find((row) => row.slot === 9)).toMatchObject({
      presence: "autopick",
      saying: false,
    });
    expect(rows.filter((row) => row.presence !== "auto")).toHaveLength(1);

    state = reduce(state, { kind: "sayFailed", detail: "nope" });
    expect(opponents(state).sayProblem).toBe("nope");
    state = reduce(state, { kind: "saying", slot: 2 });
    expect(opponents(state).sayProblem).toBeNull();
    expect(reduce(state, { kind: "reset" })).toBe(EMPTY_STATE);
  });

  it("keeps one word on its way at a time, so answers cannot cross", () => {
    let state = reduce(demoState({ picksMade: 26 }), { kind: "saying", slot: 3 });
    // A second press while the first is on its way is not taken.
    expect(reduce(state, { kind: "saying", slot: 5 })).toBe(state);
    state = reduce(state, { kind: "said", teams: [{ slot: 3, presence: "present" }] });
    // A late answer with nothing on its way (an older one) changes nothing.
    const late = reduce(state, { kind: "said", teams: [] });
    expect(late).toBe(state);
    expect(opponents(late).rows.find((row) => row.slot === 3)!.presence).toBe("present");
  });

  it("lets a report for a later board say who picks once the answer is older", () => {
    let state = reduce(demoState({ picksMade: 26 }), { kind: "saying", slot: 9 });
    state = reduce(state, { kind: "said", teams: [{ slot: 9, presence: "autopick" }] });
    const sameBoard = structuredClone(state.report!) as any;
    state = reduce(state, {
      kind: "message",
      message: { type: "availability", report: sameBoard },
    });
    // A report for the board the answer came on may predate it: the answer stands.
    expect(opponents(state).rows.find((row) => row.slot === 9)!.presence).toBe("autopick");

    // Said again from another screen; this page learns it from a report on a later board.
    const live = structuredClone(state.live!) as any;
    live.snapshot.version = state.live!.snapshot.version + 1;
    state = reduce(state, { kind: "message", message: live });
    const later = structuredClone(state.report!) as any;
    later.engineVersion = live.snapshot.version;
    for (const o of later.opponents) o.presence = o.managerId === "m4" ? "present" : "auto";
    state = reduce(state, { kind: "message", message: { type: "availability", report: later } });
    const rows = opponents(state).rows;
    expect(rows.find((row) => row.slot === 4)!.presence).toBe("present");
    expect(rows.find((row) => row.slot === 9)!.presence).toBe("auto");
    expect(state.said).toBeNull();
  });

  it("follows the report's word for a team said about elsewhere", () => {
    const state = demoState({ picksMade: 26 });
    const report = structuredClone(state.report!) as any;
    report.opponents.find((o: { managerId: string }) => o.managerId === "m4").presence = "present";
    const view = opponents({ ...state, report });
    expect(view.rows.find((row) => row.slot === 4)!.presence).toBe("present");
  });

  it("offers no word in an auction or a finished draft", () => {
    expect(opponents(auctionState()).canSay).toBe(false);
    const state = demoState({ picksMade: 26 });
    const live = structuredClone(state.live!) as any;
    live.snapshot.status = "complete";
    expect(opponents({ ...state, live }).canSay).toBe(false);
  });
});

describe("the panel's control", () => {
  function showOpponents(state: DraftState, onSayPresence = vi.fn()) {
    render(
      <Panel
        view={buildView(state, 7, NOW)}
        onChooseSlot={vi.fn()}
        onRetry={vi.fn()}
        onSayPresence={onSayPresence}
        initialTab="opponents"
      />,
    );
    return onSayPresence;
  }

  const whoButton = (team: string) =>
    screen.getByRole("button", { name: new RegExp(`^Who picks for ${team}:`) });
  const openSwitch = (team: string) => {
    fireEvent.click(whoButton(team));
    return screen.getByRole("radiogroup", { name: `Who picks for ${team}` });
  };

  it("has three choices per team, one pressed, and passes on a new one", () => {
    const say = showOpponents(demoState({ picksMade: 26 }));
    expect(screen.queryAllByRole("radiogroup")).toHaveLength(0);
    expect(screen.getAllByRole("button", { name: /^Who picks for / })).toHaveLength(11);
    // The model's guess is the button's word while the person has said nothing.
    expect(whoButton(AUTOPICK_TEAM).textContent).toContain("Likely autopick");
    const group = openSwitch(AUTOPICK_TEAM);
    const choices = within(group).getAllByRole("radio");
    expect(choices.map((c) => c.textContent)).toEqual(["Auto", "On autopick", "Here"]);
    expect(choices.map((c) => c.getAttribute("aria-checked"))).toEqual(["true", "false", "false"]);
    fireEvent.click(within(group).getByRole("radio", { name: "On autopick" }));
    expect(say).toHaveBeenCalledWith(9, "autopick");
  });

  it("is one Tab stop, and the arrow keys move and choose", () => {
    const say = showOpponents(demoState({ picksMade: 26 }));
    const group = openSwitch(AUTOPICK_TEAM);
    const choices = within(group).getAllByRole("radio");
    expect(choices.map((c) => c.getAttribute("tabindex"))).toEqual(["0", "-1", "-1"]);
    choices[0]!.focus();
    fireEvent.keyDown(choices[0]!, { key: "ArrowRight" });
    expect(say).toHaveBeenLastCalledWith(9, "autopick");
    expect(document.activeElement).toBe(choices[1]);
    // The view still holds "Auto" (the answer has not come), so the keys count from it.
    fireEvent.keyDown(choices[1]!, { key: "ArrowLeft" }); // wraps round to the last
    expect(say).toHaveBeenLastCalledWith(9, "present");
    expect(document.activeElement).toBe(choices[2]);
    fireEvent.keyDown(choices[2]!, { key: "ArrowDown" });
    expect(say).toHaveBeenLastCalledWith(9, "autopick");
    fireEvent.keyDown(choices[0]!, { key: "a" });
    expect(say).toHaveBeenCalledTimes(3);
  });

  it("keeps focus and ignores the keys while a word is on its way", () => {
    const say = showOpponents(reduce(demoState({ picksMade: 26 }), { kind: "saying", slot: 9 }));
    const group = openSwitch(AUTOPICK_TEAM);
    const choices = within(group).getAllByRole("radio");
    choices[0]!.focus();
    expect(choices.every((c) => c.getAttribute("aria-disabled") === "true")).toBe(true);
    expect(choices.some((c) => (c as HTMLButtonElement).disabled)).toBe(false);
    fireEvent.keyDown(choices[0]!, { key: "ArrowRight" });
    fireEvent.click(choices[2]!);
    expect(say).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(choices[0]);
  });

  it("shows the word said, waits while it is on its way, and says why one failed", () => {
    let state = reduce(demoState({ picksMade: 26 }), { kind: "saying", slot: 9 });
    state = reduce(state, { kind: "said", teams: [{ slot: 9, presence: "autopick" }] });
    state = reduce(state, { kind: "saying", slot: 3 });
    showOpponents(state);
    // Said by the person: the model's guess gives way.
    expect(whoButton(AUTOPICK_TEAM).textContent).toContain("On autopick");
    expect(screen.queryByText("Likely autopick")).toBeNull();
    const nine = openSwitch(AUTOPICK_TEAM);
    expect(
      within(nine).getByRole("radio", { name: "On autopick" }).getAttribute("aria-checked"),
    ).toBe("true");
    // Every team waits, not only the one pressed: one word at a time.
    expect(
      within(nine)
        .getAllByRole("radio")
        .every((b) => b.getAttribute("aria-disabled") === "true"),
    ).toBe(true);
    cleanup();
    showOpponents(
      reduce(state, {
        kind: "sayFailed",
        detail: "We can't connect. Check your internet, then try again.",
      }),
    );
    expect(screen.getByRole("alert").textContent).toBe(
      "We can't connect. Check your internet, then try again.",
    );
  });

  it("opens one row at a time, and the button closes it", () => {
    showOpponents(demoState({ picksMade: 26 }));
    openSwitch(AUTOPICK_TEAM);
    const other = screen
      .getAllByRole("button", { name: /^Who picks for / })
      .find((button) => button !== whoButton(AUTOPICK_TEAM))!;
    fireEvent.click(other);
    expect(screen.getAllByRole("radiogroup")).toHaveLength(1);
    expect(whoButton(AUTOPICK_TEAM).getAttribute("aria-expanded")).toBe("false");
    expect(other.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(other);
    expect(screen.queryAllByRole("radiogroup")).toHaveLength(0);
  });

  it("closes once the answer is in, with focus back on the button, and not before", () => {
    let state = demoState({ picksMade: 26 });
    const panel = () => (
      <Panel
        view={buildView(state, 7, NOW)}
        onChooseSlot={vi.fn()}
        onRetry={vi.fn()}
        onSayPresence={vi.fn()}
        initialTab="opponents"
      />
    );
    const { rerender } = render(panel());
    const here = within(openSwitch(AUTOPICK_TEAM)).getByRole("radio", { name: "Here" });
    here.focus();
    fireEvent.click(here);
    state = reduce(state, { kind: "saying", slot: 9 });
    rerender(panel());
    // A new pick redraws the list: the same team's row stays open.
    state = reduce(demoState({ picksMade: 27 }), { kind: "saying", slot: 9 });
    rerender(panel());
    expect(screen.getAllByRole("radiogroup")).toHaveLength(1);
    state = reduce(state, { kind: "said", teams: [{ slot: 9, presence: "present" }] });
    rerender(panel());
    expect(screen.queryAllByRole("radiogroup")).toHaveLength(0);
    expect(whoButton(AUTOPICK_TEAM).textContent).toContain("Here");
  });

  it("stays open, saying why, when the word did not arrive", () => {
    let state = demoState({ picksMade: 26 });
    const panel = () => (
      <Panel
        view={buildView(state, 7, NOW)}
        onChooseSlot={vi.fn()}
        onRetry={vi.fn()}
        onSayPresence={vi.fn()}
        initialTab="opponents"
      />
    );
    const { rerender } = render(panel());
    fireEvent.click(within(openSwitch(AUTOPICK_TEAM)).getByRole("radio", { name: "Here" }));
    state = reduce(state, { kind: "saying", slot: 9 });
    rerender(panel());
    state = reduce(state, { kind: "sayFailed", detail: "We can't connect." });
    rerender(panel());
    const card = screen.getByRole("article", { name: AUTOPICK_TEAM });
    expect(within(card).getByRole("radiogroup")).toBeTruthy();
    expect(within(card).getByRole("alert").textContent).toBe("We can't connect.");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("closes on a tap of the word already chosen, saying nothing", () => {
    const say = showOpponents(demoState({ picksMade: 26 }));
    fireEvent.click(within(openSwitch(AUTOPICK_TEAM)).getByRole("radio", { name: "Auto" }));
    expect(say).not.toHaveBeenCalled();
    expect(screen.queryAllByRole("radiogroup")).toHaveLength(0);
    expect(document.activeElement).toBe(whoButton(AUTOPICK_TEAM));
  });

  it("has no control without a handler or in an auction", () => {
    render(
      <Panel
        view={buildView(demoState({ picksMade: 26 }), 7, NOW)}
        onChooseSlot={vi.fn()}
        onRetry={vi.fn()}
        initialTab="opponents"
      />,
    );
    expect(screen.queryAllByRole("button", { name: /^Who picks for / })).toHaveLength(0);
    // With no button, the guess is still a plain label.
    expect(screen.getByText("Likely autopick")).toBeTruthy();
    cleanup();
    showOpponents(auctionState());
    expect(screen.queryAllByRole("button", { name: /^Who picks for / })).toHaveLength(0);
  });
});

describe("the worker's part", () => {
  class Page implements PagePort {
    readonly got: ToPage[] = [];
    postMessage(message: ToPage): void {
      this.got.push(message);
    }
    disconnect(): void {}
  }

  const client = (): ClientLike => ({
    start: () => undefined,
    retry: () => undefined,
    stop: () => undefined,
    pickSeen: () => true,
    online: () => undefined,
    offline: () => undefined,
  });

  function relay(fetch: FetchLike | undefined, serverUrl = "https://example.test") {
    return new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl, token: "secret" }),
      openSettings: vi.fn(),
      createClient: client,
      ...(fetch === undefined ? {} : { fetch }),
    });
  }

  it("checks what a page sends", () => {
    expect(readToWorker({ kind: "presence", slot: 3, presence: "present" })).toEqual({
      kind: "presence",
      slot: 3,
      presence: "present",
    });
    expect(readToWorker({ kind: "presence", slot: 0, presence: "present" })).toBeNull();
    expect(readToWorker({ kind: "presence", slot: 2.5, presence: "present" })).toBeNull();
    expect(readToWorker({ kind: "presence", slot: 3, presence: "gone" })).toBeNull();
  });

  it("sends the word for the draft the page watches, with the token, and answers the page", async () => {
    const fetch = vi.fn<FetchLike>(() =>
      Promise.resolve(reply(200, { teams: [{ slot: 9, presence: "autopick" }] })),
    );
    const worker = relay(fetch);
    const page = new Page();
    worker.connected(page);
    worker.received(page, { kind: "watch", draftId: ESPN_FEED, slot: 7 });
    await settle();
    worker.received(page, { kind: "presence", slot: 9, presence: "autopick" });
    await settle();
    const [url, init] = fetch.mock.calls[0]!;
    expect(url).toBe(`https://example.test/api/v1/espn/feeds/${ESPN_FEED}/presence?slot=9`);
    expect(init.headers.Authorization).toBe("Bearer secret");
    expect(page.got.at(-1)).toEqual({
      kind: "presence",
      result: { ok: true, teams: [{ slot: 9, presence: "autopick" }] },
    });
  });

  it("refuses the word before a draft is watched, without a server, or without fetch", async () => {
    for (const [worker, watch] of [
      [relay(vi.fn<FetchLike>()), false],
      [relay(vi.fn<FetchLike>(), ""), true],
      [relay(undefined), true],
    ] as const) {
      const page = new Page();
      worker.connected(page);
      if (watch) worker.received(page, { kind: "watch", draftId: "123", slot: 7 });
      await settle();
      worker.received(page, { kind: "presence", slot: 9, presence: "present" });
      await settle();
      const last = page.got.at(-1);
      expect(last?.kind).toBe("presence");
      expect(last?.kind === "presence" && last.result.ok).toBe(false);
    }
  });

  it("drops an answer about a team the page has since left", async () => {
    let answer: (value: Reply) => void = () => undefined;
    const fetch: FetchLike = () => new Promise((resolve) => (answer = resolve));
    const worker = relay(fetch);
    const page = new Page();
    worker.connected(page);
    worker.received(page, { kind: "watch", draftId: "123", slot: 7 });
    await settle();
    worker.received(page, { kind: "presence", slot: 9, presence: "present" });
    await settle();
    worker.received(page, { kind: "watch", draftId: "123", slot: 4 });
    await settle();
    answer(reply(200, { teams: [] }));
    await settle();
    expect(page.got.some((message) => message.kind === "presence")).toBe(false);
  });
});
