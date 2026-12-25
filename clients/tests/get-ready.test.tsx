/** The "Get ready" list on the Prep board (issue #998): what is done and what is left. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import { App } from "../src/dashboard/app";
import { KeepersApp } from "../src/keepers/KeepersApp";
import { readDraftReadings, type Readings } from "../src/site/draft-reading";
import { GetReady, leftOf } from "../src/site/GetReady";
import { GetReadyLineLater } from "../src/site/GetReadyLine";
import { DEFAULT_SETUP, lineupOf, saveSetup, type LeagueSetup } from "../src/site/league-setup";
import {
  READY_KEY,
  changedSince,
  dateWords,
  leagueKey,
  loadReady,
  printedFor,
  readyList,
  rememberFacts,
  rememberPracticeDone,
  rememberPracticeStart,
  rememberPrinted,
  type Facts,
  type ReadyInput,
} from "../src/site/ready";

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

const DAY = 86_400_000;
const NOW = Date.UTC(2027, 7, 20, 15, 0); // Fri 20 Aug 2027
const DRAFT = Date.UTC(2027, 7, 28, 0, 0); // Sat 28 Aug, 7 PM Chicago
const TZ = "America/Chicago";

const espn: LeagueSetup = {
  ...DEFAULT_SETUP,
  source: { kind: "espn", id: "111", name: "Sunday League" },
  platform: "espn",
  teams: 12,
  slot: 10,
  scoring: "half",
};
const facts = (over: Partial<Facts> = {}): Facts => ({
  dateMs: DRAFT,
  readAt: NOW - 2 * DAY,
  drafted: false,
  ...over,
});
/** A sheet printed `at` for `setup`, as the sheet page records it. */
const printedNow = (setup: LeagueSetup, f: Facts | undefined, at: number) =>
  printedFor(
    {
      teams: setup.teams,
      scoring: setup.scoring,
      lineup: lineupOf(setup.slots),
      auction: setup.auction,
    },
    setup.slot,
    f,
    at,
  );

function input(over: Partial<ReadyInput> = {}): ReadyInput {
  return {
    setup: espn,
    facts: facts(),
    printed: undefined,
    practicedAt: undefined,
    now: NOW,
    timeZone: TZ,
    ...over,
  };
}

const marks = (i: ReadyInput): string[] => readyList(i).items.map((x) => `${x.mark}:${x.text}`);
const allDone = (): ReadyInput =>
  input({
    printed: printedNow(espn, facts(), NOW - DAY),
    practicedAt: NOW - 3 * DAY,
  });

describe("the list", () => {
  it("with nothing done says what to do first and shows the date in the reader's time zone", () => {
    const list = readyList(input({ facts: undefined }));
    expect(list.done).toBe(false);
    expect(list.date).toBe(""); // never read here: no date is claimed, and nothing is counted
    expect(list.checked).toBe(false);
    expect(marks(input({ facts: undefined }))).toEqual([
      expect.stringMatching(/^todo:No read of this league from ESPN yet/),
      "done:Scoring and lineup set: half PPR",
      "done:Your draft spot: pick 10 of 12",
      "todo:No finished practice draft yet from pick 10.",
      "todo:Cheat sheet not printed yet.",
    ]);
    expect(readyList(input()).date).toBe("Your draft: Fri, Aug 27, 7:00 PM CDT (in 7 days)");
  });

  it("is done when the league was read, the spot known, a practice finished and the sheet printed", () => {
    const list = readyList(allDone());
    expect(list.done).toBe(true);
    expect(list.items.every((i) => i.mark === "done")).toBe(true);
    expect(list.items.map((i) => i.text)).toContain("Cheat sheet printed yesterday");
    expect(list.items.map((i) => i.text)).toContain("League read from ESPN 2 days ago");
  });

  it("does not tick what can't be known: no spot, scoring not checked, a league not read", () => {
    const items = marks(
      input({
        setup: { ...espn, slot: 0, scoringChecked: false },
        facts: undefined,
      }),
    );
    expect(items.some((m) => m.startsWith("todo:Your draft spot isn't set"))).toBe(true);
    expect(items.some((m) => m.startsWith("todo:Scoring isn't confirmed"))).toBe(true);
    expect(readyList(input({ setup: { ...espn, settingsRead: false } })).items[0]).toMatchObject({
      mark: "todo",
    });
  });

  it("says a read is old after a week", () => {
    const [read] = readyList(input({ facts: facts({ readAt: NOW - 9 * DAY }) })).items;
    expect(read).toMatchObject({ mark: "warn" });
    expect(read?.text).toBe(
      "League last read from ESPN 9 days ago: open it on ESPN to read it again.",
    );
  });

  it("says what changed since the sheet was printed and offers to print again", () => {
    const printed = printedNow({ ...espn, slot: 5 }, facts(), NOW - 4 * DAY);
    const sheet = readyList(input({ printed, practicedAt: NOW })).items.at(-1);
    expect(sheet).toMatchObject({ mark: "warn", link: { label: "Print again" } });
    expect(sheet?.text).toBe(
      "Changed since you printed the sheet 4 days ago: draft spot was 5, now 10.",
    );
    expect(readyList(input({ printed, practicedAt: NOW })).done).toBe(false);
  });

  it("tells a moved date, a new size and new scoring apart, and a spot that wasn't known", () => {
    const printed = printedNow(espn, facts({ dateMs: DRAFT - 7 * DAY }), NOW - DAY);
    expect(changedSince(input({ printed }), printed)).toBe(
      "draft date was Fri, Aug 20, 7:00 PM CDT, now Fri, Aug 27, 7:00 PM CDT",
    );
    const other = { ...printed, dateMs: DRAFT, teams: 10, scoring: "ppr" as const, spot: 0 };
    expect(changedSince(input({ printed: other }), other)).toBe(
      "draft spot was not known, now 10; teams were 10, now 12; scoring was PPR, now half PPR",
    );
    expect(
      changedSince(input({ printed: { ...other, ...printed, dateMs: null } }), {
        ...printed,
        dateMs: null,
      }),
    ).toBe("");
  });

  it("has no draft date wording to trust when the date is past: it says so, and goes after a day", () => {
    const soon = readyList(input({ now: DRAFT + 3_600_000 }));
    expect(soon.show).toBe(true);
    expect(soon.date).toBe("The draft date on ESPN, Fri, Aug 27, 7:00 PM CDT, has passed");
    expect(readyList(input({ now: DRAFT + 2 * DAY })).show).toBe(false);
  });

  it("for a Sleeper league says Sleeper, and for an auction leaves out the spot", () => {
    const sleeper: LeagueSetup = {
      ...espn,
      source: { kind: "sleeper", id: "9" },
      slot: 0,
      auction: true,
    };
    const list = readyList(input({ setup: sleeper, facts: facts() }));
    expect(list.items.map((i) => i.text).join(" | ")).not.toMatch(/draft spot/i);
    expect(list.items[0]?.text).toBe("League read from Sleeper 2 days ago");
    expect(list.items.at(-2)?.text).toBe("No finished practice draft yet.");
    expect(readyList(input({ setup: sleeper, facts: undefined })).date).toBe("");
    // A read that left the date out altogether says the same, and doesn't throw.
    const without = { ...facts(), dateMs: undefined as unknown as null };
    expect(readyList(input({ setup: sleeper, facts: without })).date).toBe(
      "No date set on Sleeper yet",
    );
    const none = readyList(input({ setup: sleeper, facts: facts({ dateMs: null }) }));
    expect(none.date).toBe("No date set on Sleeper yet"); // read, and it had none
    expect(none.checked).toBe(true);
    expect(readyList(input({ setup: sleeper, facts: facts() })).date).toMatch(
      /^Your draft: Fri, Aug 27/,
    );
    expect(marks(input({ setup: sleeper, facts: undefined }))[0]).toMatch(/Fill in from Sleeper/);
  });

  it("formats a date without 'Invalid Date' whatever the zone", () => {
    expect(dateWords(DRAFT, "UTC")).toBe("Sat, Aug 28, 12:00 AM UTC");
  });
});

describe("the reviewed cases", () => {
  it("hides the list once the draft has started, with or without a date (M1)", () => {
    expect(readyList(input({ facts: facts({ drafted: true }) })).show).toBe(false);
    expect(readyList(input({ facts: facts({ drafted: true, dateMs: null }) })).show).toBe(false);
    // No date and not drafted (a league with no draft yet) still shows.
    expect(readyList(input({ facts: facts({ dateMs: null }) })).show).toBe(true);
  });

  it("counts calendar days in the reader's time zone, and says today and tomorrow (L3)", () => {
    const thursday9am = Date.UTC(2027, 7, 26, 14, 0); // Thu 26 Aug, 9 AM CDT
    expect(readyList(input({ now: thursday9am })).date).toMatch(/\(tomorrow\)$/);
    expect(readyList(input({ now: DRAFT - 3_600_000 })).date).toMatch(/\(today\)$/);
    expect(readyList(input({ now: Date.UTC(2027, 7, 25, 14, 0) })).date).toMatch(/\(in 2 days\)$/);
    const printedLastNight = printedNow(espn, facts(), Date.UTC(2027, 7, 26, 3, 0)); // 10 PM CDT
    const sheet = readyList(input({ now: thursday9am, printed: printedLastNight })).items.at(-1);
    expect(sheet?.text).toBe("Cheat sheet printed yesterday");
  });

  it("does not count last season's practice or sheet, and wants an old sheet again (L2)", () => {
    const year = NOW - 360 * DAY;
    const old = readyList(
      input({ printed: printedNow(espn, facts(), year), practicedAt: year }),
    ).items;
    expect(old.at(-1)?.text).toBe("Cheat sheet not printed yet.");
    expect(old.at(-2)?.mark).toBe("todo");
    const week = readyList(
      input({ printed: printedNow(espn, facts(), NOW - 7 * DAY), practicedAt: NOW }),
    );
    expect(week.items.at(-1)).toMatchObject({ mark: "warn", link: { label: "Print again" } });
    expect(week.items.at(-1)?.text).toMatch(/printed 7 days ago: the player numbers move/);
    const six = readyList(
      input({ printed: printedNow(espn, facts(), NOW - 6 * DAY), practicedAt: NOW }),
    );
    expect(six.done).toBe(true);
  });

  it("names a draft type or lineup that changed since the sheet was printed (L4)", () => {
    const printed = printedNow(espn, facts(), NOW - DAY);
    const auction = { ...espn, auction: true };
    expect(changedSince(input({ setup: auction }), printed)).toBe(
      "draft type was a snake draft, now an auction",
    );
    const sf = { ...espn, slots: { ...espn.slots, SUPER_FLEX: 1 } };
    expect(changedSince(input({ setup: sf }), printed)).toBe("lineup was 1 QB, now superflex");
  });

  it("says a Sleeper league saved before dates were kept doesn't know them (M2)", () => {
    const sleeper: LeagueSetup = { ...espn, source: { kind: "sleeper", id: "9" } };
    const [read] = readyList(input({ setup: sleeper, facts: undefined })).items;
    expect(read).toMatchObject({ mark: "todo" });
    expect(read?.text).toMatch(/isn't known.*Fill in from Sleeper/);
  });
});

describe("what is kept", () => {
  it("round-trips, keys leagues apart, and ignores damaged data", () => {
    const store = new Memory();
    rememberFacts(store, "espn:111", facts());
    rememberFacts(store, "espn:222", facts({ dateMs: null }));
    rememberPrinted(store, "espn:111", printedNow(espn, facts(), NOW));
    const ready = loadReady(store);
    expect(ready.facts["espn:111"]?.dateMs).toBe(DRAFT);
    expect(ready.facts["espn:222"]?.dateMs).toBeNull();
    expect(ready.printed["espn:222"]).toBeUndefined();
    store.setItem(
      READY_KEY,
      JSON.stringify({
        facts: { "espn:1": { dateMs: "soon", readAt: 5 }, oops: facts() },
        printed: { "espn:1": { at: 1 } },
        practiced: { "espn:1": "yesterday" },
      }),
    );
    const bad = loadReady(store);
    expect(bad.facts["espn:1"]).toEqual({ dateMs: null, readAt: null, drafted: false });
    expect(Object.keys(bad.facts)).toEqual(["espn:1"]);
    expect(bad.printed).toEqual({});
    expect(bad.practiced).toEqual({});
    store.setItem(READY_KEY, "{not json");
    expect(loadReady(store).facts).toEqual({});
  });

  it("counts a practice draft that finishes after five were given up (M3)", () => {
    const store = new Memory();
    const id = (n: number) => `practice-${String(n).repeat(32)}`;
    for (let n = 1; n <= 6; n += 1) rememberPracticeStart(store, id(n), "espn:111");
    rememberPracticeDone(store, id(6), NOW);
    expect(loadReady(store).practiced).toEqual({ "espn:111": NOW });
  });

  it("counts a practice draft for the league it was started for, once it finishes", () => {
    const store = new Memory();
    const id = `practice-${"a".repeat(32)}`;
    rememberPracticeDone(store, id, NOW); // never started for a league: nothing
    expect(loadReady(store).practiced).toEqual({});
    rememberPracticeStart(store, id, "espn:111");
    expect(loadReady(store).practiced).toEqual({});
    rememberPracticeDone(store, id, NOW);
    expect(loadReady(store).practiced).toEqual({ "espn:111": NOW });
    expect(loadReady(store).practicing).toEqual({});
  });

  it("keeps the newest ten leagues, so the one in use is never the one dropped (L1)", () => {
    const store = new Memory();
    for (let n = 1; n <= 14; n += 1) rememberFacts(store, `espn:${n}`, facts());
    expect(Object.keys(loadReady(store).facts)).toEqual(
      Array.from({ length: 10 }, (_, i) => `espn:${i + 5}`),
    );
    rememberFacts(store, "espn:5", facts({ dateMs: null })); // used again: now the newest
    rememberFacts(store, "espn:15", facts());
    expect(Object.keys(loadReady(store).facts)).toContain("espn:5");
    expect(Object.keys(loadReady(store).facts)).not.toContain("espn:6");
    expect(leagueKey({ kind: "typed" })).toBeNull();
    expect(leagueKey({ kind: "sleeper", id: "5" })).toBe("sleeper:5");
  });
});

describe("the card", () => {
  const ready = (printed = false) => {
    const store = new Memory();
    rememberFacts(store, "espn:111", facts());
    rememberFacts(store, "espn:222", facts({ dateMs: null, readAt: null }));
    if (printed) {
      rememberPrinted(store, "espn:111", printedNow(espn, facts(), NOW - DAY));
      rememberPracticeStart(store, `practice-${"b".repeat(32)}`, "espn:111");
      rememberPracticeDone(store, `practice-${"b".repeat(32)}`, NOW - DAY);
    }
    return loadReady(store);
  };

  it("is open with what is left, linked to the page that does it", () => {
    const { container } = render(<GetReady setup={espn} ready={ready()} now={NOW} timeZone={TZ} />);
    expect(container.querySelector("details")?.open).toBe(true);
    expect(screen.getByText(/2 things left/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Practice" }).getAttribute("href")).toBe(
      "/app/practice/",
    );
    expect(screen.getByRole("link", { name: "Make the sheet" })).toBeTruthy();
    expect(screen.getByText(/open the ESPN draft room on your computer/)).toBeTruthy();
  });

  it("folds up to one line once everything is done, and opens on a press", () => {
    const { container } = render(
      <GetReady setup={espn} ready={ready(true)} now={NOW} timeZone={TZ} />,
    );
    const details = container.querySelector("details");
    expect(details?.open).toBe(false);
    expect(screen.getByText(/All set/)).toBeTruthy();
    fireEvent.click(container.querySelector("summary") as Element);
    expect(details?.open).toBe(true);
    fireEvent.click(container.querySelector("summary") as Element);
    expect(details?.open).toBe(false);
  });

  it("keeps two leagues apart", () => {
    const other: LeagueSetup = { ...espn, source: { kind: "espn", id: "222" } };
    render(<GetReady setup={other} ready={ready(true)} now={NOW} timeZone={TZ} />);
    expect(screen.getByText(/No date set on ESPN yet/)).toBeTruthy();
    expect(screen.getByText(/Cheat sheet not printed yet/)).toBeTruthy();
  });

  it("shows nothing for typed settings or after the draft", () => {
    const { container, rerender } = render(
      <GetReady setup={DEFAULT_SETUP} ready={ready()} now={NOW} />,
    );
    expect(container.children).toHaveLength(0);
    rerender(<GetReady setup={espn} ready={ready()} now={DRAFT + 3 * DAY} />);
    expect(container.children).toHaveLength(0);
  });
});

describe("on the Prep board", () => {
  const json = (status: number, body: unknown) =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });
  const practiceRead = (over: Record<string, unknown> = {}) => ({
    leagueId: "111",
    name: "Sunday League",
    season: 2027,
    teams: 12,
    draftType: "snake",
    yourTeam: "Me",
    draftSlot: 10,
    scoring: "half",
    tePremium: 0,
    passTd: 4,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 },
    budget: null,
    draftDate: Date.now() + 8 * DAY,
    readAgeSeconds: 0,
    ...over,
  });
  const server = (status: number, leagues: unknown) =>
    ((url: string) => {
      if (url.endsWith("/api/v1/practice/espn-leagues")) return json(200, leagues);
      if (url.endsWith("/api/v1/espn/leagues")) return json(200, []);
      return json(status, {});
    }) as never;
  const app = (store: Memory, fetch: never) =>
    render(<BoardApp serverUrl="https://otc.example" storage={store} fetch={fetch} />);

  it("takes the date from the ESPN read and keeps it for the next visit, even unanswered", async () => {
    const store = new Memory();
    saveSetup(store, { ...espn, slot: 10 });
    // Read just now: an hour ago is "yesterday" in the first hour after midnight.
    app(store, server(500, [practiceRead({ readAgeSeconds: 0 })]));
    await waitFor(() => expect(screen.getByText(/Your draft: /)).toBeTruthy());
    expect(screen.getByText(/League read from ESPN (today|yesterday)/)).toBeTruthy();
    expect(loadReady(store).facts["espn:111"]?.dateMs).toBeGreaterThan(Date.now());
    cleanup();
    // The next visit with no read at all (the server is out of reach) still has it.
    app(store, server(500, []));
    expect(screen.getByText(/Your draft: /)).toBeTruthy();
  });

  it("shows nothing for a league that was only typed", async () => {
    const store = new Memory();
    app(store, server(200, [practiceRead({ leagueId: "999" })]));
    await waitFor(() => expect(screen.queryByText(/Get ready/)).toBeNull());
    expect(screen.queryByText(/Get ready/)).toBeNull();
  });

  it("takes the date from a Sleeper league when it is filled in", async () => {
    const store = new Memory();
    const fill = Date.now() + 5 * DAY;
    saveSetup(store, {
      ...DEFAULT_SETUP,
      source: { kind: "sleeper", id: "55" },
      settingsRead: false,
    });
    const fetch = ((url: string) => {
      if (url.includes("/api/v1/keepers/sleeper/55")) {
        return json(200, {
          league: {
            teams: 12, lineup: "1qb", scoring: "ppr", bench: 6, flex: 1, tePremium: 0, kicker: true,
            draftType: "snake", reversalRound: 0, slot: 4, budget: 200, maxKeepers: null,
            draftDate: fill,
          },
          players: [], costSeason: null, roundsEarlier: 0,
        }); // prettier-ignore
      }
      return json(200, []);
    }) as never;
    store.setItem("ontheclock.keepers.sleeperUser.v1", "someone");
    app(store, fetch);
    await waitFor(() => expect(loadReady(store).facts["sleeper:55"]?.dateMs).toBe(fill));
    expect(screen.getByText(/League read from Sleeper today/)).toBeTruthy();
  });
});

describe("on the other pages", () => {
  const json = (body: unknown) =>
    Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  const read = {
    leagueId: "111",
    name: "Sunday League",
    season: 2027,
    teams: 12,
    draftType: "snake",
    yourTeam: "Me",
    draftSlot: 10,
    scoring: "half",
    tePremium: 0,
    passTd: 4,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 },
    budget: null,
    draftDate: Date.now() + 8 * DAY,
    readAgeSeconds: 60,
    drafted: false,
  };

  it("keeps the facts of an ESPN read on any page that has the league bar (M2)", async () => {
    const store = new Memory();
    saveSetup(store, { ...espn, slot: 10 });
    const fetch = ((url: string) =>
      json(url.endsWith("/practice/espn-leagues") ? [read] : [])) as never;
    render(<KeepersApp serverUrl="https://otc.example" storage={store} fetch={fetch} />);
    await waitFor(() => expect(loadReady(store).facts["espn:111"]?.dateMs).toBe(read.draftDate));
    expect(loadReady(store).facts["espn:111"]?.drafted).toBe(false);
  });

  it("says how much is left on the Draft page, linking to the list", async () => {
    const store = new Memory();
    saveSetup(store, espn);
    rememberFacts(store, "espn:111", {
      dateMs: Date.now() + 8 * DAY,
      readAt: Date.now(),
      drafted: false,
    });
    render(
      <App
        serverUrl="https://draft.example"
        storage={store}
        loadAccount={() => Promise.resolve({ google: false, signedIn: false, email: null })}
      />,
    );
    const link = await screen.findByRole("link", { name: /Get ready: 2 things left/ });
    expect(link.getAttribute("href")).toBe("/app/board/");
  });

  it("on the Draft page, a Sleeper league never read says so, with no date or count; the ESPN note goes under the link box", async () => {
    const store = new Memory();
    saveSetup(store, { ...espn, source: { kind: "sleeper", id: "9" }, platform: "sleeper" });
    render(
      <App
        serverUrl="https://draft.example"
        storage={store}
        loadAccount={() => Promise.resolve({ google: false, signedIn: false, email: null })}
      />,
    );
    const link = await screen.findByRole("link", { name: "Get ready for your draft" });
    expect(link.getAttribute("href")).toBe("/app/board/");
    expect(screen.queryByText(/No date set/)).toBeNull();
    expect(screen.queryByText(/things left/)).toBeNull();
  });

  it("on the Draft page, an ESPN league that was read no longer gets the install link", async () => {
    const store = new Memory();
    saveSetup(store, espn);
    rememberFacts(store, "espn:111", facts());
    render(
      <App
        serverUrl="https://draft.example"
        storage={store}
        loadAccount={() => Promise.resolve({ google: false, signedIn: true, email: "a@b.c" })}
        readFeeds={() =>
          Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ feeds: [] }) })
        }
      />,
    );
    await screen.findByText(/Your ESPN draft appears here when you open the draft room/);
    expect(screen.queryByText("Get the extension")).toBeNull();
  });

  it("leaves the Draft page as it was with no league chosen, or once it has drafted", async () => {
    const later = () => new Promise((resolve) => setTimeout(resolve, 60)); // the line loads after the page
    const typed = new Memory();
    const { unmount } = render(
      <App
        serverUrl="https://draft.example"
        storage={typed}
        loadAccount={() => Promise.resolve({ google: false, signedIn: false, email: null })}
      />,
    );
    await later();
    expect(screen.queryByText(/Get ready:/)).toBeNull();
    unmount();
    const done = new Memory();
    saveSetup(done, espn);
    rememberFacts(done, "espn:111", { dateMs: null, readAt: Date.now(), drafted: true });
    render(
      <App
        serverUrl="https://draft.example"
        storage={done}
        loadAccount={() => Promise.resolve({ google: false, signedIn: false, email: null })}
      />,
    );
    await later();
    expect(screen.queryByText(/Get ready:/)).toBeNull();
  });
});
describe("proof that a draft room was read (#1358)", () => {
  const sleeper: LeagueSetup = {
    ...espn,
    source: { kind: "sleeper", id: "55" },
    platform: "sleeper",
  };
  const roomOf = (over: Partial<ReadyInput>) =>
    readyList(input(over)).items.find((i) => /draft room/.test(i.text));
  const complete = (setup: LeagueSetup): Partial<ReadyInput> => ({
    setup,
    printed: printedNow(setup, facts(), NOW - DAY),
    practicedAt: NOW - DAY,
  });

  it("is done when one was read lately", () => {
    expect(roomOf({ room: { at: NOW - 3 * DAY, picks: 24 } })).toEqual({
      mark: "done",
      text: "Your computer read an ESPN draft room 3 days ago (24 picks)",
    });
    expect(roomOf({ setup: sleeper, room: { at: NOW, picks: 1 } })?.text).toBe(
      "Your computer read a Sleeper draft room today (1 pick)",
    );
  });

  it("is left to do on ESPN when none was read, or only long ago", () => {
    const never = roomOf({ ...complete(espn), room: null });
    expect(never?.mark).toBe("todo");
    expect(never?.text).toBe("No ESPN draft room read on this computer yet.");
    expect(never?.link?.href).toBe("/app/guide/#draft");
    expect(readyList(input({ ...complete(espn), room: null })).done).toBe(false);
    const old = roomOf({ room: { at: NOW - 90 * DAY, picks: 24 } });
    expect(old?.mark).toBe("todo");
    expect(old?.text).toMatch(/^This computer last read an ESPN draft room 90 days ago\./);
  });

  it("is optional on Sleeper: listed, but not counted as left to do", () => {
    const list = readyList(input({ ...complete(sleeper), room: null }));
    const item = list.items.find((i) => /draft room/.test(i.text));
    expect(item?.optional).toBe(true);
    expect(item?.text).toMatch(/^Optional: No Sleeper draft room read on this computer yet\.$/);
    expect(leftOf(list.items)).toBe(leftOf(readyList(input(complete(sleeper))).items));
    expect(list.done).toBe(readyList(input(complete(sleeper))).done);
  });

  it("is left out when it isn't known, and never ticked", () => {
    expect(roomOf({})).toBeUndefined();
  });

  const answer = (status: number, body: unknown) =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });

  it("reads the server's answer, and nothing from a refusal or nonsense", async () => {
    const at = "2027-08-17T12:00:00Z";
    const asked: unknown[] = [];
    const got = await readDraftReadings(
      (url, init) => {
        asked.push(url, init.headers);
        return answer(200, { espn: { at, picks: 24 }, sleeper: null });
      },
      "https://otc.example",
      "key",
    );
    expect(got).toEqual({ espn: { at: Date.parse(at), picks: 24 }, sleeper: null });
    expect(asked).toEqual([
      "https://otc.example/api/v1/account/draft-reading",
      { Accept: "application/json", Authorization: "Bearer key" },
    ]);
    for (const [status, body] of [
      [401, {}],
      [409, {}],
      [200, {}],
      [200, null],
      [200, { espn: { at: "soon", picks: 3 }, sleeper: null }],
      [200, []],
    ] as const) {
      expect(await readDraftReadings(() => answer(status, body), "", "")).toBeUndefined();
    }
    const down = () => Promise.reject(new Error("offline"));
    expect(await readDraftReadings(down, "", "")).toBeUndefined();
  });

  it("shows on the Draft page's line once the server has answered", async () => {
    const store = new Memory();
    saveSetup(store, espn);
    rememberFacts(store, "espn:111", facts({ dateMs: Date.now() + 8 * DAY, readAt: Date.now() }));
    const line = (read?: () => Promise<Readings | undefined>) =>
      render(<GetReadyLineLater storage={store} load={read} token="key" />);
    line();
    const without = (await screen.findByText(/Get ready:/)).textContent ?? "";
    cleanup();
    line(() => Promise.resolve({ espn: null, sleeper: null }));
    const asked = (await screen.findByText(/Get ready:/)).textContent ?? "";
    expect(Number(/(\d+) things/.exec(asked)?.[1])).toBe(
      Number(/(\d+) things/.exec(without)?.[1]) + 1,
    );
  });
});
