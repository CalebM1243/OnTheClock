/** Entering picks by hand, the moments in between: a lookup that fails for a while, an answer
 * that comes late, an Undo that is refused, and the words that name what is about to happen. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { useState } from "preact/hooks";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useSender } from "../src/practice/Board";
import { HandBoard, pickLine } from "../src/practice/Hand";
import { RestartOffer } from "../src/practice/hand-copy";
import {
  DEFAULT_SETTINGS,
  type Client,
  type PracticePlayer,
  type PracticeState,
} from "../src/practice/load";

const ID = `practice-${"cd34".repeat(8)}`;
const man = (playerId: string, name: string, nflTeam: string | null = "CIN"): PracticePlayer => ({
  playerId,
  name,
  position: "WR",
  nflTeam,
  adp: 2,
});
const CHASE = man("9509", "Ja'Marr Chase");
const EVERYONE = [CHASE, man("4866", "Saquon Barkley", null)];

function state(picksMade = 0, extra: Partial<PracticeState> = {}): PracticeState {
  const pickNo = picksMade + 1;
  return {
    draftId: ID,
    slot: 7,
    managerId: "m7",
    teams: 12,
    rounds: 15,
    picksMade,
    totalPicks: 180,
    complete: false,
    yourTurn: false,
    clock: { pickNo, round: 1, roundPick: pickNo, slot: pickNo, managerId: `m${pickNo}` },
    clockTeam: `Team ${pickNo}`,
    recent: [],
    mine: [],
    leaguemates: [],
    notes: [],
    auction: null,
    byHand: true,
    entered: Array.from({ length: picksMade }, (_, i) => `${i + 1}`),
    canUndo: picksMade > 0,
    ...extra,
  };
}

type Reply = { status: number; body?: unknown };
interface Sent {
  readonly path: string;
  readonly method: string;
  readonly q: string;
  readonly body: unknown;
}

const found = (q: string): Reply => ({
  status: 200,
  body: { players: EVERYONE.filter((p) => p.name.toLowerCase().includes(q)) },
});

function open(
  reply: (sent: Sent) => Reply | Promise<Reply> | undefined,
  start = state(),
): { sent: Sent[]; onNew: () => void; onGone: (status: number) => void } {
  const sent: Sent[] = [];
  const api: Client = {
    baseUrl: "https://otc.example",
    token: "k",
    fetch: async (url, init) => {
      const { pathname, searchParams } = new URL(url);
      const one: Sent = {
        path: pathname.split("/").at(-1) ?? "",
        method: init.method ?? "GET",
        q: searchParams.get("q") ?? "",
        body: init.body === undefined ? null : JSON.parse(init.body),
      };
      sent.push(one);
      const got = (await reply(one)) ?? found(one.q);
      return { status: got.status, json: () => Promise.resolve(got.body ?? {}) };
    },
  };
  const onNew = vi.fn();
  const onGone = vi.fn();
  function Page() {
    const [draft, setDraft] = useState(start);
    const sender = useSender(api, setDraft, onGone);
    return <HandBoard api={api} draft={draft} sender={sender} onNew={onNew} onGone={onGone} />;
  }
  render(<Page />);
  return { sent, onNew, onGone };
}

const settle = (ms = 0) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const box = () => screen.getByLabelText<HTMLInputElement>("Player picked");
const type = (value: string) => fireEvent.input(box(), { target: { value } });
const enter = () => fireEvent.submit(box().closest("form")!);
const takes = () => document.getElementById("otp-enter-takes")?.textContent;
const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>("button", { name });
const press = (name: string | RegExp) => fireEvent.click(button(name));
const line = () => screen.getByTestId("pick-line").textContent;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the line that says whose pick it is", () => {
  it("counts the pick among them all, and names an unknown team plainly", async () => {
    open(() => undefined, state(8, { yourTurn: true }));
    expect(line()).toBe("1.09, your pick · pick 9 of 180");
    await settle();
    expect(pickLine(state(0, { clockTeam: null }))).toBe("1.01, next team");
    expect(pickLine(state(0, { clock: null }))).toBe("");
  });

  it("says when every pick is in, and takes no more", async () => {
    open(() => undefined, state(180, { complete: true, clock: null }));
    await settle();
    expect(screen.getByText(/^All 180 picks are in\./)).toBeTruthy();
    expect(screen.queryByLabelText("Player picked")).toBeNull();
    expect(screen.queryByTestId("pick-line")).toBeNull();
  });
});

describe("the name box", () => {
  it("says what Enter will do at each step, and the button follows", async () => {
    open(() => undefined);
    await settle();
    expect(document.activeElement).toBe(box());
    expect(takes()).toBe("Enter takes the player you typed.");
    expect(button("Enter pick").disabled).toBe(false);
    type("ch");
    expect(takes()).toBe("Looking…");
    expect(button("Enter pick").disabled).toBe(false);
    await settle();
    expect(takes()).toBe("Enter takes Ja'Marr Chase (WR, CIN)");
    type("sa");
    await settle();
    expect(takes()).toBe("Enter takes Saquon Barkley (WR)");
    type("zz");
    await settle();
    expect(takes()).toBe("Nobody left matches.");
    expect(button("Enter pick").disabled).toBe(true);
    type("   ");
    await settle();
    expect(takes()).toBe("Enter takes the player you typed.");
  });

  it("says nobody matches when Enter came before the answer did, and does not send later", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    const { sent } = open((s) =>
      s.q === "zz" ? new Promise<Reply>((give) => (answer = give)) : undefined,
    );
    await settle();
    type("zz");
    enter();
    await settle();
    expect(screen.queryByRole("alert")).toBeNull();
    answer(found("zz"));
    await settle();
    expect(screen.getByRole("alert").textContent).toMatch(/^Nobody left matches that/);
    type("ch");
    await settle();
    expect(sent.some((s) => s.path === "pick")).toBe(false);
  });

  it("sends one pick at a time, however often it is pressed", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    const { sent } = open((s) =>
      s.path === "pick" ? new Promise<Reply>((give) => (answer = give)) : undefined,
    );
    await settle();
    type("ch");
    await settle();
    enter();
    await settle();
    expect(button("Enter pick").disabled).toBe(true);
    expect(button("Someone not on this list").disabled).toBe(true);
    expect(button("Undo last pick").disabled).toBe(true);
    expect(button("Take Ja'Marr Chase").disabled).toBe(true);
    type("sa");
    await settle();
    enter();
    const picks = () => sent.filter((s) => s.path === "pick").map((s) => s.body);
    expect(picks()).toEqual([{ playerId: "9509", pickNo: 1 }]);
    answer({ status: 200, body: state(1) });
    await settle();
    expect(line()).toMatch(/^1\.02/);
    // What was typed meanwhile is for the next pick, and is looked up on the new board.
    expect(box().value).toBe("sa");
    enter();
    await settle();
    expect(picks()[1]).toEqual({ playerId: "4866", pickNo: 2 });
  });

  it("forgets an Enter that waited once the board has moved", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    let slow = true;
    const { sent } = open((s) => {
      if (s.path === "pick") return { status: 200, body: state(1) };
      if (s.q === "ch" && slow) return new Promise<Reply>((give) => (answer = give));
      return undefined;
    });
    await settle();
    type("ch");
    enter();
    slow = false;
    press("Take Saquon Barkley");
    await settle();
    answer(found("ch"));
    type("ch");
    await settle();
    expect(sent.filter((s) => s.path === "pick").map((s) => s.body)).toEqual([
      { playerId: "4866", pickNo: 1 },
    ]);
  });
});

describe("a pick or an Undo the server turns down", () => {
  it("does not put old letters over what was typed since", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    open((s) => {
      if (s.path === "pick") return new Promise<Reply>((give) => (answer = give));
      return s.path === ID ? { status: 200, body: state() } : undefined;
    });
    await settle();
    type("ch");
    await settle();
    enter();
    type("bar");
    answer({ status: 409, body: { detail: "Not now." } });
    await settle();
    expect(screen.getByRole("alert").textContent).toBe("Not now.");
    expect(box().value).toBe("bar");
  });

  it("gives the letters back when even the board can't be read", async () => {
    open((s) =>
      s.path === "pick" || s.path === ID ? { status: 429, body: { detail: "Wait." } } : undefined,
    );
    await settle();
    type("ch");
    await settle();
    enter();
    await settle();
    expect(box().value).toBe("ch");
    expect(line()).toMatch(/^1\.01/);
  });

  it.each([401, 403, 404])("does not read the board again after a %i", async (status) => {
    const { sent, onGone } = open((s) => (s.path === "pick" ? { status } : undefined));
    await settle();
    type("ch");
    await settle();
    enter();
    await settle();
    expect(sent.some((s) => s.path === ID)).toBe(false);
    expect(onGone).toHaveBeenCalledWith(status);
  });

  it("undoes the pick it believes is last, and shows the board as it is after a refusal", async () => {
    const { sent } = open(
      (s) => {
        if (s.path === "undo") return { status: 409, body: { detail: "The board moved." } };
        return s.path === ID ? { status: 200, body: state(4) } : undefined;
      },
      state(3, { recent: [{ ...recentPick, name: "Bijan Robinson" }] }),
    );
    await settle();
    press("Undo Bijan Robinson");
    await settle();
    expect(sent.find((s) => s.path === "undo")?.body).toEqual({ lastPickNo: 3 });
    expect(line()).toMatch(/^1\.05/);
    expect(screen.getByRole("alert").textContent).toBe("The board moved.");
  });
});

const recentPick = {
  pickNo: 3,
  round: 1,
  team: "Team 3",
  isYou: false,
  kept: false,
  name: "",
  position: "RB",
  price: null,
  playerId: "1",
  nflTeam: null,
};

describe("a lookup that fails for a while", () => {
  const lookups = (sent: readonly Sent[]) => sent.filter((s) => s.path === "players").length;

  it("is tried again ever less often, and at once often again after it worked", async () => {
    let down = true;
    const { sent } = open((s) =>
      s.path === "players" && down ? { status: 503, body: { detail: "Down." } } : undefined,
    );
    await settle();
    expect(screen.getByRole("alert").textContent).toBe("Down.");
    // 2, 4, 8 and 16 seconds, then never more than 30 between two.
    for (const seconds of [2, 4, 8, 16, 30, 30]) {
      const before = lookups(sent);
      await settle(seconds * 1000 - 1);
      expect(lookups(sent)).toBe(before);
      await settle(1);
      expect(lookups(sent)).toBe(before + 1);
    }
    down = false;
    await settle(30_000);
    await settle();
    expect(screen.queryByRole("alert")).toBeNull();
    const calm = lookups(sent);
    await settle(60_000);
    expect(lookups(sent)).toBe(calm);
    down = true;
    type("ch");
    await settle();
    await settle(2000);
    expect(lookups(sent)).toBe(calm + 2);
  });

  it("is tried again after no answer at all, and not after a refusal", async () => {
    const silent = open(() => Promise.reject(new Error("offline")));
    await settle();
    await settle(2000);
    expect(lookups(silent.sent)).toBe(2);
    cleanup();
    for (const status of [404, 429]) {
      const refused = open((s) => (s.path === "players" ? { status } : undefined));
      await settle();
      await settle(60_000);
      expect(lookups(refused.sent)).toBe(1);
      expect(refused.onGone).toHaveBeenCalledTimes(status === 404 ? 1 : 0);
      cleanup();
    }
  });

  it("stops with the page, and with the name it was for", async () => {
    const { sent, onGone } = open((s) =>
      s.path !== "players" ? undefined : s.q === "ch" ? { status: 503 } : undefined,
    );
    await settle();
    type("ch");
    await settle();
    type("sa");
    await settle();
    const before = lookups(sent);
    await settle(60_000);
    expect(lookups(sent)).toBe(before);
    type("ch");
    await settle();
    cleanup();
    await settle(60_000);
    expect(lookups(sent)).toBe(before + 1);
    expect(onGone).not.toHaveBeenCalled();
  });

  it("takes no notice of an answer for a name typed before", async () => {
    let late: (reply: Reply) => void = () => undefined;
    open((s) => (s.q === "ch" ? new Promise<Reply>((give) => (late = give)) : undefined));
    await settle();
    type("ch");
    await settle();
    type("sa");
    await settle();
    late(found("ch"));
    await settle();
    expect(takes()).toBe("Enter takes Saquon Barkley (WR)");
    expect(screen.queryByRole("button", { name: "Take Ja'Marr Chase" })).toBeNull();
  });
});

describe("leaving a by-hand draft", () => {
  it("counts the picks that go, keeps them when asked, and ends the draft on the server", async () => {
    const { sent, onNew } = open(
      (s) => (s.method === "DELETE" ? { status: 204 } : undefined),
      state(1),
    );
    await settle();
    press("New draft");
    expect(screen.getByRole("group", { name: "End this draft" }).textContent).toContain(
      "End this draft and drop its 1 pick?",
    );
    press("Keep the draft");
    expect(screen.queryByRole("group", { name: "End this draft" })).toBeNull();
    expect(sent.some((s) => s.method === "DELETE")).toBe(false);
    press("New draft");
    press("Yes, drop them");
    await settle();
    expect(sent.filter((s) => s.method === "DELETE").map((s) => s.path)).toEqual([ID]);
    expect(onNew).toHaveBeenCalledOnce();
  });

  it("asks nothing with no pick in it, or once it is complete", async () => {
    for (const start of [state(0), state(180, { complete: true })]) {
      const { onNew } = open((s) => (s.method === "DELETE" ? { status: 204 } : undefined), start);
      await settle();
      press("New draft");
      await settle();
      expect(onNew).toHaveBeenCalledOnce();
      cleanup();
    }
  });
});

describe("the offer to start again from the kept picks", () => {
  const offer = (entered: readonly string[], problem: string | null = null) => {
    const [onRestart, onDrop] = [vi.fn(), vi.fn()];
    const copy = { draftId: ID, settings: DEFAULT_SETTINGS, entered };
    render(<RestartOffer copy={copy} problem={problem} onRestart={onRestart} onDrop={onDrop} />);
    return { onRestart, onDrop, copy };
  };

  it("names how many, starts from them, and shows a problem only when there is one", () => {
    const { onRestart, copy } = offer(["1"]);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(
      screen.getByText("This browser kept your 1 pick of a draft you entered by hand."),
    ).toBeTruthy();
    press("Start again from your 1 pick");
    expect(onRestart).toHaveBeenCalledWith(copy);
    cleanup();
    offer(["1", "2"], "It is full.");
    expect(button("Start again from your 2 picks")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe("It is full.");
  });

  it("drops them only after the question", () => {
    const { onDrop } = offer(["1", "2"]);
    press("Drop these picks");
    expect(screen.getByRole("group", { name: "Drop the picks" }).textContent).toContain(
      "Drop your 2 picks for good?",
    );
    press("Keep them");
    expect(screen.queryByRole("group", { name: "Drop the picks" })).toBeNull();
    press("Drop these picks");
    expect(onDrop).not.toHaveBeenCalled();
    press("Yes, drop them");
    expect(onDrop).toHaveBeenCalledOnce();
  });
});

describe("a keeper league entered by hand", () => {
  it("sends the clock's pick, which is past the kept players on the board", async () => {
    const start = state(1);
    const { sent } = open(
      (s) => (s.method === "POST" ? { status: 409, body: { detail: "moved on" } } : undefined),
      { ...start, picksMade: 3, clock: { ...start.clock!, pickNo: 2 } },
    );
    await settle();
    press("Someone not on this list");
    await settle();
    expect(sent.find((s) => s.path === "pick")?.body).toMatchObject({ pickNo: 2 });
  });
});
