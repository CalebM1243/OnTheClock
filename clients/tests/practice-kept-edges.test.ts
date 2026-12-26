/** Practice, the parts that keep, read back and send: what a browser stored is checked field
 * by field, limits hold on both sides, and each request says exactly what was asked. */
import { describe, expect, it, vi } from "vitest";

import type { TeamReport } from "../src/core/api.gen";
import { SERVER_OFF } from "../src/core/host-answer";
import { BUSY, UNREACHABLE } from "../src/core/words";
import type { TextStore } from "../src/dashboard/remembered";
import { fitNotes, LIMITS, settingsFromSetup } from "../src/practice/fit";
import { copyOf, loadHandCopy, saveHandCopy } from "../src/practice/hand-copy";
import { readKept, tabStore } from "../src/practice/kept-settings";
import {
  carryOverAsk,
  DEFAULT_SETTINGS,
  dollars,
  endHandDrafts,
  endPractice,
  espnLeagues,
  leagueTeams,
  makePick,
  nominate,
  placeBid,
  playersLeft,
  practiceState,
  problemFor,
  startFromDraft,
  startPractice,
  undoPick,
  type PracticeFetch,
  type PracticeSettings,
  type PracticeState,
} from "../src/practice/load";
import {
  agreedWords,
  compared,
  freshLast,
  helpedWords,
  kindOf,
  lastAlone,
  loadLast,
  loadPast,
  MAX_PAST,
  PAST_KEY,
  pastOf,
  pickedAt,
  rememberPast,
  type PastDraft,
} from "../src/practice/past-list";
import { cleanSetup, DEFAULT_SETUP } from "../src/site/league-setup";

const BASE = "https://otc.example";
const id = (n: number): string => `practice-${n.toString(16).padStart(32, "0")}`;

function memory(start: Record<string, string> = {}): TextStore & { data: Record<string, string> } {
  const data = { ...start };
  return { data, getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) };
}

const CHOICE = { pickNo: 7, at: "1.07", you: "A", top: "B", same: false };

function past(n: number, extra: Partial<PastDraft> = {}): PastDraft {
  return {
    draftId: id(n),
    at: 1_798_000_000_000 + n,
    kind: "k",
    label: "12 teams · PPR",
    teams: 12,
    auction: false,
    slot: 4,
    grade: "B+",
    rank: 3,
    playoffs: 0.6,
    helped: 2,
    choices: [CHOICE],
    team: [{ playerId: "1", name: "Bijan Robinson", position: "RB", nflTeam: "ATL", at: "1.02" }],
    ...extra,
  };
}

/** What comes back for a stored finished draft with one field changed. */
const readBack = (change: Record<string, unknown>): readonly PastDraft[] =>
  loadPast(memory({ [PAST_KEY]: JSON.stringify([{ ...past(1), ...change }]) }));

const draft = (extra: Partial<PracticeState> = {}): PracticeState =>
  ({
    draftId: id(1),
    slot: 4,
    managerId: "m4",
    teams: 12,
    rounds: 15,
    auction: null,
    mine: [],
    entered: [],
    complete: false,
    ...extra,
  }) as PracticeState;

describe("a finished draft read back from the browser", () => {
  it("comes back whole", () => {
    expect(readBack({})).toEqual([past(1)]);
    expect(readBack({ auction: true })[0]?.auction).toBe(true);
  });

  it.each(["kind", "label", "grade", "draftId"])("is dropped when its %s isn't text", (field) => {
    expect(readBack({ [field]: 5 })).toEqual([]);
  });

  it.each(["at", "teams", "slot", "rank"])("is dropped when its %s isn't a count", (field) => {
    for (const bad of ["4", -1, 1.5, null]) expect(readBack({ [field]: bad })).toEqual([]);
  });

  it("is dropped when its id only holds a practice id, or its team isn't a list", () => {
    expect(readBack({ draftId: `x${id(1)}` })).toEqual([]);
    expect(readBack({ draftId: `${id(1)}/x` })).toEqual([]);
    expect(readBack({ team: { name: "A" } })).toEqual([]);
    expect(loadPast(memory({ [PAST_KEY]: JSON.stringify({ 0: past(1), length: 1 }) }))).toEqual([]);
  });

  it("keeps its odds at their very ends and drops impossible ones", () => {
    for (const fine of [0, 1]) expect(readBack({ playoffs: fine })[0]?.playoffs).toBe(fine);
    for (const bad of [-0.1, 1.1, "0.5"])
      expect(readBack({ playoffs: bad })[0]?.playoffs).toBeNull();
  });

  it("falls back field by field: help, the auction mark, the choices, the players", () => {
    expect(readBack({ helped: "2", auction: "yes" })[0]).toMatchObject({
      helped: 0,
      auction: false,
    });
    expect(readBack({ helped: 0 })[0]?.helped).toBe(0);
    expect(readBack({ choices: "none" })[0]?.choices).toEqual([]);
    const bad = [
      null,
      { ...CHOICE, pickNo: "7" },
      { ...CHOICE, at: 7 },
      { ...CHOICE, you: null },
      { ...CHOICE, top: undefined },
      { ...CHOICE, same: "no" },
    ];
    expect(readBack({ choices: [...bad, CHOICE] })[0]?.choices).toEqual([CHOICE]);
    expect(
      readBack({ team: [{ name: "A" }, { at: "1.01" }, { name: "B", at: "2.01", position: 4 }] })[0]
        ?.team,
    ).toEqual([{ playerId: null, name: "B", position: null, nflTeam: null, at: "2.01" }]);
  });

  it("reads no more than the limit, whatever is stored", () => {
    const many = Array.from({ length: MAX_PAST + 4 }, (_, n) => past(n));
    expect(loadPast(memory({ [PAST_KEY]: JSON.stringify(many) }))).toHaveLength(MAX_PAST);
  });

  it("keeps the first date and place when a finished draft is heard again", () => {
    const store = memory();
    rememberPast(store, past(1));
    rememberPast(store, past(2));
    const next = rememberPast(store, past(1, { at: 5, grade: "A" }));
    expect(next.map((d) => [d.draftId, d.grade])).toEqual([
      [id(2), "B+"],
      [id(1), "A"],
    ]);
    expect(next[1]?.at).toBe(past(1).at);
  });
});

describe("the draft on the screen, read back", () => {
  const LAST = "ontheclock.practice.last.v1";
  const kept = (value: unknown) => memory({ [LAST]: JSON.stringify(value) });

  it("takes only sound fields", () => {
    const odd = { draftId: id(1), settings: "x", helped: -1, choices: 3, alone: "yes" };
    expect(loadLast(kept(odd), id(1))).toEqual(freshLast(id(1)));
    const fine = { draftId: id(1), settings: null, helped: 2, choices: [CHOICE], alone: true };
    expect(loadLast(kept(fine), id(1))).toEqual(fine);
  });

  it("knows whether the last draft was drafted alone, whichever it was", () => {
    expect(lastAlone(kept({ draftId: id(9), alone: true }))).toBe(true);
    expect(lastAlone(kept({ draftId: id(9), alone: "yes" }))).toBe(false);
    expect(lastAlone(kept(null))).toBe(false);
    expect(lastAlone(memory({ [LAST]: "{" }))).toBe(false);
  });
});

describe("what a finished draft is called", () => {
  const REPORT = { managerId: "m4", grade: "A-", powerRank: 2, playoffs: null } as TeamReport;
  const label = (settings: Partial<PracticeSettings> | null): string =>
    pastOf(
      draft({ teams: 10 }),
      REPORT,
      settings === null ? null : freshLast(id(1), { ...DEFAULT_SETTINGS, ...settings }),
      1,
    ).label;

  it("names the league's kind, or the settings", () => {
    expect(label(null)).toBe("10 teams");
    expect(label({ sleeperLeague: "12" })).toBe("10 teams · Sleeper league");
    expect(label({ espnLeague: "34" })).toBe("10 teams · ESPN league");
    expect(label({ lineup: "2qb" })).toBe("10 teams · PPR · 2 QB");
    expect(label({ lineup: "sf" })).toBe("10 teams · PPR · Superflex");
  });

  it("without settings, only the size and the kind of draft are compared", () => {
    expect(kindOf(null, draft())).toBe("12x15");
    expect(kindOf(null, draft({ auction: {} } as Partial<PracticeState>))).toBe("12x15 auction");
  });

  it("has no spot in what it compares, whatever order the settings were written in", () => {
    const one = { ...DEFAULT_SETTINGS, slots: { QB: 1, RB: 2, BN: 6 } };
    const { teams, ...others } = one;
    const other = { ...others, slots: { BN: 6, RB: 2, QB: 1 }, slot: 9, mode: "practice" as const };
    expect(kindOf({ ...other, teams }, draft())).toBe(kindOf(one, draft()));
  });

  it("writes an auction's prices, and nothing for a person who had no help", () => {
    const pick = { pickNo: 30, round: 3, price: 23, name: "A", position: null, playerId: null };
    const kept = pastOf(
      draft({ auction: {}, mine: [pick] } as unknown as Partial<PracticeState>),
      REPORT,
      null,
      1,
    );
    expect(kept).toMatchObject({ auction: true, helped: 0, choices: [], playoffs: null });
    expect(kept.team).toEqual([
      { playerId: null, name: "A", position: null, nflTeam: null, at: "$23" },
    ]);
  });

  it("says where a pick was made, from the first of a round to the last", () => {
    expect(pickedAt({ round: 1, pickNo: 1, price: null }, 12)).toBe("1.01");
    expect(pickedAt({ round: 1, pickNo: 12, price: null }, 12)).toBe("1.12");
    expect(pickedAt({ round: 2, pickNo: 13, price: null }, 12)).toBe("2.01");
  });
});

describe("the sentence comparing drafts", () => {
  const now = past(9, { playoffs: 0.5 });

  it("finds the best of the others wherever it stands, and leaves out those without odds", () => {
    const best = past(2, { playoffs: 0.8, slot: 11 });
    const rest = [past(3, { playoffs: 0.6 }), past(4, { playoffs: null })];
    const words = "3rd of 12, with 50% playoff odds. Your best of 3 is 80%, from spot 11.";
    expect(compared(now, [now, best, ...rest])).toBe(words);
    expect(compared(now, [now, ...rest, best])).toBe(words);
  });

  it("names no spot for an auction", () => {
    const best = past(2, { playoffs: 0.8, auction: true });
    expect(compared(now, [best])).toMatch(/Your best of 2 is 80%\.$/);
  });

  it("counts one and many", () => {
    expect(helpedWords(1)).toBe("1 player was picked for you.");
    expect(helpedWords(2)).toBe("2 players were picked for you.");
    expect(agreedWords([CHOICE, { ...CHOICE, same: true }])).toBe(
      "On your own, you and the advice agreed on 1 of 2 picks.",
    );
  });
});

describe("the by-hand copy in the browser", () => {
  const COPY = { draftId: id(1), settings: { teams: 12 }, entered: ["1", "x".repeat(40)] };
  const HAND = "ontheclock.practice.hand.v1";
  const read = (change: object) =>
    loadHandCopy(memory({ [HAND]: JSON.stringify({ ...COPY, ...change }) }));

  it("comes back, finished only when it says exactly so", () => {
    expect(read({})).toEqual({ ...COPY, complete: false });
    expect(read({ complete: true })?.complete).toBe(true);
    expect(read({ complete: "yes" })?.complete).toBe(false);
    expect(read({ entered: [] })?.entered).toEqual([]);
  });

  it("is refused whole for one bad pick or field", () => {
    for (const bad of [
      { entered: ["1", ""] },
      { entered: ["1", 2] },
      { entered: "12" },
      { settings: "x" },
      { settings: undefined },
      { draftId: 5 },
      { draftId: `${id(1)}x` },
    ])
      expect(read(bad)).toBeNull();
  });

  it("never holds old picks inside the settings, and is emptied by null", () => {
    const store = memory();
    const settings = { ...DEFAULT_SETTINGS, picks: ["9"], mode: "byHand" as const };
    const copy = copyOf(draft({ entered: ["1", "2"], complete: true }), settings);
    expect(copy.settings).not.toHaveProperty("picks");
    expect(copy).toMatchObject({ entered: ["1", "2"], complete: true, draftId: id(1) });
    saveHandCopy(store, copy);
    expect(loadHandCopy(store)).toEqual(copy);
    saveHandCopy(store, null);
    expect(store.data[HAND]).toBe("");
  });
});

describe("the form's choices kept through sign-in", () => {
  const settings = (change: object) =>
    readKept({ settings: { ...DEFAULT_SETTINGS, ...change }, byHand: false })?.settings;

  it.each([
    ["teams", [8, 16], [7, 17, 9.5]],
    ["bench", [0, 12], [-1, 13]],
    ["flex", [0, 3], [-1, 4]],
    ["tePremium", [0.5, 1], [0.75, "1"]],
    ["budget", [100, 200, 300, 500, 1000], [150, "200"]],
    ["lineup", ["1qb", "sf", "2qb"], ["3qb", 1]],
    ["scoring", ["ppr", "half", "std"], ["full"]],
    ["draftType", ["snake", "auction"], ["third"]],
    ["kicker", [true, false], ["no"]],
  ] as const)("keeps every %s the form offers and no other", (field, good, bad) => {
    for (const value of good)
      expect(settings({ [field]: value })).toMatchObject({ [field]: value });
    for (const value of bad)
      expect(settings({ [field]: value })).toMatchObject({ [field]: DEFAULT_SETTINGS[field] });
  });

  it("keeps a spot only when the league has it", () => {
    expect(settings({ teams: 10, slot: 1 })?.slot).toBe(1);
    expect(settings({ teams: 10, slot: 10 })?.slot).toBe(10);
    expect(settings({ teams: 10, slot: 11 })?.slot).toBeNull();
    expect(settings({ teams: 10, slot: 0 })?.slot).toBeNull();
  });

  it("leaves a known spot alone by hand, and a random one alone without", () => {
    const form = { settings: { ...DEFAULT_SETTINGS, slot: 5 }, byHand: true };
    expect(readKept(form)).toMatchObject({ byHand: true, settings: { slot: 5 } });
    expect(readKept({ settings: DEFAULT_SETTINGS, byHand: false })?.settings.slot).toBeNull();
  });

  it("is this tab's storage when the browser has one", () => {
    expect(tabStore()).toBe(sessionStorage);
  });
});

describe("the league brought inside what practice takes", () => {
  it("changes nothing at the limits themselves, and says nothing", () => {
    for (const budget of LIMITS.budget) {
      const setup = { ...DEFAULT_SETUP, auction: true, budget };
      expect(settingsFromSetup(setup).budget).toBe(budget);
      expect(fitNotes(setup)).toEqual([]);
    }
  });

  it("sends a spot when it is known, a draft's kind, and no bench when there is none", () => {
    expect(settingsFromSetup({ ...DEFAULT_SETUP, slot: 0 }).slot).toBeNull();
    expect(settingsFromSetup({ ...DEFAULT_SETUP, slot: 3 }).slot).toBe(3);
    expect(settingsFromSetup({ ...DEFAULT_SETUP, auction: true }).draftType).toBe("auction");
    expect(settingsFromSetup({ ...DEFAULT_SETUP, auction: false }).draftType).toBe("snake");
    const none = cleanSetup({ slots: { QB: 1, RB: 2, WR: 2, TE: 1, DEF: 1 } });
    expect(settingsFromSetup(none).slots).not.toHaveProperty("BN");
    expect(fitNotes(none)).toEqual([]);
  });
});

type Seen = { url: string; method: string; body: unknown };

/** A client whose server gives one answer, and what it was asked. */
function asked(status: number, body?: unknown) {
  const seen: Seen[] = [];
  const fetch: PracticeFetch = (url, init) => {
    seen.push({
      url: url.replace(`${BASE}/api/v1/practice`, ""),
      method: init.method ?? "GET",
      body: init.body === undefined ? undefined : (JSON.parse(init.body) as unknown),
    });
    return Promise.resolve({
      status,
      json: () =>
        body === undefined ? Promise.reject(new Error("no body")) : Promise.resolve(body),
    });
  };
  return { seen, client: { fetch, baseUrl: BASE, token: "" } };
}

describe("each request says exactly what was asked", () => {
  const D = `/${id(1)}`;

  it.each([
    ["a state", (c) => practiceState(c, id(1)), { url: D, method: "GET" }],
    [
      "a pick",
      (c) => makePick(c, id(1), "9"),
      { url: `${D}/pick`, method: "POST", body: { playerId: "9" } },
    ],
    [
      "a pick by hand",
      (c) => makePick(c, id(1), "9", 4),
      { url: `${D}/pick`, method: "POST", body: { playerId: "9", pickNo: 4 } },
    ],
    ["an undo", (c) => undoPick(c, id(1)), { url: `${D}/undo`, method: "POST", body: {} }],
    [
      "an undo of a known pick",
      (c) => undoPick(c, id(1), 6),
      { url: `${D}/undo`, method: "POST", body: { lastPickNo: 6 } },
    ],
    ["the end", (c) => endPractice(c, id(1)), { url: D, method: "DELETE" }],
    ["the end of all by hand", (c) => endHandDrafts(c), { url: "/by-hand", method: "DELETE" }],
    [
      "a player put up",
      (c) => nominate(c, id(1), "9", 12),
      { url: `${D}/nominate`, method: "POST", body: { playerId: "9", maxBid: 12 } },
    ],
    [
      "a bid",
      (c) => placeBid(c, id(1), 7),
      { url: `${D}/bid`, method: "POST", body: { maxBid: 7 } },
    ],
    ["ESPN's leagues", (c) => espnLeagues(c), { url: "/espn-leagues", method: "GET" }],
    [
      "a followed draft",
      (c) => startFromDraft(c, "123", 4),
      { url: "/from-draft", method: "POST", body: { draftId: "123", slot: 4 } },
    ],
  ] as readonly [
    string,
    (c: ReturnType<typeof asked>["client"]) => Promise<unknown>,
    Partial<Seen>,
  ][])("%s", async (_name, send, expected) => {
    const { client, seen } = asked(200, { fine: true });
    expect(await send(client)).toEqual({ ok: true, value: { fine: true } });
    expect(seen).toEqual([{ body: undefined, ...expected }]);
  });

  it("asks for all players without a search, and never sends a very long one", async () => {
    const { client, seen } = asked(200, { players: [] });
    await playersLeft(client, id(1), "   ", null);
    expect(seen[0]?.url).toBe(`${D}/players?limit=80`);
    await playersLeft(client, id(1), "x".repeat(60), null);
    expect(new URL(seen[1]!.url, BASE).searchParams.get("q")).toBe("x".repeat(40));
  });

  it("reads an ended draft's empty answer as done", async () => {
    expect(await endPractice(asked(204).client, id(1))).toEqual({ ok: true, value: null });
  });

  it("says why a league's teams can't be read", async () => {
    const refused = await leagueTeams(asked(422, { detail: "Not a league" }).client, "1");
    expect(refused).toEqual({ ok: false, status: 422, message: "Not a league" });
  });
});

describe("what a refusal is told as", () => {
  it("has the server's own sentence where it wrote one for people", () => {
    expect(problemFor(403, "no")).toBe("Sign in to start your practice draft.");
    expect(problemFor(404, null)).toBe("That practice draft has ended. Start a new one.");
    for (const status of [429, 503]) {
      expect(problemFor(status, "Three drafts are open.")).toBe("Three drafts are open.");
      expect(problemFor(status, null)).toBe(BUSY);
    }
    expect(problemFor(500, "Traceback")).not.toContain("Traceback");
  });

  it("survives an answer that is not what was expected", async () => {
    const odd = await startPractice(asked(409, { detail: ["x"] }).client, DEFAULT_SETTINGS);
    expect(odd).toMatchObject({ ok: false, status: 409 });
    const none = await startPractice(asked(409).client, DEFAULT_SETTINGS);
    expect(none).toMatchObject({ ok: false, status: 409 });
    expect(await startPractice(asked(299, { a: 1 }).client, DEFAULT_SETTINGS)).toMatchObject({
      ok: true,
    });
    expect(await startPractice(asked(300, { a: 1 }).client, DEFAULT_SETTINGS)).toMatchObject({
      ok: false,
    });
  });

  it("says a followed draft is gone in its own words, and other refusals as they are", async () => {
    expect(await startFromDraft(asked(404, {}).client, "1", 1)).toMatchObject({
      status: 404,
      message: expect.stringMatching(/^We aren't following that draft any more/) as string,
    });
    expect(await startFromDraft(asked(409, { detail: "Full" }).client, "1", 1)).toMatchObject({
      message: "Full",
    });
  });

  it("keeps a draft while the hosting is off, and gives up on a server that never answers", async () => {
    const off = { status: "error", code: 404, message: "Application not found" };
    expect(await practiceState(asked(404, off).client, id(1))).toEqual({
      ok: false,
      status: 503,
      message: SERVER_OFF,
    });
    vi.useFakeTimers();
    try {
      const fetch: PracticeFetch = (_url, init) =>
        new Promise((_answer, fail) => {
          init.signal?.addEventListener("abort", () => fail(new Error("aborted")));
        });
      const waiting = practiceState({ fetch, baseUrl: BASE, token: "", timeoutMs: 50 }, id(1));
      await vi.advanceTimersByTimeAsync(51);
      expect(await waiting).toEqual({ ok: false, status: 0, message: UNREACHABLE });
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("what was typed or linked", () => {
  it("reads dollars up to the most and not past six digits", () => {
    expect(dollars("50", 50)).toBe(50);
    expect(dollars("1000000", 9_000_000)).toBeNull();
    for (const bad of ["$$5", "5 0", "5x", "x5"]) expect(dollars(bad, 50)).toBeNull();
  });

  it("carries a draft over only for a whole id and a real spot", () => {
    const feed = `espn-${"0f".repeat(16)}`;
    expect(carryOverAsk(`?from=${feed}&slot=1`)).toEqual({ from: feed, slot: 1 });
    expect(carryOverAsk(`?from=${feed}&slot=64`)).toEqual({ from: feed, slot: 64 });
    for (const bad of [`x${feed}`, `${feed}0`, "1".repeat(26), "12x"])
      expect(carryOverAsk(`?from=${bad}&slot=1`)).toBeNull();
    expect(carryOverAsk(`?from=${feed}&slot=1.5`)).toBeNull();
  });
});
