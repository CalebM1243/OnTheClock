/** "Set my lineup on ESPN" in the sheet of moves (issue #2010): when it shows, what it asks,
 * and what it says. The server and the extension are made up. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, OrderOut } from "../src/core/api.gen";
import type { SetReply } from "../src/core/lineup-order";
import { findExtension, HELLO_MS, orderSteps, SET_MS } from "../src/league/espn-set";
import { LineupHandOff, loadEspnSet } from "../src/league/HandOff";
import { forgetAccountProbe, probeAccount } from "../src/site/account-probe";

const EXTENSION = "cjmjobcinpmnllffdhhbledmoggcebai";
const LEAGUE = "1249989";
const NOTICE = "Made-up words, first part.\n\nSecond part.";
const player = (id: string, name: string): LineupPlayerOut => ({
  playerId: id,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  projected: 10,
  counted: null,
  low: 3,
  high: 18,
  kickoff: "2030-12-27T18:00:00Z",
});
const NEW = player("11", "New One");
const OLD = player("2", "Old One");

function lineup(made: boolean): LineupOut {
  const seats = [{ slot: "RB", player: made ? NEW : OLD }];
  return {
    week: 14,
    holes: [],
    changes: made ? [] : [{ start: NEW, sit: OLD, pointsChange: 5, oddsChange: 0.1, moves: [] }],
    best: seats,
    setSeats: seats,
  } as unknown as LineupOut;
}

const order = (undoes: string | null): OrderOut => ({
  id: (undoes === null ? "a" : "b").repeat(32),
  leagueId: LEAGUE,
  season: 2026,
  week: 14,
  teamId: 3,
  moves: [
    { playerId: 11, name: "New One", fromSlot: 20, toSlot: 2, spot: undoes === null ? "RB" : "BN" },
    { playerId: 2, name: "Old One", fromSlot: 2, toSlot: 20, spot: undoes === null ? "BN" : "RB" },
  ],
  before: [],
  state: "waiting",
  reason: null,
  undoes,
  secondsLeft: null,
  taken: false,
});

let agreed: boolean;
let off: boolean;
let text: string;
let kept: OrderOut["state"];
let orderStatus: number;
let bodies: { path: string; body: unknown }[];
let sent: { id: string; action: string; order?: string }[];
let there: { signedIn: boolean; allowed: boolean } | null;
let reply: SetReply | "never";
let checks: number;

const server = {
  serverUrl: "https://handcuff.example",
  token: "",
  fetch: (url: string, init: { method?: string; body?: string }) => {
    const path = url.replace("https://handcuff.example/api/v1/espn", "");
    if (init.body !== undefined) bodies.push({ path, body: JSON.parse(init.body) });
    const say = (status: number, body: unknown) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (path === "/lineup-notice") {
      if (off) return say(404, {});
      if (init.method === "PUT" && text !== NOTICE) return say(409, {});
      if (init.method === "PUT") agreed = true;
      return say(200, { text, version: "v1", agreed, extensions: [EXTENSION] });
    }
    if (init.method === "GET") return say(200, { ...order(null), state: kept });
    if (orderStatus !== 200) return say(orderStatus, { detail: "That week is over." });
    return say(200, order((JSON.parse(init.body ?? "{}") as { undo?: string }).undo ?? null));
  },
};

function installExtension(): void {
  vi.stubGlobal("chrome", {
    runtime: {
      sendMessage: (
        id: string,
        message: { kind: string; action: string; order?: string },
        answer: (said: unknown) => void,
      ) => {
        expect(message.kind).toBe("handcuff-espn-lineup");
        sent.push({ id, action: message.action, ...(message.order && { order: message.order }) });
        if (message.action !== "set") answer(there ?? undefined);
        else if (reply !== "never") answer(reply);
      },
    },
  });
}

const wait = (ms = 0) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });

async function account(features: string[]): Promise<void> {
  forgetAccountProbe();
  await probeAccount(() =>
    Promise.resolve(new Response(JSON.stringify({ google: true, signedIn: true, features }))),
  );
}

const sheet = (now = lineup(false), platform: "espn" | "sleeper" = "espn") => (
  <LineupHandOff
    go={{ platform, leagueId: LEAGUE }}
    lineup={now}
    todo={now}
    server={server}
    check={() => Promise.resolve((checks += 1))}
    onClose={() => {}}
    now={() => Date.now()}
  />
);
async function open(platform: "espn" | "sleeper" = "espn") {
  const shown = render(sheet(lineup(false), platform));
  await wait();
  return shown;
}
const SET = "Set my lineup on ESPN";
const button = (name: string) => screen.queryByRole("button", { name });
async function tap(name: string): Promise<void> {
  fireEvent.click(screen.getByRole("button", { name }));
  await wait();
}
const said = () => document.querySelector(".otl-set [role=status]")?.textContent;
const orders = () => bodies.filter((b) => b.path.endsWith("/orders"));
const sets = () => sent.filter((s) => s.action === "set");

beforeAll(async () => {
  await loadEspnSet();
});
beforeEach(async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  [agreed, text, kept, orderStatus] = [true, NOTICE, "waiting", 200];
  off = false;
  [bodies, sent, checks] = [[], [], 0];
  there = { signedIn: true, allowed: true };
  reply = { state: "done" };
  installExtension();
  await account(["espn_lineup_write"]);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  forgetAccountProbe();
});

describe("the sheet is as before", () => {
  const asBefore = (): void => {
    expect(button(SET)).toBeNull();
    const link = document.querySelector("a.ot-btn") as HTMLAnchorElement;
    expect([link.textContent.trim(), link.dataset.kind]).toEqual(["Open ESPN", "primary"]);
  };
  it("with the switch off for this account, and nothing is asked", async () => {
    await account([]);
    await open();
    asBefore();
    expect([bodies, sent]).toEqual([[], []]);
  });
  it("on a phone, or without the extension", async () => {
    vi.stubGlobal("chrome", undefined);
    await open();
    asBefore();
    cleanup();
    installExtension();
    there = null;
    await open();
    asBefore();
  });
  it("while the owner has written no words", async () => {
    text = "";
    await open();
    asBefore();
  });
  it("for a Sleeper league", async () => {
    await open("sleeper");
    expect(button(SET)).toBeNull();
    expect(sent).toEqual([]);
  });
});

describe("setting it", () => {
  it("lists every move, says it is the real team, and does nothing before the yes", async () => {
    await open();
    expect(document.querySelector<HTMLElement>("a.ot-btn")?.dataset.kind).toBeUndefined();
    await tap(SET);
    expect([...document.querySelectorAll(".otl-set-moves li")].map((li) => li.textContent)).toEqual(
      ["New One to RB", "Old One to your bench"],
    );
    expect(screen.getByText("This changes your real team on ESPN.")).toBeTruthy();
    expect(document.activeElement?.textContent).toBe("Change your ESPN lineup?");
    expect(orders()).toEqual([
      {
        path: `/leagues/${LEAGUE}/lineup/orders`,
        body: { week: 14, steps: [{ player: 11, slot: "RB", out: 2 }] },
      },
    ]);
    expect(sets()).toEqual([]);
    await tap("Cancel");
    expect(button(SET)).toBeTruthy();
    expect(sets()).toEqual([]);
  });

  it("sends the number of the change once, however often it is tapped, then says done", async () => {
    await open();
    await tap(SET);
    const yes = screen.getByRole("button", { name: "Yes, change it on ESPN" });
    fireEvent.click(yes);
    fireEvent.click(yes);
    await wait();
    expect(sets()).toEqual([{ id: EXTENSION, action: "set", order: "a".repeat(32) }]);
    expect(said()).toBe("Done. ESPN shows your new lineup.");
    expect(checks).toBe(1);
  });

  it("puts it back through the same steps", async () => {
    const shown = await open();
    await tap(SET);
    await tap("Yes, change it on ESPN");
    shown.rerender(sheet(lineup(true)));
    await tap("Undo");
    expect(orders()[1]?.body).toEqual({ week: 14, undo: "a".repeat(32) });
    expect(sets()).toHaveLength(1);
    await tap("Yes, put it back");
    expect(sets()[1]?.order).toBe("b".repeat(32));
    expect(said()).toBe("Done. ESPN shows your old lineup.");
    expect(button("Undo")).toBeNull();
  });

  it.each<[SetReply, RegExp]>([
    [{ state: "refused", reason: "changed" }, /isn't as it was here\. Nothing was changed/],
    [{ state: "refused", reason: "started" }, /game has started/],
    [{ state: "refused", reason: "signed_out" }, /signed out of ESPN/],
    [{ state: "refused", reason: "not_yours" }, /Open this league on ESPN once/],
    [{ state: "refused", reason: "off" }, /with the same account as here/],
    [{ state: "unknown", reason: "no_answer" }, /didn't answer\. Check your lineup/],
    [{ state: "unknown", reason: "not_shown" }, /doesn't show the change yet/],
    [{ state: "busy" }, /Another change/],
    [{ state: "signed-out" }, /Sign in to the Handcuff/],
    [{ state: "not-allowed" }, /Chrome doesn't let/],
  ])("%j is never called done", async (answer, words) => {
    reply = answer;
    await open();
    await tap(SET);
    await tap("Yes, change it on ESPN");
    expect(said()).toMatch(words);
    expect(said()).not.toMatch(/Done/);
    expect(button("Undo")).toBeNull();
    // Trying again is a new change with a new yes, never the same one sent again.
    expect([button(SET) !== null, sets().length]).toEqual([true, 1]);
  });

  it.each<[OrderOut["state"], RegExp]>([
    ["done", /^Done/],
    ["refused", /ESPN said no/],
    ["sending", /Check your lineup on ESPN before/],
  ])("asks the server when the extension goes quiet (%s)", async (state, words) => {
    [reply, kept] = ["never", state];
    await open();
    await tap(SET);
    await tap("Yes, change it on ESPN");
    expect(said()).toBe("Setting your lineup on ESPN…");
    await wait(SET_MS);
    expect(said()).toMatch(words);
    expect(sets()).toHaveLength(1);
  });

  it("says why the server won't make a change", async () => {
    orderStatus = 409;
    await open();
    await tap(SET);
    expect(said()).toBe("That week is over.");
    orderStatus = 500;
    await tap(SET);
    expect(said()).toMatch(/nothing was changed/);
  });
});

describe("the first time", () => {
  it("shows the owner's words, and without a yes to them nothing is asked for", async () => {
    agreed = false;
    await open();
    await tap(SET);
    expect(screen.getByText("Second part.")).toBeTruthy();
    await tap("Not now");
    expect([bodies.length, sets().length, button(SET) !== null]).toEqual([0, 0, true]);
    await tap(SET);
    await tap("I agree");
    expect(bodies[0]).toEqual({ path: "/lineup-notice", body: { version: "v1" } });
    expect(button("Yes, change it on ESPN")).toBeTruthy();
    expect(sets()).toEqual([]);
  });

  it("opens the extension to allow it, and goes on after coming back", async () => {
    there = { signedIn: true, allowed: false };
    await open();
    await tap(SET);
    await tap("Open the extension");
    expect(sent.at(-1)?.action).toBe("allow");
    expect(orders()).toEqual([]);
    there = { signedIn: true, allowed: true };
    void act(() => void document.dispatchEvent(new Event("visibilitychange")));
    await wait();
    await tap("Go on");
    expect(button("Yes, change it on ESPN")).toBeTruthy();
  });

  it("asks to sign in to the extension first", async () => {
    there = { signedIn: false, allowed: true };
    await open();
    await tap(SET);
    expect(said()).toMatch(/Sign in to the Handcuff extension first/);
    expect(orders()).toEqual([]);
  });
});

describe("while the page is open", () => {
  it("the switch goes off: it says so and the sheet is as before", async () => {
    await open();
    [off, orderStatus] = [true, 404];
    await tap(SET);
    expect(said()).toMatch(/switched off for now/);
    expect(button(SET)).toBeNull();
    expect(document.querySelector<HTMLElement>("a.ot-btn")?.dataset.kind).toBe("primary");
  });

  it("the switch goes off after the list was shown", async () => {
    reply = { state: "refused", reason: "off" };
    await open();
    await tap(SET);
    off = true;
    await tap("Yes, change it on ESPN");
    expect(said()).toMatch(/switched off for now/);
  });

  it("the words change: the new ones are shown and need a yes", async () => {
    await open();
    [text, agreed, orderStatus] = ["Newer words.", false, 403];
    await tap(SET);
    expect(screen.getByText("Newer words.")).toBeTruthy();
    expect(sets()).toEqual([]);
  });

  it("the words change while they are being read", async () => {
    agreed = false;
    await open();
    await tap(SET);
    text = "Newer words.";
    await tap("I agree");
    expect(screen.getByText("Newer words.")).toBeTruthy();
    expect(orders()).toEqual([]);
  });
});

describe("the pieces", () => {
  it("offers nothing for a move with no spot, or a player with no ESPN number", () => {
    const step = { slot: "RB", player: NEW, out: null };
    expect(orderSteps([step])).toEqual([{ slot: "RB", player: 11, out: null }]);
    expect(orderSteps([])).toBeNull();
    expect(orderSteps([step, { ...step, slot: null }])).toBeNull();
    expect(orderSteps([{ ...step, player: player("abc", "X") }])).toBeNull();
    expect(orderSteps([{ ...step, out: player("abc", "X") }])).toBeNull();
  });

  it("finds the copy that is signed in, and gives up on one that never answers", async () => {
    vi.stubGlobal("chrome", {
      runtime: {
        sendMessage: (id: string, _message: object, answer: (said: unknown) => void) => {
          if (id !== "quiet") answer({ signedIn: id === "in", allowed: true });
        },
      },
    });
    const found = findExtension(["out", "in", "quiet"]);
    await vi.advanceTimersByTimeAsync(HELLO_MS);
    expect((await found)?.id).toBe("in");
    vi.stubGlobal("chrome", {
      runtime: {
        sendMessage: () => {
          throw new Error("Invalid extension id");
        },
      },
    });
    expect(await findExtension(["bad"])).toBeNull();
  });
});
