/** One ESPN league, one draft spot, scoring and name on every prep page (issue #993). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import type { JSX } from "preact";
import { useState } from "preact/hooks";
import { afterEach, describe, expect, it } from "vitest";

import { LeagueBar } from "../src/site/LeagueBar";
import {
  changesOnEspn,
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
  leagueId: id,
  season: 2027,
  readAt: "2027-08-01T00:00:00Z",
  teams: 12,
  slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 },
  guillotine: false,
  seasonOver: false,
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
  const known = mergeKnown([kept("1")], [practice("1", { draftSlot: 10 })])[0] as EspnKnown;
  const setup: LeagueSetup = { ...DEFAULT_SETUP, teams: 12, slot: 5, scoring: "half" };

  it("takes a moved draft spot and says it once", () => {
    const store = new Memory();
    rememberSeen(store, { ...known, draftSlot: 5 });
    const got = changesOnEspn(store, known, setup);
    expect(got.patch).toEqual({ slot: 10 });
    expect(got.lines).toEqual(["Your draft spot changed on ESPN: was 5, now 10."]);
    rememberSeen(store, known);
    expect(changesOnEspn(store, known, { ...setup, slot: 10 }).lines).toEqual([]);
  });

  it("keeps a spot the person typed after ESPN's last word", () => {
    const store = new Memory();
    rememberSeen(store, known);
    expect(changesOnEspn(store, known, setup).lines).toEqual([]);
  });

  it("tells size and scoring changes, and never treats an unread value as a change", () => {
    const store = new Memory();
    rememberSeen(store, { ...known, teams: 10, scoring: "ppr" });
    const got = changesOnEspn(store, known, { ...setup, teams: 10, scoring: "ppr", slot: 10 });
    expect(got.lines).toEqual([
      "Your league's size changed on ESPN: was 10, now 12.",
      "Your league's scoring changed on ESPN: was PPR, now half PPR.",
    ]);
    const unread = { ...known, draftSlot: null, scoring: null };
    expect(changesOnEspn(store, unread, setup).lines).toEqual([]);
  });

  it("says the spot is found when none was known", () => {
    expect(changesOnEspn(new Memory(), known, { ...setup, slot: 0 }).lines).toEqual([
      "ESPN has your draft spot: 10.",
    ]);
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
    expect(screen.getByText(/Using your ESPN league Sunday League/)).toBeTruthy();
    expect(screen.getByText(/pick 10 · Sunday League/)).toBeTruthy(); // the bar's line
    expect(screen.getAllByText(/Sunday League/).length).toBeGreaterThan(0);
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
    fireEvent.click(await screen.findByRole("button", { name: "Use my ESPN league" }));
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
    expect(await screen.findByText(/Draft spot not set on ESPN yet/)).toBeTruthy();
    cleanup();
    const auction = new Memory();
    bar(
      auction,
      server(() => ({
        kept: [kept("1")],
        practice: [practice("1", { draftSlot: null, draftType: "auction", budget: 200 })],
      })),
    );
    await screen.findByText(/Using your ESPN league/);
    expect(screen.queryByText(/Draft spot not set/)).toBeNull();
  });
});
