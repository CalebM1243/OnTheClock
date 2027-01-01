/** Setting ESPN lineups from a phone (issue #2011): the page sends the yes to the server and
 * says what the person's computer makes of it. No extension and no ESPN here. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, OrderOut } from "../src/core/api.gen";
import { LineupHandOff, loadEspnSet } from "../src/league/HandOff";
import { EspnSetAll, type LeagueToSet } from "../src/league/EspnSetAll";
import { ASK_MS } from "../src/league/espn-way";
import { forgetAccountProbe, probeAccount } from "../src/site/account-probe";

const player = (playerId: string, name: string) => ({
  playerId,
  name,
  position: "RB",
  team: "BUF",
});
const [NEW, OLD] = [player("11", "New One"), player("2", "Old One")];
const LINEUP = {
  week: 14,
  holes: [],
  changes: [{ start: NEW, sit: OLD, pointsChange: 5, oddsChange: 0.1, moves: [] }],
  best: [{ slot: "RB", player: NEW }],
  setSeats: [{ slot: "RB", player: OLD }],
} as unknown as LineupOut;

const ID: Record<string, string> = { "555": "a".repeat(32), "556": "b".repeat(32) };
const made = (leagueId: string, more: Partial<OrderOut> = {}): OrderOut => ({
  id: ID[leagueId] ?? "c".repeat(32),
  leagueId,
  season: 2026,
  week: 14,
  teamId: 3,
  moves: [{ playerId: 11, name: "New One", fromSlot: 20, toSlot: 2, spot: "RB" }],
  before: [],
  state: "waiting",
  reason: null,
  undoes: null,
  secondsLeft: null,
  taken: false,
  ...more,
});

let computer: { here: boolean; seenSeconds: number | null; every: number };
let agreed: boolean;
/** Parts of the server that don't answer. */
let down: string[];
let posts: string[];
let sendStatus: number;
/** What the server says of each league's order, one answer an ask; the last one stays. */
let stands: Record<string, (Partial<OrderOut> | null)[]>;
let ended: string[];

const WAITS = { secondsLeft: 840 };
const server = {
  serverUrl: "https://handcuff.example",
  token: "",
  fetch: (url: string, init: { method?: string; body?: string }) => {
    const path = url.replace("https://handcuff.example/api/v1/espn", "");
    const say = (status: number, body: unknown) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (init.method === "POST") posts.push(path);
    if (down.includes(path)) return Promise.reject(new TypeError("Failed to fetch"));
    if (path === "/lineup-notice")
      return say(200, { text: "Read this.", version: "v1", agreed, extensions: ["x"] });
    if (path === "/lineup-computer") return say(200, computer);
    const league = /leagues\/(\d+)/.exec(path)?.[1] ?? "";
    if (path.endsWith("/orders")) return say(200, made(league));
    if (path.endsWith("/send"))
      return sendStatus === 0
        ? Promise.reject(new Error("lost"))
        : say(sendStatus, sendStatus === 200 ? made(league, WAITS) : { detail: "Too late now." });
    if (path.endsWith("/cancel")) {
      stands[league] = [{ state: "refused", reason: "cancelled" }];
      return say(200, made(league));
    }
    const list = stands[league] ?? [];
    const now = list.length > 1 ? list.shift() : list[0];
    return now === null || now === undefined ? say(503, {}) : say(200, made(league, now));
  },
};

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
async function tap(name: string): Promise<void> {
  fireEvent.click(screen.getByRole("button", { name }));
  await wait();
}
const button = (name: string) => screen.queryByRole("button", { name });
const page = () => document.body.textContent ?? "";
const openEspn = () => document.querySelector<HTMLAnchorElement>("a.ot-btn")?.dataset.kind;

beforeAll(() => loadEspnSet());
beforeEach(async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  computer = { here: true, seenSeconds: 40, every: 60 };
  [agreed, sendStatus] = [true, 200];
  [posts, ended] = [[], []];
  [stands, down] = [{}, []];
  await account(["espn_lineup_write", "espn_lineup_phone"]);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  forgetAccountProbe();
});

describe("one league, on a phone", () => {
  const SET = "Set my lineup on ESPN";
  async function open(): Promise<void> {
    render(
      <LineupHandOff
        go={{ platform: "espn", leagueId: "555" }}
        lineup={LINEUP}
        todo={LINEUP}
        server={server}
        check={() => Promise.resolve()}
        onClose={() => undefined}
        now={() => Date.now()}
      />,
    );
    await wait();
  }
  const YES = "Yes, change it on ESPN";

  it("nothing of it without its own switch", async () => {
    await account(["espn_lineup_write"]);
    await open();
    expect(button(SET)).toBeNull();
    expect(openEspn()).toBe("primary");
  });

  it("shows the moves, sends nothing before the yes, and follows it to done", async () => {
    await open();
    await tap(SET);
    expect(page()).toContain("New One to RB");
    expect(page()).toContain("Your computer makes the change. It looks for changes every minute.");
    expect(posts.filter((p) => p.endsWith("/send"))).toEqual([]);
    stands["555"] = [
      WAITS,
      { ...WAITS, taken: true },
      { state: "sending", taken: true },
      { state: "done" },
    ];
    await tap(YES);
    expect(page()).toContain("Waiting for your computer…");
    expect(page()).toContain("If it doesn't come within 14 minutes, nothing is changed.");
    await wait(2 * ASK_MS);
    expect(page()).toContain("Your computer is changing your lineup on ESPN…");
    expect(button("Take it back")).toBeNull();
    await wait(2 * ASK_MS);
    expect(page()).toContain("Done. ESPN shows your new lineup.");
    expect(button("Undo")).not.toBeNull();
    expect(posts.filter((p) => p.endsWith("/send"))).toHaveLength(1);
  });

  it("can be taken back while it waits", async () => {
    stands["555"] = [WAITS];
    await open();
    await tap(SET);
    await tap(YES);
    await tap("Take it back");
    await wait(ASK_MS);
    expect(page()).toContain("You took it back. Nothing was changed.");
  });

  it.each([
    [{ reason: "no_computer" }, "Your computer didn't pick this up in time."],
    [{ reason: "signed_out" }, "Your computer is signed out of ESPN."],
    [{ reason: "changed" }, "Your team on ESPN isn't as it was here."],
    [{ state: "unknown", reason: "no_answer" }, "Check your lineup on ESPN before you try again."],
  ] as const)("says why not: %j", async (how, words) => {
    stands["555"] = [{ state: "refused", ...how }];
    await open();
    await tap(SET);
    await tap(YES);
    await wait(ASK_MS);
    expect(page()).toContain(words);
    expect(button(SET)).not.toBeNull();
  });

  it("says before the tap that the computer is away, and leaves Open ESPN the main button", async () => {
    computer = { here: false, seenSeconds: 3 * 3600, every: 300 };
    await open();
    expect(page()).toContain("Your computer was last seen 3 hours ago");
    expect(button(SET)).toBeNull();
    expect(openEspn()).toBe("primary");
    computer = { here: true, seenSeconds: 5, every: 60 };
    await tap("Look again");
    expect(button(SET)).not.toBeNull();
    expect(openEspn()).toBeUndefined();
  });

  it("tells someone who never turned it on where to", async () => {
    computer = { here: false, seenSeconds: null, every: 300 };
    await open();
    expect(page()).toContain("first turn on lineup changes in the Handcuff extension");
  });

  it("asks for the agreement first, also with the computer away", async () => {
    agreed = false;
    computer = { here: false, seenSeconds: null, every: 300 };
    await open();
    await tap(SET);
    expect(page()).toContain("Read this.");
    expect(posts).toEqual([]);
  });

  it("gives the server's reason when it is too late to send", async () => {
    sendStatus = 409;
    await open();
    await tap(SET);
    await tap(YES);
    expect(page()).toContain("Too late now.");
  });

  it("asks what became of it when the yes got no answer, and never sends twice", async () => {
    sendStatus = 0;
    stands["555"] = [null, { ...WAITS, taken: true }, { state: "done" }];
    await open();
    await tap(SET);
    await tap(YES);
    await wait(3 * ASK_MS);
    expect(page()).toContain("Done. ESPN shows your new lineup.");
    expect(posts.filter((p) => p.endsWith("/send"))).toHaveLength(1);
  });

  it("says nothing was changed when the yes never arrived", async () => {
    sendStatus = 0;
    stands["555"] = [{ secondsLeft: null }];
    await open();
    await tap(SET);
    await tap(YES);
    await wait(ASK_MS);
    expect(page()).toContain("so nothing was changed");
  });

  it("stops asking when the server stays away", async () => {
    stands["555"] = [null];
    await open();
    await tap(SET);
    await tap(YES);
    await wait(21 * ASK_MS);
    expect(page()).toContain("Check your lineup on ESPN before you try again.");
  });
});

describe("several leagues at once", () => {
  const league = (leagueId: string, name: string): LeagueToSet => ({
    leagueId,
    name,
    lineup: LINEUP,
  });
  async function open(leagues = [league("555", "Home"), league("556", "Work")]): Promise<void> {
    render(
      <EspnSetAll
        server={server}
        phone
        leagues={leagues}
        onEnd={(leagueId) => ended.push(leagueId)}
      />,
    );
    await wait();
  }

  it("lists every move, sends one order a league, and says how each went", async () => {
    stands = { "555": [{ state: "done" }], "556": [{ state: "refused", reason: "changed" }] };
    await open();
    await tap("Set 2 ESPN lineups");
    expect(page()).toContain("Change 2 ESPN lineups?");
    for (const words of ["Home", "Work", "New One to RB"]) expect(page()).toContain(words);
    expect(posts.filter((p) => p.endsWith("/send"))).toEqual([]);
    await tap("Yes, change both on ESPN");
    await wait(ASK_MS);
    const lines = [...document.querySelectorAll(".ola-set-list > li")].map((li) => li.textContent);
    expect(lines[0]).toBe("HomeDone. ESPN shows your new lineup.");
    expect(lines[1]).toContain("WorkYour team on ESPN isn't as it was here.");
    expect(posts.filter((p) => p.endsWith("/send"))).toHaveLength(2);
    expect([...ended].sort()).toEqual(["555", "556"]);
  });

  const comeBack = async (): Promise<void> => {
    document.dispatchEvent(new Event("visibilitychange"));
    await wait();
  };
  it.each(["/lineup-notice", "/lineup-computer"])(
    "keeps the changes it sent in sight when the connection is lost (%s)",
    async (path) => {
      stands = { "555": [WAITS], "556": [WAITS] };
      await open();
      await tap("Set 2 ESPN lineups");
      await tap("Yes, change both on ESPN");
      down = [path];
      await comeBack();
      expect(page()).toContain("Waiting for your computer…");
      stands = { "555": [{ state: "done" }], "556": [{ state: "done" }] };
      await wait(ASK_MS);
      expect(page()).toContain("How it went");
    },
  );

  it("is taken away once the note is no longer agreed to", async () => {
    await open();
    expect(button("Set 2 ESPN lineups")).not.toBeNull();
    agreed = false;
    await comeBack();
    expect(button("Set 2 ESPN lineups")).toBeNull();
  });

  it("changes nothing on Cancel", async () => {
    await open();
    await tap("Set 2 ESPN lineups");
    await tap("Cancel");
    expect(button("Set 2 ESPN lineups")).not.toBeNull();
    expect(posts.every((p) => p.endsWith("/orders"))).toBe(true);
  });

  it("is not offered for one league, or before the note is agreed to", async () => {
    await open([league("555", "Home")]);
    expect(document.querySelector("button")).toBeNull();
    cleanup();
    agreed = false;
    await open();
    expect(document.querySelector("button")).toBeNull();
  });

  it("says when the computer is away", async () => {
    computer = { here: false, seenSeconds: 1500, every: 300 };
    await open();
    expect(document.querySelector("button")).toBeNull();
    expect(page()).toContain("last seen 25 minutes ago");
  });
});
