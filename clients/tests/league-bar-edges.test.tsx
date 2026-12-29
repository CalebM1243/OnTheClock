/** The "Your league" bar on the draft prep pages: the boxes, what a fill says, and which
 * league's settings are used. Edges no other test noticed when the code was broken on
 * purpose. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import type { JSX } from "preact";
import { useState } from "preact/hooks";
import { beforeAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { saveChoice } from "../src/league/load";
import { forgetAccountProbe } from "../src/site/account-probe";
import { LeagueBar } from "../src/site/LeagueBar";
import { DEFAULT_SETUP, loadSetup, saveSetup, type LeagueSetup } from "../src/site/league-setup";
import { loadReady } from "../src/site/ready";
import { loadLeagueForm } from "../src/site/league-form-later";

// What "Change" opens is a script of its own: here before the page is drawn.
beforeAll(async () => void (await loadLeagueForm()));

const USER_KEY = "ontheclock.keepers.sleeperUser.v1";
const LEAGUE = "1180000000000000001";
const DAY = 86_400_000;

class Memory {
  data: Record<string, string> = {};
  getItem(key: string): string | null {
    return this.data[key] ?? null;
  }
  setItem(key: string, value: string): void {
    this.data[key] = value;
  }
}

/** What the server read of a Sleeper league. */
const sleeper = (over: object = {}) => ({
  league: {
    teams: 12,
    lineup: "1qb",
    scoring: "half",
    bench: 5,
    flex: 2,
    tePremium: 0,
    kicker: true,
    draftType: "snake",
    slot: 4,
    budget: 200,
    reversalRound: 0,
    maxKeepers: 2,
    scoringLeftOut: [],
    catchPoints: null,
    leagueTeams: null,
    leagueBudget: null,
    slots: {},
    passTd: 6,
    draftDate: null,
    drafted: false,
    ...over,
  },
  players: [],
  costSeason: null,
  roundsEarlier: 0,
  leagueName: "Porch League",
});

/** The two reads of ESPN leagues the server gives: what it kept, and what practice uses. */
interface EspnLeague {
  readonly id: string;
  readonly name: string | null;
  readonly teams: number | null;
  readonly slots?: Record<string, number>;
}
const kept = ({ id, teams, slots }: EspnLeague) => ({
  name: null,
  leagueId: id,
  season: 2027,
  readAt: "2027-08-01T00:00:00Z",
  teams,
  slots: slots ?? { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 },
  guillotine: false,
  drafted: false,
  seasonOver: false,
});
const practice = ({ id, name, teams, slots }: EspnLeague) => ({
  leagueId: id,
  name,
  season: 2027,
  teams,
  draftType: "snake",
  yourTeam: "Me",
  draftSlot: 5,
  scoring: "half",
  tePremium: 0,
  passTd: 4,
  slots: slots ?? { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 },
  budget: null,
});
const SUNDAY: EspnLeague = { id: "1", name: "Sunday League", teams: 12 };

type Answer = { status: number; body: unknown };

/** A server whose answers the test changes; while `gate` is set, answers wait for it. */
function server() {
  const on: Record<"sleeper" | "espn" | "practice", Answer> = {
    sleeper: { status: 200, body: sleeper() },
    espn: { status: 200, body: [] },
    practice: { status: 200, body: [] },
  };
  const state = { gate: null as Promise<void> | null };
  const asked: string[] = [];
  const fetch = (async (url: string) => {
    asked.push(url);
    const { gate } = state;
    if (gate !== null && url.includes("/sleeper/")) await gate;
    const which = url.includes("/sleeper/")
      ? "sleeper"
      : url.endsWith("/practice/espn-leagues")
        ? "practice"
        : "espn";
    const { status, body } = on[which];
    return { status, json: () => Promise.resolve(body) };
  }) as never;
  const count = (part: string): number => asked.filter((url) => url.includes(part)).length;
  const espn = (...leagues: EspnLeague[]): void => {
    on.espn.body = leagues.map(kept);
    on.practice.body = leagues.map(practice);
  };
  return { on, state, asked, fetch, count, espn };
}

function bar(
  fetch: never,
  over: Partial<LeagueSetup> | null = {},
  store = new Memory(),
  extra: { choose?: number } = {},
) {
  if (over !== null) saveSetup(store, { ...DEFAULT_SETUP, ...over });
  let current = loadSetup(store);
  let change: (setup: LeagueSetup) => void = () => undefined;
  function Held(): JSX.Element {
    const [setup, setSetup] = useState(current);
    change = (next) => {
      current = next;
      setSetup(next);
    };
    return (
      <LeagueBar
        setup={setup}
        onChange={(next) => change(next)}
        storage={store}
        serverUrl="https://otc.example"
        token=""
        fetch={fetch}
        {...extra}
      />
    );
  }
  render(<Held />);
  return { store, now: () => current, set: (next: LeagueSetup) => act(() => change(next)) };
}

const settle = (): Promise<void> =>
  act(async () => {
    await new Promise((done) => setTimeout(done, 15));
  });
const press = (name: string | RegExp): void => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const input = (name: string): HTMLInputElement => screen.getByLabelText<HTMLInputElement>(name);
const type = (name: string, value: string): void => {
  fireEvent.input(input(name), { target: { value } });
};
const choose = (name: string, value: string): void => {
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
};
const said = (): string =>
  screen
    .queryAllByRole("status")
    .map((el) => el.textContent)
    .join("|");

beforeEach(() => {
  forgetAccountProbe();
  vi.stubGlobal("fetch", () =>
    Promise.resolve(new Response(JSON.stringify({ google: true, signedIn: false }))),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});

describe("the boxes of the form", () => {
  it("show the saved number again on leaving, after something that can't be one", () => {
    const { now } = bar(server().fetch, { teams: 12, slot: 7 });
    press("Change");
    for (const [name, junk, back] of [
      ["Teams", "", "12"],
      ["Teams", "11.5", "12"],
      ["Bench", "-1", String(DEFAULT_SETUP.slots.BN)],
      ["Your draft spot", "13", "7"],
      ["TE premium", "3", "0"],
    ] as const) {
      type(name, junk);
      expect(input(name).value).toBe(junk);
      fireEvent.blur(input(name));
      expect(input(name).value).toBe(back);
    }
    expect(now()).toMatchObject({ teams: 12, slot: 7, tePremium: 0 });
  });

  it("take the draft spot away when its box is emptied, and only there", () => {
    const { now } = bar(server().fetch, { slot: 7 });
    press("Change");
    type("Your draft spot", " ");
    expect(now().slot).toBe(0);
    fireEvent.blur(input("Your draft spot"));
    expect(input("Your draft spot").value).toBe("");
    expect(input("Your draft spot").placeholder).toBe("not known");
    // A box that is 0 by itself says 0, and has no such note.
    expect(input("TE premium").value).toBe("0");
    expect(input("TE premium").placeholder).toBe("");
    expect(input("Teams").placeholder).toBe("");
  });

  it("show a league that was filled in, whatever was typed before", async () => {
    const { set, now } = bar(server().fetch);
    press("Change");
    type("Teams", "");
    await set({ ...now(), teams: 14, slot: 3 });
    expect(input("Teams").value).toBe("14");
    expect(input("Your draft spot").value).toBe("3");
    type("Your draft spot", "");
    await set({ ...now(), slot: 5 });
    expect(input("Your draft spot").value).toBe("5");
  });

  it("bring up the number keys that fit: with a point only where a part is allowed", () => {
    bar(server().fetch);
    press("Change");
    expect([input("TE premium").step, input("TE premium").inputMode]).toEqual(["0.25", "decimal"]);
    for (const name of ["Teams", "Bench", "Flex spots", "Your draft spot"])
      expect([input(name).step, input(name).inputMode]).toEqual(["1", "numeric"]);
  });

  it("change the draft type and the passing touchdown both ways", () => {
    const { now } = bar(server().fetch, { linear: true });
    press("Change");
    choose("Draft type", "auction");
    expect(now()).toMatchObject({ auction: true, linear: false });
    choose("Draft type", "snake");
    expect(now().auction).toBe(false);
    choose("Passing TD", "6");
    expect(now().passTd).toBe(6);
    choose("Passing TD", "4");
    expect(now().passTd).toBe(4);
  });

  it("keep a linear draft linear when something else is changed", () => {
    const { now } = bar(server().fetch, { linear: true });
    press("Change");
    type("Bench", "7");
    expect(now().linear).toBe(true);
  });

  it("ask to confirm ESPN's scoring only until it is confirmed", () => {
    const { now } = bar(server().fetch, { scoringChecked: false });
    press("Change");
    const field = screen.getByLabelText("Scoring").closest("label")!;
    expect(field.dataset.check).toBe("true");
    press(/is right$/);
    expect(now()).toMatchObject({ scoringChecked: true, scoring: DEFAULT_SETUP.scoring });
    expect(field.dataset.check).toBe("false");
    expect(screen.queryByRole("button", { name: /is right$/ })).toBeNull();
  });
});

describe("filling in from Sleeper", () => {
  const fill = (link = LEAGUE, user = "someone"): void => {
    type("Sleeper league link", link);
    type("Your Sleeper username", user);
    press("Fill in from Sleeper");
  };

  it("can be pressed once at a time, and says it is reading", async () => {
    const { fetch, state, count } = server();
    let open: () => void = () => undefined;
    state.gate = new Promise((done) => (open = done));
    const { now, store } = bar(fetch);
    press("Change");
    fill(LEAGUE, "  someone ");
    // Said to be off, but not switched off: that would take a keyboard's place away.
    const button = screen.getByRole("button", { name: "Reading…" });
    expect(button.getAttribute("aria-disabled")).toBe("true");
    fireEvent.submit(button.closest("form")!);
    expect(count("/keepers/sleeper/")).toBe(1);
    await act(() => open());
    await waitFor(() => expect(now().source.kind).toBe("sleeper"));
    await screen.findByRole("button", { name: "Fill in from Sleeper" });
    expect(said()).toContain("Filled in from your Sleeper league.");
    // The name is kept without the spaces around it, for the next league and page.
    expect(store.getItem(USER_KEY)).toBe("someone");
  });

  it.each([
    ["", "Type your Sleeper username."],
    ["two words", "Type your Sleeper username."],
  ])("asks for a username first (%j)", async (user, words) => {
    const { fetch, count } = server();
    bar(fetch);
    press("Change");
    fill(LEAGUE, user);
    await settle();
    expect(said()).toBe(words);
    expect(count("/keepers/sleeper/")).toBe(0);
  });

  it("says what went wrong, keeps the settings, and drops the words on the next try", async () => {
    const { fetch, on, state } = server();
    const { now } = bar(fetch);
    const were = now();
    press("Change");
    on.sleeper = { status: 429, body: {} };
    fill();
    await waitFor(() => expect(said()).toMatch(/too many|wait/i));
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
    expect(now()).toEqual(were);
    let open: () => void = () => undefined;
    state.gate = new Promise((done) => (open = done));
    fill();
    expect(said()).toBe("");
    await act(() => open());
  });

  it("offers Google when the server wants a sign-in, once, where the server has it", async () => {
    const { fetch, on } = server();
    on.sleeper = { status: 401, body: {} };
    on.espn = { status: 401, body: {} };
    on.practice = { status: 401, body: {} };
    bar(fetch);
    press("Change");
    // The list of ESPN leagues says it already; the two never say it together.
    await waitFor(() => expect(screen.getAllByText(/Sign in to read your league/)).toHaveLength(1));
    fill();
    await settle();
    expect(screen.getAllByText(/Sign in to read your league/)).toHaveLength(1);
    const link = screen.getByRole("link", { name: "Sign in with Google" });
    expect(link.getAttribute("href")).toContain("/auth/google/start?next=");
    cleanup();
    forgetAccountProbe();
    vi.stubGlobal("fetch", () =>
      Promise.resolve(new Response(JSON.stringify({ google: false, signedIn: false }))),
    );
    bar(fetch);
    press("Change");
    await screen.findByText(/Sign in to read your league/);
    await settle();
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
  });

  it("starts from the league that is chosen, and from nothing for an ESPN one", () => {
    const { fetch } = server();
    bar(fetch, { source: { kind: "sleeper", id: LEAGUE }, formatRead: true, settingsRead: true });
    press("Change");
    expect(input("Sleeper league link").value).toBe(LEAGUE);
    cleanup();
    bar(fetch, { source: { kind: "espn", id: "424242" }, settingsRead: true });
    press("Change");
    expect(input("Sleeper league link").value).toBe("");
  });

  it("shows the league's own draft date at once", async () => {
    const { fetch, on } = server();
    on.sleeper.body = sleeper({ draftDate: Date.now() + 5 * DAY });
    const { store } = bar(fetch);
    press("Change");
    fill();
    await waitFor(() => expect(loadReady(store).facts[`sleeper:${LEAGUE}`]).toBeDefined());
    press("Done");
    fireEvent.click(await screen.findByRole("button", { name: /to do$/ }));
    expect(document.querySelector(".ots-ready-date")?.textContent).toMatch(/Get ready .*\d/);
  });
});

describe("a Sleeper league saved before its lineup was read", () => {
  const old = {
    source: { kind: "sleeper", id: LEAGUE },
    settingsRead: true,
    formatRead: false,
    passTd: 4,
  } as const;
  const store = (user = " someone "): Memory => {
    const memory = new Memory();
    memory.setItem(USER_KEY, user);
    return memory;
  };

  it("gets it once, by itself, and says so", async () => {
    const { fetch, count } = server();
    const { now } = bar(fetch, old, store());
    await waitFor(() => expect(now().formatRead).toBe(true));
    expect(now().passTd).toBe(6);
    expect(said()).toContain("Your Sleeper league's lineup and passing touchdown were read.");
    await settle();
    expect(count("/keepers/sleeper/")).toBe(1);
  });

  it.each([
    ["one that was read", { ...old, formatRead: true }, "someone"],
    ["one whose settings were not read", { ...old, settingsRead: false }, "no such name"],
    ["an ESPN league", { ...old, source: { kind: "espn", id: "1" } } as const, "someone"],
    ["a name that can't be one", old, "two words"],
  ])("asks nothing for %s", async (_what, setup, user) => {
    const { fetch, count } = server();
    bar(fetch, setup, store(user));
    await settle();
    expect(count("/keepers/sleeper/")).toBe(0);
  });
});

describe("a league named on the League page", () => {
  const named = { source: { kind: "sleeper", id: LEAGUE }, settingsRead: false } as const;

  it("is read with the name it was chosen with, not the one typed last", async () => {
    const { fetch, asked } = server();
    const memory = new Memory();
    memory.setItem(USER_KEY, "someone_else");
    saveChoice(memory, { username: "chosen_name", leagueId: LEAGUE });
    const { now } = bar(fetch, named, memory);
    await waitFor(() => expect(now().settingsRead).toBe(true));
    const reads = asked.filter((url) => url.includes("/keepers/sleeper/"));
    expect(reads).toHaveLength(1);
    expect(reads[0]).toContain("chosen_name");
  });

  it("is read with the name typed last when another league was chosen", async () => {
    const { fetch, asked } = server();
    const memory = new Memory();
    memory.setItem(USER_KEY, " typed_name ");
    saveChoice(memory, { username: "chosen_name", leagueId: "1180000000000000002" });
    const { now } = bar(fetch, named, memory);
    await waitFor(() => expect(now().settingsRead).toBe(true));
    expect(asked.find((url) => url.includes("/keepers/sleeper/"))).toContain("typed_name");
  });

  it("can be filled in with one press, which waits for the answer", async () => {
    const { fetch, state, on, count } = server();
    on.sleeper.status = 503;
    const memory = new Memory();
    memory.setItem(USER_KEY, "someone");
    const { now } = bar(fetch, named, memory);
    await settle();
    expect(now().settingsRead).toBe(false);
    press("Change");
    on.sleeper.status = 200;
    let open: () => void = () => undefined;
    state.gate = new Promise((done) => (open = done));
    press("Fill in from this league");
    const button = screen.getAllByRole("button", { name: "Reading…" })[0]!;
    expect(button.getAttribute("aria-disabled")).toBe("true");
    button.focus();
    const asked = count("/keepers/sleeper/");
    fireEvent.click(button);
    expect(count("/keepers/sleeper/")).toBe(asked);
    await act(() => open());
    await waitFor(() => expect(now()).toMatchObject({ settingsRead: true, teams: 12 }));
    expect(screen.queryByRole("button", { name: "Fill in from this league" })).toBeNull();
    // The button has gone: the keyboard is on the row's own button.
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Done" }));
  });

  it("is read again by itself once the lost connection is back", async () => {
    vi.spyOn(Math, "random").mockReturnValue(0);
    const { fetch, count } = server();
    let lost = true;
    const memory = new Memory();
    memory.setItem(USER_KEY, "someone");
    const { now } = bar(
      ((url: string) =>
        lost
          ? Promise.reject(new TypeError("lost"))
          : (fetch as (url: string) => unknown)(url)) as never,
      named,
      memory,
    );
    await waitFor(() => expect(said()).toContain("We can't connect."));
    lost = false;
    await settle();
    expect(count("/keepers/sleeper/")).toBe(0);
    window.dispatchEvent(new Event("online"));
    await waitFor(() => expect(now().settingsRead).toBe(true));
    expect(said()).not.toContain("We can't connect.");
    vi.restoreAllMocks();
  });

  it("asks for the username by opening the form at the right place", async () => {
    const { fetch } = server();
    bar(fetch, named);
    press("Change");
    press("Fill in from this league");
    await settle();
    expect(said()).toBe('Type your Sleeper username below and press "Fill in from Sleeper".');
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Fill in from this league" }),
    );
  });

  it("says when the extension hasn't read an ESPN league yet, and changes nothing", async () => {
    const { fetch, espn } = server();
    espn({ id: "999", name: "Other League", teams: 10 });
    const { now } = bar(fetch, { source: { kind: "espn", id: "424242" }, settingsRead: false });
    await settle();
    press("Change");
    press("Fill in from this league");
    await waitFor(() => expect(said()).toContain("The extension hasn't read this league yet"));
    expect(now().source).toMatchObject({ id: "424242" });
    expect(now().settingsRead).toBe(false);
    // Read meanwhile: the same press fills it in.
    espn(
      { id: "999", name: "Other League", teams: 10 },
      { id: "424242", name: "Late League", teams: 14 },
    );
    press("Fill in from this league");
    await waitFor(() => expect(now()).toMatchObject({ settingsRead: true, teams: 14 }));
  });
});

describe("the ESPN leagues the extension read", () => {
  it("are offered by name and size, and only the ones that can be used", async () => {
    const { fetch, espn } = server();
    espn(
      SUNDAY,
      { id: "2", name: null, teams: 8 },
      { id: "3", name: "Empty League", teams: null, slots: {} },
    );
    const { now } = bar(fetch);
    press("Change");
    await screen.findByRole("button", { name: "Use ESPN league Sunday League (12 teams)" });
    const names = screen
      .getAllByRole("button", { name: /^Use ESPN league/ })
      .map((el) => el.textContent);
    expect(names).toEqual([
      "Use ESPN league Sunday League (12 teams)",
      "Use ESPN league 2 (8 teams)",
    ]);
    press("Use ESPN league 2 (8 teams)");
    expect(now()).toMatchObject({ source: { kind: "espn", id: "2" }, teams: 8 });
  });

  it("are named in the row while typed settings are used, not beside another league", async () => {
    const { fetch, espn } = server();
    espn(SUNDAY);
    bar(fetch, { teams: 8, slot: 3 });
    fireEvent.click(await screen.findByRole("button", { name: "1 to do" }));
    expect(document.querySelector(".ots-ready-offer")?.textContent).toContain(
      "Your ESPN league Sunday League (12 teams) isn't the one used here.",
    );
    cleanup();
    bar(fetch, {
      source: { kind: "sleeper", id: LEAGUE },
      settingsRead: true,
      formatRead: true,
    });
    await settle();
    expect(screen.queryByText("Use my ESPN league")).toBeNull();
  });

  it("changes nothing of an ESPN league that is in use when ESPN changed nothing", async () => {
    const { fetch, espn } = server();
    espn(SUNDAY);
    const first = bar(fetch, null);
    await waitFor(() => expect(first.now().source.kind).toBe("espn"));
    const kept = loadSetup(first.store);
    cleanup();
    const again = bar(fetch, null, first.store);
    await settle();
    expect(again.now()).toEqual(kept);
    expect(said()).toBe("");
  });

  it("says what changed on ESPN since the last visit, and uses it", async () => {
    const { fetch, espn } = server();
    espn(SUNDAY);
    const first = bar(fetch, null);
    await waitFor(() => expect(first.now().source.kind).toBe("espn"));
    cleanup();
    espn({ ...SUNDAY, teams: 10 });
    const again = bar(fetch, null, first.store);
    await waitFor(() => expect(again.now().teams).toBe(10));
    expect(loadSetup(first.store).teams).toBe(10);
    expect(said()).toMatch(/10/);
    cleanup();
    bar(fetch, null, first.store);
    await settle();
    expect(said()).toBe("");
  });

  it("filled in by themselves say only a size the pages can't take", async () => {
    const { fetch, espn } = server();
    const note = /^Your league has 24 teams; these pages take \d+ to \d+, so \d+ is used\.$/;
    espn({ ...SUNDAY, teams: 24 });
    const first = bar(fetch, null);
    await waitFor(() => expect(first.now().source.kind).toBe("espn"));
    expect(said()).toMatch(note);
    cleanup();
    // Chosen on the League page, its settings not read yet.
    const named = { source: { kind: "espn", id: "1" }, settingsRead: false } as const;
    const second = bar(fetch, named);
    await waitFor(() => expect(second.now().settingsRead).toBe(true));
    expect(said()).toMatch(note);
    cleanup();
    espn({ ...SUNDAY, teams: null });
    const third = bar(fetch, named);
    await waitFor(() => expect(third.now().settingsRead).toBe(true));
    expect(said()).toBe("");
  });
});

describe("the row itself", () => {
  it("opens the list or the form, one at a time, and closes each again", () => {
    const { fetch } = server();
    bar(fetch, { source: { kind: "espn", id: "1" }, settingsRead: true, scoringChecked: false });
    const list = (): HTMLElement => document.querySelector<HTMLElement>(".ots-ready")!;
    const todo = screen.getByRole("button", { name: /to do$/ });
    expect([list().hidden, todo.getAttribute("aria-expanded")]).toEqual([true, "false"]);
    fireEvent.click(todo);
    expect([list().hidden, todo.getAttribute("aria-expanded")]).toEqual([false, "true"]);
    press("Change");
    expect(list().hidden).toBe(true);
    expect(screen.getByRole("button", { name: "Done" }).getAttribute("aria-expanded")).toBe("true");
    press("Done");
    expect(screen.queryByLabelText("Teams")).toBeNull();
    fireEvent.click(todo);
    fireEvent.click(todo);
    expect(list().hidden).toBe(true);
    // An ESPN draft is followed on the computer, which the list says.
    expect(list().textContent).toContain("open the ESPN draft room on your computer");
  });

  it("opens the form where a league is filled in when the page asks for that", async () => {
    const { fetch } = server();
    bar(fetch, {}, new Memory(), { choose: 1 });
    await settle();
    expect(document.activeElement).toBe(input("Sleeper league link"));
    cleanup();
    bar(fetch, {}, new Memory(), { choose: 0 });
    await settle();
    expect(screen.queryByLabelText("Sleeper league link")).toBeNull();
  });

  it("brings the reader to the box to do, each time it is pressed", () => {
    const { fetch } = server();
    bar(fetch, { source: { kind: "espn", id: "1" }, settingsRead: true, slot: 0 });
    fireEvent.click(screen.getByRole("button", { name: /to do$/ }));
    const spot = [...document.querySelectorAll<HTMLElement>(".ots-ready-fix")].find((b) =>
      /spot/i.test(b.closest("li, p")?.textContent ?? ""),
    )!;
    fireEvent.click(spot);
    const at = document.activeElement;
    expect(at?.closest("[data-field]")?.getAttribute("data-field")).toBe("slot");
    (at as HTMLElement).blur();
    fireEvent.click(spot);
    expect(document.activeElement).toBe(at);
  });
});
