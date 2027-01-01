/** The practice page around the board: the draft it comes back to, the live channel it opens,
 * and what the browser remembers when one draft ends and the next begins. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import type { PlayerTag } from "../src/core/tags";
import type { TextStore } from "../src/dashboard/remembered";
import { DEFAULT_SETTINGS, type PracticeSettings, type PracticeState } from "../src/practice/load";
import { lastAlone, loadLast, PAST_KEY, saveLast, freshLast } from "../src/practice/past-list";
import { PracticeApp, type PracticeAppProps } from "../src/practice/PracticeApp";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { loadReady } from "../src/site/ready";

const id = (n: number): string => `practice-${n.toString(16).padStart(32, "0")}`;
const KEY = "ontheclock.practice.v1";
const HAND_KEY = "ontheclock.practice.hand.v1";
const PLAYERS = [
  { playerId: "9509", name: "Ja'Marr Chase", position: "WR", nflTeam: "CIN", adp: 2.1 },
];

type Store = TextStore & { data: Record<string, string> };
function memory(start: Record<string, string> = {}): Store {
  const data = { ...start };
  return { data, getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) };
}

function state(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: id(1),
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
const done = (extra: Partial<PracticeState> = {}) =>
  state({ complete: true, clock: null, yourTurn: false, picksMade: 120, ...extra });
const byHand = (n: number, entered: readonly string[], extra: Partial<PracticeState> = {}) =>
  state({ draftId: id(n), byHand: true, entered, picksMade: entered.length, ...extra });

type Reply = { status: number; body?: unknown };
interface Sent {
  readonly path: string;
  readonly method: string;
  readonly key: string | undefined;
  readonly body: Record<string, unknown> | null;
}

class Channel {
  readonly start = vi.fn();
  readonly stop = vi.fn();
  readonly retry = vi.fn();
  constructor(readonly options: ChannelOptions) {}
  status = (status: Parameters<ChannelOptions["onStatus"]>[0]): void =>
    void act(() => this.options.onStatus(status));
}

/** The page on a server where `reply` answers; undefined means the usual answer. */
function open(
  reply: (sent: Sent) => Reply | Promise<Reply> | undefined,
  store: Store = memory(),
  props: Partial<PracticeAppProps> = {},
) {
  const sent: Sent[] = [];
  const channels: Channel[] = [];
  const usual = (one: Sent): Reply => {
    if (one.path.endsWith("/players")) return { status: 200, body: { players: PLAYERS } };
    if (one.method === "DELETE") return { status: 204 };
    return { status: 200, body: state() };
  };
  const view = render(
    <PracticeApp
      serverUrl="https://otc.example"
      storage={store}
      fetch={async (url, init) => {
        const one: Sent = {
          path: new URL(url).pathname.replace("/api/v1/practice", ""),
          method: init.method ?? "GET",
          key: init.headers.Authorization,
          body: init.body === undefined ? null : (JSON.parse(init.body) as Record<string, unknown>),
        };
        sent.push(one);
        const got = (await reply(one)) ?? usual(one);
        return { status: got.status, json: () => Promise.resolve(got.body ?? {}) };
      }}
      createClient={(options) => {
        const channel = new Channel(options);
        channels.push(channel);
        return channel;
      }}
      {...props}
    />,
  );
  return {
    ...view,
    store,
    sent,
    channels,
    posts: () => sent.filter((s) => s.method === "POST"),
    last: () => channels.at(-1)!,
  };
}

const press = async (name: string | RegExp): Promise<void> => {
  fireEvent.click(await screen.findByRole("button", { name }));
};
const START = "Start the practice draft";
const onTheClock = () => screen.findByText("You're on the clock.");
const useKey = async (key: string): Promise<void> => {
  fireEvent.input(await screen.findByLabelText("Access key"), { target: { value: key } });
  await press("Use this key");
};

let scrolled = vi.fn();
beforeEach(() => {
  scrolled = vi.fn();
  window.scrollTo = scrolled;
  vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("the live channel of a practice draft", () => {
  it("is opened once for the draft, with the key, the spot and all the panel shows", async () => {
    const store = memory({
      [KEY]: id(1),
      "ontheclock.dashboard.v1": '{"token":"otc_key_0123456789"}',
    });
    const { channels, last, unmount } = open(() => undefined, store);
    await onTheClock();
    await waitFor(() => expect(channels).toHaveLength(1));
    expect(last().options).toMatchObject({ baseUrl: "https://otc.example", draftId: id(1) });
    expect(last().options.hello).toEqual({
      token: "otc_key_0123456789",
      slot: 3,
      top: 150,
      advice: true,
      adviceTop: 40,
      report: true,
    });
    expect(last().start).toHaveBeenCalledOnce();
    await press("Draft Ja'Marr Chase");
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(channels).toHaveLength(1);
    expect(last().stop).not.toHaveBeenCalled();
    unmount();
    await waitFor(() => expect(last().stop).toHaveBeenCalledOnce());
  });

  it("is tried again from the panel's own button", async () => {
    const { last, channels } = open(() => undefined, memory({ [KEY]: id(1) }));
    await onTheClock();
    await waitFor(() => expect(channels).toHaveLength(1));
    last().status({ phase: "stopped", reason: "unauthorized", detail: "" });
    await press(/try again|retry/i);
    expect(last().retry).toHaveBeenCalledOnce();
    expect(screen.queryByText("This practice draft has ended")).toBeNull();
  });

  it("losing a finished draft leaves it on the page", async () => {
    const { last, channels } = open(
      () => ({ status: 200, body: done() }),
      memory({ [KEY]: id(1) }),
    );
    await screen.findByRole("heading", { name: "Draft complete" });
    await waitFor(() => expect(channels).toHaveLength(1));
    last().status({ phase: "stopped", reason: "notFound", detail: "" });
    expect(screen.queryByText("This practice draft has ended")).toBeNull();
    await screen.findAllByText(/Draft over/);
    expect(screen.queryByText("This practice draft has ended")).toBeNull();
  });

  it("reads the person's tags with the page's key", async () => {
    const loadTags = vi.fn(() => Promise.resolve<readonly PlayerTag[]>([]));
    open(() => undefined, memory({ [KEY]: id(1) }), { loadTags });
    await onTheClock();
    await waitFor(() => expect(loadTags).toHaveBeenCalledWith(""));
  });
});

describe("coming back to a draft", () => {
  it("says it is looking, and shows no form meanwhile", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    open(() => new Promise<Reply>((give) => (answer = give)), memory({ [KEY]: id(1) }));
    expect(screen.getByText("Finding your practice draft…")).toBeTruthy();
    expect(screen.queryByRole("button", { name: START })).toBeNull();
    await act(() => answer({ status: 200, body: state() }));
    await onTheClock();
  });

  it("keeps a by-hand draft that can't be read, and offers no second one", async () => {
    let down = true;
    const store = memory({
      [KEY]: id(4),
      [HAND_KEY]: JSON.stringify({ draftId: id(4), settings: {}, entered: ["1"] }),
    });
    const { sent } = open(
      () => (down ? { status: 500 } : { status: 200, body: byHand(4, ["1"]) }),
      store,
    );
    await screen.findByRole("button", { name: "Try again" });
    expect(screen.queryByRole("button", { name: /^Start again from your/ })).toBeNull();
    expect(store.data[KEY]).toBe(id(4));
    down = false;
    await press("Try again");
    await screen.findByRole("region", { name: "Enter the picks" });
    expect(sent.filter((s) => s.path === `/${id(4)}`)).toHaveLength(2);
  });

  it("looks again with a new key, but not while a draft is on the page", async () => {
    let refuse = false;
    const { sent } = open(
      (s) => (refuse && s.method === "POST" ? { status: 401 } : undefined),
      memory({ [KEY]: id(1) }),
    );
    refuse = true;
    await press("Draft Ja'Marr Chase");
    await useKey("otc_new_0123456789");
    await waitFor(() => expect(screen.queryByLabelText("Access key")).toBeNull());
    expect(sent.filter((s) => s.path === `/${id(1)}`)).toHaveLength(1);
    // The next request has the new key.
    refuse = false;
    await press("Draft Ja'Marr Chase");
    await waitFor(() =>
      expect(sent.filter((s) => s.path.endsWith("/pick")).at(-1)?.key).toBe(
        "Bearer otc_new_0123456789",
      ),
    );
  });
});

describe("what the browser remembers of the draft on the page", () => {
  it("has the settings it was started with, and 'alone' carries over", async () => {
    const store = memory();
    saveSetup(store, { ...DEFAULT_SETUP, teams: 10 });
    saveLast(store, { ...freshLast(id(9), null, true), helped: 4 });
    open(() => undefined, store);
    await press(START);
    await onTheClock();
    expect(store.data[KEY]).toBe(id(1));
    expect(loadLast(store, id(1))).toMatchObject({
      helped: 0,
      alone: true,
      settings: { teams: 10 },
    });
  });

  it("forgets the draft at New draft, and keeps how the person drafts", async () => {
    const store = memory({ [KEY]: id(1) });
    saveLast(store, freshLast(id(1), DEFAULT_SETTINGS, true));
    open(() => undefined, store);
    await press("New draft");
    await screen.findByRole("button", { name: START });
    expect(store.data[KEY]).toBe("");
    expect(lastAlone(store)).toBe(true);
  });

  it("counts a finished draft for the league it was started for, not for typed settings", async () => {
    for (const source of [{ kind: "sleeper", id: "123456789" }, { kind: "typed" }] as const) {
      const store = memory();
      saveSetup(store, { ...DEFAULT_SETUP, source });
      open((s) => {
        if (s.path.startsWith("/leagues/"))
          return { status: 200, body: { teams: [{ teamId: "4", name: "Mine" }] } };
        if (s.path.endsWith("/pick")) return { status: 200, body: done() };
        return undefined;
      }, store);
      if (source.kind === "sleeper")
        fireEvent.change(await screen.findByLabelText("Which team is yours?"), {
          target: { value: "4" },
        });
      await press(START);
      await onTheClock();
      await press("Draft Ja'Marr Chase");
      await screen.findByRole("heading", { name: "Draft complete" });
      const league = source.kind === "sleeper" ? ["sleeper:123456789"] : [];
      await waitFor(() => expect(Object.keys(loadReady(store).practiced)).toEqual(league));
      expect(loadReady(store).practicing).toEqual({});
      cleanup();
    }
  });

  it("clears the finished drafts from the page and the browser", async () => {
    const store = memory({
      [PAST_KEY]: JSON.stringify([
        {
          draftId: id(7),
          at: 1,
          kind: "k",
          label: "8 teams",
          teams: 8,
          auction: false,
          slot: 2,
          grade: "B",
          rank: 2,
          playoffs: 0.5,
          helped: 0,
          choices: [],
          team: [],
        },
      ]),
    });
    open(() => undefined, store);
    await screen.findByRole("heading", { name: "Your practice drafts" });
    await press("Clear the list");
    await press("Yes, clear them");
    expect(screen.queryByRole("heading", { name: "Your practice drafts" })).toBeNull();
    expect(store.data[PAST_KEY]).toBe("[]");
  });
});

describe("the next draft", () => {
  it("from the end card, replaces the finished one and is what the browser remembers", async () => {
    const store = memory({ [KEY]: id(1) });
    saveLast(store, freshLast(id(1), { ...DEFAULT_SETTINGS, teams: 8, slot: 2 }));
    const { posts } = open(
      (s) =>
        s.method === "POST"
          ? { status: 201, body: state({ draftId: id(2) }) }
          : s.path === `/${id(1)}`
            ? { status: 200, body: done() }
            : undefined,
      store,
    );
    await press("Draft again");
    await onTheClock();
    expect(posts()[0]?.body).toMatchObject({ teams: 8, slot: 2 });
    expect(store.data[KEY]).toBe(id(2));
    expect(loadLast(store, id(2))?.settings).toMatchObject({ teams: 8, slot: 2 });
    await waitFor(() => expect(scrolled).toHaveBeenCalledTimes(2));
    expect(scrolled).toHaveBeenLastCalledWith(0, 0);
  });

  it("has no end card for a draft entered by hand", async () => {
    open(
      () => ({ status: 200, body: byHand(4, ["1"], { complete: true }) }),
      memory({ [KEY]: id(4) }),
    );
    await screen.findByText(/picks are in\./);
    expect(screen.queryByRole("heading", { name: "Draft complete" })).toBeNull();
  });
});

describe("a draft that ended on the server", () => {
  const ended = (more: (s: Sent) => Reply | Promise<Reply> | undefined, store = memory()) =>
    open((s) => (s.path.endsWith("/pick") ? { status: 404 } : more(s)), store);

  it("holds its button while the new one starts, and clears an old refusal", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    let first = true;
    ended((s) => {
      if (s.method !== "POST" || s.path !== "") return undefined;
      if (first) {
        first = false;
        return undefined;
      }
      return new Promise<Reply>((give) => (answer = give));
    });
    await press(START);
    await press("Draft Ja'Marr Chase");
    await press("Start a new one");
    const busy = await screen.findByRole<HTMLButtonElement>("button", {
      name: "The other teams are drafting…",
    });
    expect(busy.disabled).toBe(true);
    await act(() => answer({ status: 429, body: { detail: "Wait a minute." } }));
    await screen.findByText("Wait a minute.");
    expect(screen.queryByRole("group", { name: "End your by-hand drafts" })).toBeNull();
    await press("Start a new one");
    expect(screen.queryByText("Wait a minute.")).toBeNull();
    await act(() => answer({ status: 201, body: state({ draftId: id(2) }) }));
    await onTheClock();
  });

  it("has only the card: no form, no list of past drafts", async () => {
    ended(() => undefined);
    await press(START);
    await press("Draft Ja'Marr Chase");
    await screen.findByText("This practice draft has ended");
    expect(screen.queryByRole("button", { name: START })).toBeNull();
    expect(screen.queryByRole("button", { name: "Change the settings" })).toBeNull();
    expect(screen.queryByText(/Draft against teams that pick/)).toBeNull();
  });

  it("starts again with nothing but the settings of that very draft", async () => {
    const store = memory({ [KEY]: id(1) });
    saveLast(store, freshLast(id(8), { ...DEFAULT_SETTINGS, teams: 14 }));
    store.data[HAND_KEY] = JSON.stringify({ draftId: id(4), settings: {}, entered: [] });
    const { posts } = ended(() => undefined, store);
    await press("Draft Ja'Marr Chase");
    await press("Start a new one");
    await screen.findByRole("button", { name: START });
    expect(posts().filter((s) => s.path === "")).toEqual([]);
  });

  it("keeps by-hand drafts when told to, on the ended card too", async () => {
    let starts = 0;
    const { sent } = ended((s) =>
      s.method === "POST" && starts++ > 0
        ? { status: 409, body: { detail: "By hand is open." } }
        : undefined,
    );
    await press(START);
    await press("Draft Ja'Marr Chase");
    await press("Start a new one");
    await screen.findByRole("group", { name: "End your by-hand drafts" });
    await press("Keep them");
    expect(screen.queryByRole("group", { name: "End your by-hand drafts" })).toBeNull();
    expect(sent.some((s) => s.method === "DELETE")).toBe(false);
  });
});

describe("a by-hand draft and the browser's copy of it", () => {
  const settings: PracticeSettings = { ...DEFAULT_SETTINGS, slot: 3, mode: "byHand" };
  const copy = (n: number, entered: readonly string[], extra: object = {}) =>
    JSON.stringify({ draftId: id(n), settings, entered, ...extra });
  const kept = (store: Store) =>
    JSON.parse(store.data[HAND_KEY] || "null") as { draftId: string; entered: string[] } | null;

  it("follows every pick, and says when the last one is in", async () => {
    const store = memory({ [KEY]: id(4), [HAND_KEY]: copy(4, ["1"]) });
    open(
      (s) =>
        s.path.endsWith("/pick")
          ? { status: 200, body: byHand(4, ["1", "9509"], { complete: true }) }
          : s.path === `/${id(4)}`
            ? { status: 200, body: byHand(4, ["1"]) }
            : undefined,
      store,
    );
    await press("Take Ja'Marr Chase");
    await screen.findByText(/picks are in\./);
    await waitFor(() =>
      expect(kept(store)).toMatchObject({ draftId: id(4), entered: ["1", "9509"], complete: true }),
    );
  });

  it("is offered again after a finished one only when there is something to go on from", async () => {
    for (const [entered, extra, offered] of [
      [["1"], {}, true],
      [["1"], { complete: true }, false],
      [[], {}, false],
    ] as const) {
      open(() => undefined, memory({ [HAND_KEY]: copy(4, entered, extra) }));
      await screen.findByRole("button", { name: START });
      expect(screen.queryByRole("button", { name: /^Start again from your/ }) !== null).toBe(
        offered,
      );
      cleanup();
    }
  });

  it("is offered again, with its picks, when the server lets the draft go mid-draft", async () => {
    // A copy of another draft is not this one: the page then keeps the board it has.
    for (const [copied, offered] of [
      [4, true],
      [9, false],
    ] as const) {
      const store = memory({ [KEY]: id(4), [HAND_KEY]: copy(copied, ["1"]) });
      open(
        (s) =>
          s.path.endsWith("/pick")
            ? { status: 404, body: { detail: "No such draft." } }
            : s.path === `/${id(4)}`
              ? { status: 200, body: byHand(4, ["1"]) }
              : undefined,
        store,
      );
      await press("Take Ja'Marr Chase");
      await act(() => new Promise((r) => setTimeout(r, 60)));
      const again = screen.queryByRole("button", { name: "Start again from your 1 pick" });
      expect(again !== null).toBe(offered);
      expect(screen.queryByRole("region", { name: "Enter the picks" }) === null).toBe(offered);
      expect(kept(store)).toMatchObject({ draftId: id(copied), entered: ["1"] });
      cleanup();
    }
  });

  it("is dropped from the page and the browser when the person says so", async () => {
    const store = memory({ [HAND_KEY]: copy(4, ["1"]) });
    open(() => undefined, store);
    await press("Drop these picks");
    await press("Yes, drop them");
    expect(screen.queryByRole("button", { name: /^Start again from your/ })).toBeNull();
    expect(kept(store)).toBeNull();
    expect(screen.getByRole("button", { name: START })).toBeTruthy();
  });

  it("starts again once: a new id, the old draft ended, nothing ended when the id is the same", async () => {
    for (const [answered, deletes] of [
      [5, [`/${id(4)}`]],
      [4, []],
    ] as const) {
      const store = memory({ [HAND_KEY]: copy(4, ["1"]) });
      const { sent } = open(
        (s) => (s.method === "POST" ? { status: 201, body: byHand(answered, ["1"]) } : undefined),
        store,
      );
      await press("Start again from your 1 pick");
      await screen.findByRole("region", { name: "Enter the picks" });
      await act(() => new Promise((r) => setTimeout(r, 10)));
      await waitFor(() =>
        expect(sent.filter((s) => s.method === "DELETE").map((s) => s.path)).toEqual(deletes),
      );
      await waitFor(() =>
        expect(kept(store)).toMatchObject({ draftId: id(answered), entered: ["1"] }),
      );
      expect(store.data[KEY]).toBe(id(answered));
      cleanup();
    }
  });

  it("says why it could not start again, and clears that at the next try", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    open(
      (s) => (s.method === "POST" ? new Promise<Reply>((give) => (answer = give)) : undefined),
      memory({ [HAND_KEY]: copy(4, ["1"]) }),
    );
    await press("Start again from your 1 pick");
    await act(() => answer({ status: 429, body: { detail: "Wait a minute." } }));
    await screen.findByText("Wait a minute.");
    await press("Start again from your 1 pick");
    await waitFor(() => expect(screen.queryByText("Wait a minute.")).toBeNull());
  });
});

describe("a link that brings a draft along", () => {
  const FEED = `espn-${"a".repeat(32)}`;
  const search = `?from=${FEED}&slot=3`;

  it("says so while it is carried over, then tells the page once", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    const onCarried = vi.fn();
    const { posts } = open(
      (s) => (s.path === "/from-draft" ? new Promise<Reply>((give) => (answer = give)) : undefined),
      memory(),
      { search, onCarried },
    );
    expect(screen.getByText("Carrying over the board…")).toBeTruthy();
    expect(onCarried).not.toHaveBeenCalled();
    await act(() => answer({ status: 201, body: byHand(4, ["1"]) }));
    await screen.findByRole("region", { name: "Enter the picks" });
    expect(onCarried).toHaveBeenCalledOnce();
    expect(posts()).toHaveLength(1);
  });

  it("clears the reason of a failed try while it tries again", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    const { posts } = open(
      (s) => (s.path === "/from-draft" ? new Promise<Reply>((give) => (answer = give)) : undefined),
      memory(),
      { search },
    );
    await waitFor(() => expect(posts()).toHaveLength(1));
    await act(() => answer({ status: 409, body: { detail: "No room." } }));
    await screen.findByText("No room.");
    await press("Try again");
    await waitFor(() => expect(posts()).toHaveLength(2));
    await screen.findByText("Carrying over the board…");
    expect(screen.queryByText("No room.")).toBeNull();
    await act(() => answer({ status: 201, body: byHand(4, ["1"]) }));
    await screen.findByRole("region", { name: "Enter the picks" });
  });
});

describe("the advice hidden", () => {
  it("covers the panel without closing its channel, and gives focus back when shown", async () => {
    const { channels, container } = open(() => undefined, memory({ [KEY]: id(1) }));
    await press("Hide advice");
    const panel = container.querySelector<HTMLElement>(".otp-advice")!;
    expect(panel.hidden).toBe(true);
    expect(container.querySelector(".otp-draft")?.hasAttribute("data-alone")).toBe(true);
    await press("Show the advice");
    expect(panel.hidden).toBe(false);
    expect(container.querySelector(".otp-draft")?.hasAttribute("data-alone")).toBe(false);
    expect(document.activeElement?.id).toBe("otp-turn");
    expect(channels).toHaveLength(1);
    expect(channels[0]?.stop).not.toHaveBeenCalled();
  });
});
