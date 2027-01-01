/** One ESPN league, one draft spot, scoring and name on every prep page (issue #993). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import type { JSX } from "preact";
import { useState } from "preact/hooks";
import { beforeAll, afterEach, describe, expect, it } from "vitest";

import { LeagueBar } from "../src/site/LeagueBar";
import {
  syncWithEspn,
  loadKnownEspn,
  mergeKnown,
  rememberSeen,
  setupFromKnown,
  wordsAfterFill,
  type EspnKnown,
} from "../src/site/espn-known";
import {
  DEFAULT_SETUP,
  hasSavedLeague,
  loadSetup,
  saveSetup,
  type LeagueSetup,
} from "../src/site/league-setup";
import { loadLeagueForm } from "../src/site/league-form-later";

// What "Change" opens is a script of its own: here before the page is drawn.
beforeAll(async () => void (await loadLeagueForm()));

afterEach(cleanup);

class Memory {
  data: Record<string, string> = {};
  getItem(key: string): string | null {
    return this.data[key] ?? null;
  }
  setItem(key: string, value: string): void {
    this.data[key] = value;
  }
}

const kept = (id: string, over: Record<string, unknown> = {}) => ({
  name: null,
  leagueId: id,
  season: 2027,
  readAt: "2027-08-01T00:00:00Z",
  teams: 12,
  slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 },
  guillotine: false,
  leagueKind: null,
  drafted: true,
  seasonOver: false,
  pictures: {},
  defenders: 0,
  ...over,
});

const practice = (id: string, over: Record<string, unknown> = {}) => ({
  leagueId: id,
  name: "Sunday League",
  season: 2027,
  teams: 12,
  draftType: "snake",
  yourTeam: "Me",
  draftSlot: 10,
  scoring: "half",
  tePremium: 0.5,
  passTd: 6,
  slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 },
  budget: null,
  ...over,
});

type Reads = { kept: unknown; practice: unknown };
const ok = (body: unknown) => Promise.resolve({ status: 200, json: () => Promise.resolve(body) });

function server(reads: () => Reads) {
  return ((url: string) => {
    if (url.endsWith("/api/v1/espn/leagues")) return ok(reads().kept);
    if (url.endsWith("/api/v1/practice/espn-leagues")) return ok(reads().practice);
    return Promise.resolve({ status: 404, json: () => Promise.resolve({}) });
  }) as never;
}

function bar(store: Memory, fetch: never, over: Partial<LeagueSetup> | null = null) {
  if (over !== null) saveSetup(store, { ...DEFAULT_SETUP, ...over });
  let current: LeagueSetup = loadSetup(store);
  function Held(): JSX.Element {
    const [setup, setSetup] = useState(current);
    return (
      <LeagueBar
        setup={setup}
        onChange={(next) => {
          current = next;
          setSetup(next);
        }}
        storage={store}
        serverUrl="https://otc.example"
        token=""
        fetch={fetch}
      />
    );
  }
  render(<Held />);
  return { now: () => current };
}

describe("merging the two reads", () => {
  it("takes name, spot and scoring from the practice read and the lineup from the waivers read", () => {
    const [one] = mergeKnown([kept("1", { slots: { QB: 1, BN: 3 } })], [practice("1")]);
    expect(one).toMatchObject({
      name: "Sunday League",
      draftSlot: 10,
      scoring: "half",
      auction: false,
    });
    expect(one?.slots).toEqual({ QB: 1, BN: 3 });
  });

  it("keeps a league only one read has, and drops a finished season", () => {
    const got = mergeKnown(
      [kept("1"), kept("2", { seasonOver: true, teams: null, slots: {} })],
      [practice("3")],
    );
    expect(got.map((l) => l.leagueId).sort()).toEqual(["1", "3"]);
    expect(got.find((l) => l.leagueId === "1")).toMatchObject({
      name: null,
      draftSlot: null,
      auction: null,
    });
  });

  it("reads an older server that leaves the newer fields out as not known, and ignores junk", () => {
    const old = {
      leagueId: "7",
      name: "Old",
      season: 2027,
      teams: 10,
      draftType: "snake",
      yourTeam: null,
    };
    const [one] = mergeKnown(
      [],
      [
        old,
        5,
        null,
        { leagueId: 9 },
        { ...practice("8"), draftSlot: "5", scoring: "weird", passTd: 5 },
      ],
    );
    expect(one).toMatchObject({ draftSlot: null, scoring: null, passTd: null, slots: {} });
    expect(mergeKnown([], "nope")).toEqual([]);
  });

  it("gives nothing, and never throws, when a read fails", async () => {
    const down = (() => Promise.reject(new Error("offline"))) as never;
    expect(await loadKnownEspn(down, "https://otc.example", "")).toEqual([]);
    const half = server(() => ({ kept: [kept("1")], practice: { detail: "nope" } }));
    expect((await loadKnownEspn(half, "https://otc.example", "")).map((l) => l.leagueId)).toEqual([
      "1",
    ]);
  });
});

describe("what a league fills in", () => {
  const known = (over: Partial<EspnKnown> = {}): EspnKnown => ({
    ...(mergeKnown([kept("1")], [practice("1")])[0] as EspnKnown),
    ...over,
  });

  it("takes ESPN's spot, scoring and name, and counts the scoring as read", () => {
    expect(setupFromKnown(known(), DEFAULT_SETUP)).toMatchObject({
      source: { kind: "espn", id: "1", name: "Sunday League" },
      teams: 12,
      slot: 10,
      scoring: "half",
      scoringChecked: true,
      tePremium: 0.5,
      passTd: 6,
      auction: false,
    });
  });

  it("never carries the last league's spot over, and leaves unread scoring to be checked", () => {
    const patch = setupFromKnown(known({ draftSlot: null, scoring: null, auction: null }), {
      ...DEFAULT_SETUP,
      slot: 5,
    });
    expect(patch).toMatchObject({ slot: 0, scoringChecked: false });
    expect(patch).not.toHaveProperty("scoring");
  });

  it("says the order isn't set, but not for an auction", () => {
    expect(wordsAfterFill(known({ draftSlot: null }))).toContain("Draft spot not set on ESPN yet");
    expect(wordsAfterFill(known({ draftSlot: null, auction: true }))).toBe("");
    expect(wordsAfterFill(known())).toBe("");
  });
});

describe("changes made on ESPN", () => {
  const known = (over: Partial<EspnKnown> = {}): EspnKnown => ({
    ...(mergeKnown([kept("1")], [practice("1", { draftSlot: 10 })])[0] as EspnKnown),
    ...over,
  });
  const setup: LeagueSetup = {
    ...DEFAULT_SETUP,
    teams: 12,
    slot: 5,
    scoring: "half",
    scoringChecked: true,
    tePremium: 0.5,
    passTd: 6,
    slots: kept("1").slots,
  };

  it("takes a moved draft spot and says it once", () => {
    const store = new Memory();
    rememberSeen(store, known({ draftSlot: 5 }));
    const got = syncWithEspn(store, known(), setup);
    expect(got.patch).toEqual({ slot: 10 });
    expect(got.lines).toEqual(["Your draft spot changed on ESPN: was 5, now 10."]);
    rememberSeen(store, known());
    expect(syncWithEspn(store, known(), { ...setup, slot: 10 }).lines).toEqual([]);
  });

  it("keeps a spot the person typed after ESPN's last word", () => {
    const store = new Memory();
    rememberSeen(store, known());
    expect(syncWithEspn(store, known(), { ...setup, slot: 4 }).patch).toEqual({});
  });

  it("is not fooled by a read that failed in between (the practice copy missing)", () => {
    const store = new Memory();
    rememberSeen(store, known()); // ESPN says 10
    const waiversOnly = mergeKnown([kept("1")], [])[0] as EspnKnown;
    rememberSeen(store, waiversOnly); // a visit without the practice copy: remembers nothing
    expect(syncWithEspn(store, waiversOnly, { ...setup, slot: 4 })).toEqual({
      patch: {},
      lines: [],
    });
    // ESPN says 10 again: the 4 typed here stays.
    expect(syncWithEspn(store, known(), { ...setup, slot: 4 }).patch).toEqual({});
  });

  it("always takes ESPN's spot while the page has none", () => {
    const store = new Memory();
    rememberSeen(store, known());
    const got = syncWithEspn(store, known(), { ...setup, slot: 0 });
    expect(got.patch).toEqual({ slot: 10 });
    expect(got.lines).toEqual(["ESPN has your draft spot: 10."]);
  });

  it("does not say 'changed on ESPN' when ESPN had said nothing before", () => {
    const got = syncWithEspn(new Memory(), known(), setup);
    expect(got.lines).toContain("ESPN has your draft spot: 10. It was 5 here.");
    expect(got.lines.join(" ")).not.toMatch(/changed on ESPN: was 5/);
  });

  it("tells size and scoring changes, and never treats an unread value as a change", () => {
    const store = new Memory();
    rememberSeen(store, known({ teams: 10, scoring: "ppr", draftSlot: 10 }));
    const here = { ...setup, teams: 10, scoring: "ppr" as const, slot: 10 };
    expect(syncWithEspn(store, known(), here).lines).toEqual([
      "Your league's size changed on ESPN: was 10, now 12.",
      "Your league's scoring changed on ESPN: was PPR, now half PPR.",
    ]);
    const waiversOnly = mergeKnown([kept("1")], [])[0] as EspnKnown;
    expect(syncWithEspn(store, waiversOnly, setup).lines).toEqual([]);
  });

  it("counts a league saved with 'check this' as read, and takes its name, without a word", () => {
    const store = new Memory();
    const old: LeagueSetup = {
      ...setup,
      scoringChecked: false,
      slot: 10,
      source: { kind: "espn", id: "1" },
    };
    const got = syncWithEspn(store, known(), old);
    expect(got.patch).toMatchObject({ scoringChecked: true, source: { name: "Sunday League" } });
    expect(got.lines).toEqual([]);
  });

  it("brings 'check this' back when ESPN's scoring fits none of the three", () => {
    const store = new Memory();
    rememberSeen(store, known());
    const got = syncWithEspn(store, known({ scoring: null }), { ...setup, slot: 10 });
    expect(got.patch).toEqual({ scoringChecked: false });
    expect(got.lines[0]).toContain("fits none of PPR, half PPR or standard");
  });

  it("follows a draft type, lineup and bonuses ESPN changed, and a withdrawn order", () => {
    const store = new Memory();
    rememberSeen(store, known());
    const here = { ...setup, slot: 10 };
    const superflex = { QB: 1, RB: 2, WR: 2, TE: 1, SUPER_FLEX: 1, BN: 6 };
    const changed = syncWithEspn(
      store,
      known({
        auction: true,
        draftSlot: null,
        slots: superflex,
        tePremium: 1,
        passTd: 4,
        budget: 200,
      }),
      here,
    );
    expect(changed.patch).toMatchObject({
      auction: true,
      slots: superflex,
      tePremium: 1,
      passTd: 4,
      slot: 0,
    });
    expect(changed.lines).toEqual([
      "Your league's draft type changed on ESPN: it is an auction.",
      "Your league's lineup changed on ESPN.",
    ]);
    const withdrawn = syncWithEspn(store, known({ draftSlot: null }), here);
    expect(withdrawn.patch).toEqual({ slot: 0 });
    expect(withdrawn.lines).toEqual([
      "ESPN no longer has a draft order, so your draft spot isn't known now.",
    ]);
  });

  it("keeps a spot typed over ESPN's, when ESPN withdraws its own order", () => {
    const store = new Memory();
    rememberSeen(store, known());
    const got = syncWithEspn(store, known({ draftSlot: null }), { ...setup, slot: 4 });
    expect(got.patch).toEqual({});
  });

  it("keeps a snake draft typed over ESPN's auction, and its spot, on every visit", () => {
    const store = new Memory();
    const auction = known({ auction: true, draftSlot: null, budget: 200 });
    rememberSeen(store, auction);
    const typed = { ...setup, auction: false, slot: 4 };
    expect(syncWithEspn(store, auction, typed)).toEqual({ patch: {}, lines: [] });
  });

  it("says what was taken, not 'changed', when nothing was remembered of the lineup or draft type", () => {
    const superflex = { QB: 1, RB: 2, WR: 2, TE: 1, SUPER_FLEX: 1, BN: 6 };
    const got = syncWithEspn(
      new Memory(),
      known({ slots: superflex, auction: true, draftSlot: null }),
      {
        ...setup,
        slot: 0,
      },
    );
    expect(got.lines).toContain("Your lineup now matches ESPN's.");
    expect(got.lines).toContain("ESPN has this league as an auction.");
    expect(got.lines.join(" ")).not.toContain("changed on ESPN");
  });

  it("says nothing of the draft spot for an auction", () => {
    const got = syncWithEspn(new Memory(), known({ auction: true, draftSlot: null }), {
      ...setup,
      auction: true,
      slot: 0,
    });
    expect(got.lines.join(" ")).not.toContain("draft spot");
  });
});

describe("the leagues the pages may use", () => {
  it("never lists a finished season, with either copy", () => {
    expect(mergeKnown([kept("1", { seasonOver: true })], [practice("1")])).toEqual([]);
  });

  it("treats a spot past the size the pages use as not known", () => {
    const [big] = mergeKnown(
      [kept("1", { teams: 18 })],
      [practice("1", { teams: 18, draftSlot: 18 })],
    );
    expect(big?.draftSlot).toBeNull();
    const [fits] = mergeKnown(
      [kept("1", { teams: 18 })],
      [practice("1", { teams: 18, draftSlot: 16 })],
    );
    expect(fits?.draftSlot).toBe(16);
  });
});

describe("the bar on a page", () => {
  it("uses the only ESPN league on a first visit, without a press", async () => {
    const store = new Memory();
    expect(hasSavedLeague(store)).toBe(false);
    const { now } = bar(
      store,
      server(() => ({ kept: [kept("1")], practice: [practice("1")] })),
    );
    await waitFor(() => expect(now().source.kind).toBe("espn"));
    expect(now()).toMatchObject({ teams: 12, slot: 10, scoring: "half", scoringChecked: true });
    // The row names it; nothing more is said.
    expect(screen.getByText("Sunday League")).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
    expect(hasSavedLeague(store)).toBe(true);
  });

  it("does not choose between two leagues", async () => {
    const store = new Memory();
    const { now } = bar(
      store,
      server(() => ({ kept: [kept("1"), kept("2")], practice: [practice("1"), practice("2")] })),
    );
    await new Promise((r) => setTimeout(r, 20));
    expect(now().source.kind).toBe("typed");
    expect(screen.queryByText("Use my ESPN league")).toBeNull();
  });

  it("keeps settings the person typed, and offers the only league", async () => {
    const store = new Memory();
    const { now } = bar(
      store,
      server(() => ({ kept: [kept("1")], practice: [practice("1")] })),
      { teams: 8, slot: 3 },
    );
    fireEvent.click(await screen.findByRole("button", { name: "1 to do" }));
    fireEvent.click(screen.getByRole("button", { name: "Use my ESPN league" }));
    expect(screen.getByRole("status").textContent).toBe("Using your ESPN league Sunday League.");
    expect(now()).toMatchObject({ teams: 12, slot: 10 });
  });

  it("takes a draft spot ESPN moved, and says so", async () => {
    const store = new Memory();
    let spot = 5;
    const fetch = server(() => ({
      kept: [kept("1")],
      practice: [practice("1", { draftSlot: spot })],
    }));
    bar(store, fetch);
    await waitFor(() => expect(loadSetup(store).slot).toBe(5));
    cleanup();
    spot = 10;
    const { now } = bar(store, fetch);
    await waitFor(() => expect(now().slot).toBe(10));
    expect(screen.getByText("Your draft spot changed on ESPN: was 5, now 10.")).toBeTruthy();
  });

  it("keeps what is saved when the read fails, with no error shown", async () => {
    const store = new Memory();
    const down = (() => Promise.reject(new Error("offline"))) as never;
    const { now } = bar(store, down, { teams: 8, slot: 3 });
    await new Promise((r) => setTimeout(r, 20));
    expect(now()).toMatchObject({ teams: 8, slot: 3 });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows a league that has no draft order as not set, and an auction as having no spot", async () => {
    const store = new Memory();
    bar(
      store,
      server(() => ({ kept: [kept("1")], practice: [practice("1", { draftSlot: null })] })),
    );
    await waitFor(() => expect(loadSetup(store).source.kind).toBe("espn"));
    // The list on the Draft page says so (left-to-do); here the row leads there.
    await screen.findByRole("link", { name: /to do$|All set/ });
    expect(screen.queryByText(/pick 0|spot 0/)).toBeNull();
    cleanup();
    const auction = new Memory();
    bar(
      auction,
      server(() => ({
        kept: [kept("1")],
        practice: [practice("1", { draftSlot: null, draftType: "auction", budget: 200 })],
      })),
    );
    await waitFor(() => expect(loadSetup(auction).auction).toBe(true));
    expect(screen.queryByText(/hasn't set the draft order/)).toBeNull();
  });

  it("keeps what the person sets while the first read is on its way", async () => {
    const store = new Memory();
    let release = (): void => {};
    const gate = new Promise<void>((r) => (release = r));
    const reads = { kept: [kept("1")], practice: [practice("1")] };
    const inner = server(() => reads);
    const slow = ((url: string, init: unknown) =>
      gate.then(() => (inner as (u: string, i: unknown) => unknown)(url, init))) as never;
    const { now } = bar(store, slow);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "8" } });
    release();
    await screen.findByRole("button", { name: "1 to do" });
    expect(now().teams).toBe(8);
    expect(now().source.kind).toBe("typed");
  });

  it("fills in a league named on the League page whole, not value by value", async () => {
    const store = new Memory();
    const { now } = bar(
      store,
      server(() => ({ kept: [kept("424242")], practice: [practice("424242", { draftSlot: 10 })] })),
      {
        source: { kind: "espn", id: "424242" },
        settingsRead: false,
        slot: 5,
        auction: true,
        tePremium: 2,
      },
    );
    await waitFor(() => expect(now().settingsRead).toBe(true));
    expect(now()).toMatchObject({ slot: 10, auction: false, tePremium: 0.5, scoring: "half" });
    expect(screen.queryByText(/settings were not read/)).toBeNull();
  });

  it("clears 'check this' on a league saved by the earlier version, and names it", async () => {
    const store = new Memory();
    const { now } = bar(
      store,
      server(() => ({ kept: [kept("1")], practice: [practice("1")] })),
      {
        source: { kind: "espn", id: "1" },
        scoringChecked: false,
        scoring: "half",
        slot: 10,
        teams: 12,
      },
    );
    await waitFor(() => expect(now().scoringChecked).toBe(true));
    expect(now().source).toEqual({ kind: "espn", id: "1", name: "Sunday League" });
  });
});
