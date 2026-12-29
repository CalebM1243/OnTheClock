/** The Draft page after the draft (#1446): the record kept on the device, and the card. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { EspnLeagueKept } from "../src/core/api.gen";
import type { LiveMessage, ReportMessage } from "../src/core/messages";
import { App, type AppProps } from "../src/dashboard/app";
import {
  DRAFT_RECORD_KEY,
  loadDraftRecord,
  RECORD_MOST,
  RECORDS_KEPT,
  saveDraftRecord,
  whoKey,
  type DraftRecord,
} from "../src/dashboard/draft-record-store";
import { DraftRecordCard } from "../src/dashboard/DraftRecordCard";
import { weekPlayed } from "../src/dashboard/draft-night";
import type { TextStore } from "../src/dashboard/remembered";
import { demoDraftReport, demoMessages } from "../src/demo/scenario";
import { rememberDrafted } from "../src/league/drafted-leagues";
import { savePlatform } from "../src/league/load";
import { forgetOnDevice } from "../src/site/sign-out";
import { demo } from "./helpers";

const MINE = "1180000000000000001";
const OTHER = "1180000000000000002";
/** A Sunday in November: the season is well under way. */
const NOW = new Date(2027, 10, 14, 12).getTime();

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const picks = (count: number) =>
  Array.from({ length: count }, (_, i) => ({
    at: `${i + 1}.03`,
    id: `sleeper:${100 + i}`,
    name: `Player Number${i + 1}`,
    pos: "RB",
    team: "DET",
  }));

const record = (extra: Partial<DraftRecord> = {}): DraftRecord => ({
  league: `sleeper:${MINE}`,
  season: "2027",
  who: "",
  draftId: "900001",
  grade: "A-",
  tone: "a",
  place: 1,
  teams: 12,
  notes: [],
  picks: picks(14),
  ...extra,
});

const nothing = (): undefined => undefined;

function open(
  store: Store,
  status: "drafted" | "over" = "drafted",
  props: Partial<AppProps> = {},
): void {
  render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      leagueId={MINE}
      leagueUser="me"
      readLeague={() =>
        Promise.resolve({
          state: { kind: status },
          name: "Sunday Lights",
          draftSlot: null,
          draftedId: "900001",
        })
      }
      loadLeagues={() => Promise.resolve({ kind: "ok", leagues: [] })}
      createClient={() => ({
        start: nothing,
        retry: nothing,
        stop: nothing,
        online: nothing,
        offline: nothing,
      })}
      {...props}
    />,
  );
}

const card = () => screen.findByRole("heading", { name: "Sunday Lights" });
const tiles = () =>
  [...document.querySelectorAll(".otd-tiles a")].map((a) => a.getAttribute("href"));
const grade = () => screen.queryByRole("link", { name: "See your draft's grade" });
const turnedOut = () => screen.queryByRole("link", { name: "How your draft turned out" });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the card after the draft", () => {
  it("shows the grade as given, the place, five faces and every pick", async () => {
    const store = new Store();
    saveDraftRecord(store, record({ notes: ["There are no 2027 projections yet."] }));
    open(store);
    await card();
    await screen.findByText("1st of 12");
    expect(screen.getByText("Your draft is done")).toBeTruthy();
    expect(screen.getByText("in the power ranking")).toBeTruthy();
    expect(screen.getByRole("img", { name: "Draft grade A-" }).textContent).toBe("A-");
    expect(document.querySelectorAll(".otd-faces li")).toHaveLength(5);
    expect(document.querySelectorAll(".otd-faces li")[0]?.textContent).toContain("1.03");
    expect(document.querySelectorAll(".otd-every li")).toHaveLength(14);
    expect(screen.getByRole("link", { name: "See your week" })).toBeTruthy();
    expect(screen.getByText(/uses the same projections as the advice/)).toBeTruthy();
    expect(screen.getByText("There are no 2027 projections yet.")).toBeTruthy();
    expect(turnedOut()).toBeNull();
    expect(tiles()).toEqual([]);
  });

  it("opens a pick's view from a face and from every pick, asking no server", async () => {
    render(<DraftRecordCard record={record()} name="Mine" over={false} />);
    const asked = vi.fn(() => Promise.reject(new Error("the view must not ask")));
    vi.stubGlobal("fetch", asked);
    const buttons = screen.getAllByRole("button", { name: "Player Number1, player details" });
    expect(buttons).toHaveLength(2);
    for (const button of buttons) {
      fireEvent.click(button);
      const sheet = await waitFor(() => screen.getByRole("dialog"));
      expect(sheet.querySelector(".otv-tile")?.textContent).toContain("1.03");
      fireEvent.click(within(sheet).getByRole("button", { name: "Close" }));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    }
    expect(asked).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("keeps the grade over the season recap once the season is over", async () => {
    const store = new Store();
    saveDraftRecord(store, record());
    open(store, "over");
    await screen.findByText("This season is over");
    expect(screen.getByRole("link", { name: "See the season recap" })).toBeTruthy();
  });

  it("without a record (another device, or left early) links Draft vs reality", async () => {
    open(new Store());
    await card();
    await screen.findByText("Your draft is done");
    expect(turnedOut()?.getAttribute("href")).toBe(`/app/league/#draft/sleeper/${MINE}/me`);
    expect(screen.queryByRole("img", { name: /Draft grade/ })).toBeNull();
  });

  it("has no such link before week 1 is played", async () => {
    vi.setSystemTime(new Date(2027, 7, 29, 12));
    open(new Store());
    await screen.findByText("Your draft is done");
    expect(turnedOut()).toBeNull();
    expect(grade()?.getAttribute("href")).toBe("/app/?draft=900001");
  });

  it.each([
    ["no draft named", {}],
    [
      "a dynasty league, whose rookie draft has no grade",
      { draftedId: "9", leagueKind: "dynasty" },
    ],
    ["a season that is over", { draftedId: "9", state: { kind: "over" } }],
  ] as const)("has no way to a grade with %s", async (_what, extra) => {
    vi.setSystemTime(new Date(2027, 7, 29, 12));
    const league = { state: { kind: "drafted" }, name: "Sunday Lights", draftSlot: null } as const;
    open(new Store(), "drafted", { readLeague: () => Promise.resolve({ ...league, ...extra }) });
    await card();
    expect(grade()).toBeNull();
    expect(document.querySelector("span.otd-turnout")).toBeNull();
  });

  it("gives way to the grade itself, and to how the draft turned out", async () => {
    vi.setSystemTime(new Date(2027, 7, 29, 12));
    const store = new Store();
    saveDraftRecord(store, record());
    open(store);
    await screen.findByRole("img", { name: "Draft grade A-" });
    expect(grade()).toBeNull();
    cleanup();
    vi.setSystemTime(NOW);
    open(new Store());
    await card();
    await waitFor(() => expect(turnedOut()).not.toBeNull());
    expect(grade()).toBeNull();
  });

  it("keeps the line's room while a league seen in season is read again", async () => {
    vi.setSystemTime(new Date(2027, 7, 29, 12));
    const store = new Store();
    rememberDrafted(store, MINE);
    open(store, "drafted", { readLeague: () => new Promise(nothing) });
    await screen.findByText("Your draft is done");
    expect(grade()).toBeNull();
    expect(document.querySelector("span.otd-turnout")?.getAttribute("aria-hidden")).toBe("true");
  });

  it.each([
    ["another league", { league: `sleeper:${OTHER}` }],
    ["another draft of this league", { draftId: "900009" }],
    ["another account", { who: whoKey("someone@example.com") }],
  ])("doesn't show the record of %s", async (_what, extra) => {
    const store = new Store();
    saveDraftRecord(store, record(extra));
    open(store, "drafted", {
      loadAccount: () => Promise.resolve({ google: true, signedIn: false, email: null }),
    });
    await screen.findByText("Your draft is done");
    expect(screen.queryByRole("img", { name: /Draft grade/ })).toBeNull();
  });

  it.each([
    ["after", "2027-09-01T00:00:00Z", true],
    ["before", "2027-08-20T00:00:00Z", false],
  ])("an ESPN draft that ended %s the league was read", async (_when, ended, shown) => {
    const store = new Store();
    savePlatform(store, "espn");
    const at = Date.parse(ended);
    saveDraftRecord(store, record({ league: "espn:77", draftId: "espn-x", at }));
    const kept: EspnLeagueKept = {
      pictures: {},
      leagueKind: null,
      leagueId: "77",
      name: "Work",
      season: 2027,
      drafted: false,
      seasonOver: false,
      teams: 12,
      slots: {},
      guillotine: false,
      readAt: "2027-08-25T00:00:00Z",
    };
    open(store, "drafted", {
      leagueId: null,
      loadEspn: () => Promise.resolve({ kind: "ok", leagues: [kept] }),
    });
    await screen.findByRole("heading", { name: "Work" });
    if (shown) await screen.findByRole("img", { name: /Draft grade/ });
    expect(screen.queryByRole("img", { name: /Draft grade/ }) !== null).toBe(shown);
  });

  it("keeps when the draft was first kept", () => {
    const store = new Store();
    saveDraftRecord(store, record({ at: 5 }));
    saveDraftRecord(store, record());
    expect(loadDraftRecord(store, { league: `sleeper:${MINE}`, who: "" })?.at).toBe(5);
  });

  it.each([
    [2027, true],
    [2028, false],
  ])("for an ESPN league read for %i, a 2027 record shows: %s", async (season, shown) => {
    const store = new Store();
    savePlatform(store, "espn");
    saveDraftRecord(store, record({ league: "espn:77", draftId: "espn-x" }));
    const kept: EspnLeagueKept = {
      pictures: {},
      leagueKind: null,
      leagueId: "77",
      name: "Work",
      season,
      drafted: true,
      seasonOver: false,
      teams: 12,
      slots: {},
      guillotine: false,
      readAt: "2027-09-01T00:00:00Z",
    };
    open(store, "drafted", {
      leagueId: null,
      loadEspn: () => Promise.resolve({ kind: "ok", leagues: [kept] }),
    });
    await screen.findByRole("heading", { name: "Work" });
    await waitFor(() =>
      expect(screen.queryByRole("img", { name: /Draft grade/ }) !== null).toBe(shown),
    );
    // ESPN names no draft that could be opened.
    expect(grade()).toBeNull();
  });
});

describe("the record", () => {
  it("is under 3 kB, one per league, the newest few", () => {
    const store = new Store();
    saveDraftRecord(store, record({ picks: picks(60) }));
    const kept = loadDraftRecord(store, { league: `sleeper:${MINE}`, who: "" });
    expect(JSON.stringify(kept).length).toBeLessThanOrEqual(RECORD_MOST);
    expect(kept?.picks[0]?.at).toBe("1.03");
    for (let i = 0; i < 6; i++) saveDraftRecord(store, record({ league: `sleeper:${i}` }));
    expect(JSON.parse(store.getItem(DRAFT_RECORD_KEY) ?? "[]")).toHaveLength(RECORDS_KEPT);
  });

  it("is the league's newest draft: a second one takes the place of the first", () => {
    const store = new Store();
    saveDraftRecord(store, record({ league: "sleeper:1" }));
    saveDraftRecord(store, record());
    saveDraftRecord(store, record({ season: "2028", draftId: "900002", grade: "B" }));
    const kept = loadDraftRecord(store, { league: `sleeper:${MINE}`, who: "" });
    expect([kept?.season, kept?.grade]).toEqual(["2028", "B"]);
    expect(loadDraftRecord(store, { league: "sleeper:1", who: "" })?.grade).toBe("A-");
  });

  it.each<[string, object]>([
    ["no name of a league", { league: null }],
    ["a grade that is a story", { grade: "excellent" }],
    ["a tone of no color", { tone: "z" }],
    ["a place of nothing", { place: 0 }],
    ["more teams than a league has", { teams: 65 }],
    ["notes that are no words", { notes: [5] }],
    ["one odd pick among good ones", { picks: [...picks(2), { ...picks(1)[0], name: 7 }] }],
    ["a pick that is nobody", { picks: [null] }],
    ["a pick with no team said", { picks: [{ ...picks(1)[0], team: undefined }] }],
  ])("is not shown with %s, and leaves the other leagues' alone", (_, odd) => {
    const store = new Store();
    const other = record({ league: "sleeper:1", place: 12, teams: 64 });
    store.setItem(DRAFT_RECORD_KEY, JSON.stringify([{ ...record(), ...odd }, "x", other]));
    expect(loadDraftRecord(store, { league: `sleeper:${MINE}`, who: "" })).toBeNull();
    expect(loadDraftRecord(store, { league: "sleeper:1", who: "" })?.place).toBe(12);
  });

  it("goes at sign-out", () => {
    const store = new Store();
    saveDraftRecord(store, record());
    forgetOnDevice(store);
    expect(loadDraftRecord(store, { league: `sleeper:${MINE}`, who: "" })).toBeNull();
  });

  it("is nothing, without an error, when storage is blocked, full or odd", () => {
    const blocked: TextStore = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("full");
      },
    };
    expect(() => saveDraftRecord(blocked, record())).not.toThrow();
    expect(loadDraftRecord(blocked, { league: `sleeper:${MINE}`, who: "" })).toBeNull();
    const store = new Store();
    store.setItem(DRAFT_RECORD_KEY, '[{"league":5},null]');
    expect(loadDraftRecord(store, { league: `sleeper:${MINE}`, who: "" })).toBeNull();
  });

  it("names an account without keeping its email", () => {
    expect(whoKey("A@Example.com")).toBe(whoKey("a@example.com"));
    expect(whoKey("a@example.com")).toMatch(/^[0-9a-f]{1,8}$/);
    expect(whoKey(null)).toBe("");
  });

  it("counts week 1 as played from its Tuesday to the end of February", () => {
    expect(weekPlayed(new Date(2027, 8, 9, 20).getTime())).toBe(false);
    expect(weekPlayed(new Date(2027, 8, 15).getTime())).toBe(true);
    expect(weekPlayed(new Date(2028, 0, 15).getTime())).toBe(true);
    expect(weekPlayed(new Date(2028, 2, 15).getTime())).toBe(false);
  });
});

describe("following a draft to its end", () => {
  const TOKEN = "league-token-0123456789";
  const kept = (store: Store): DraftRecord[] =>
    JSON.parse(store.getItem(DRAFT_RECORD_KEY) ?? "[]") as DraftRecord[];

  async function follow(
    change: { slot?: number | null; leagueId?: string | null; report?: boolean } = {},
  ) {
    const { slot = 7 } = change;
    const store = new Store();
    store.setItem(
      "ontheclock.dashboard.v1",
      JSON.stringify({ token: TOKEN, slots: slot === null ? {} : { "900001": slot } }),
    );
    let feed: ((message: LiveMessage | ReportMessage) => void) | undefined;
    render(
      <App
        serverUrl="https://draft.example"
        storage={store}
        draftFromAddress="900001"
        createClient={(options) => {
          feed = (message) => options.onMessage(message);
          return {
            start: nothing,
            retry: nothing,
            stop: nothing,
            online: nothing,
            offline: nothing,
          };
        }}
      />,
    );
    await waitFor(() => expect(feed).toBeDefined());
    const [live] = demoMessages(demo());
    const context = {
      ...live.snapshot.context,
      draftId: "900001",
      ...(change.leagueId === undefined ? {} : { leagueId: change.leagueId }),
    };
    const snapshot = { ...live.snapshot, context, status: "complete" as const, onTheClock: null };
    const report = demoDraftReport();
    feed?.({ ...live, feed: "finished", snapshot });
    if (change.report !== false) {
      feed?.({ ...report, report: { ...report.report, draftId: "900001" } });
    }
    return { store, snapshot, report };
  }

  it("keeps the team chosen: grade, place and picks", async () => {
    const { store, snapshot, report } = await follow();
    await waitFor(() => expect(kept(store)).toHaveLength(1));
    const [mine] = kept(store);
    const team = report.report.teams.find((t) => t.slot === 7);
    const roster = snapshot.teams.find((t) => t.managerId === team?.managerId)?.entries ?? [];
    expect(mine).toMatchObject({
      league: `sleeper:${snapshot.context.leagueId}`,
      grade: team?.grade,
      place: team?.powerRank,
      teams: report.report.teams.length,
      draftId: "900001",
    });
    expect(mine?.picks).toHaveLength(roster.length);
    expect(mine?.picks[0]?.at).toMatch(/^1\.\d\d$/);
  });

  it.each([
    ["left before the end (no report yet)", { report: false }],
    ["a mock or practice draft, of no league", { leagueId: null }],
    ["no team chosen", { slot: null }],
  ])("keeps nothing: %s", async (_what, change) => {
    const { store } = await follow(change);
    await new Promise((done) => setTimeout(done, 50));
    expect(kept(store)).toHaveLength(0);
  });
});
