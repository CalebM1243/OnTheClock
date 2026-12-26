// The draft prep pages keeping up with a Yahoo league, and offering only what works for one
// (#1508). Made-up league.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import { CheatSheetApp } from "../src/cheatsheet/CheatSheetApp";
import type { LeagueFormat, LeagueReadOut, YahooSetupOut } from "../src/core/api.gen";
import { KeepersApp } from "../src/keepers/KeepersApp";
import { PracticeApp } from "../src/practice/PracticeApp";
import { ScoutingApp } from "../src/scouting/ScoutingApp";
import {
  LAST_READ_KEY,
  newsOf,
  NO_ORDER_MS,
  rememberRead,
  STALE_MS,
  wantsRead,
} from "../src/site/last-read";
import { loadSetup, saveSetup, setupFromYahoo, type LeagueSetup } from "../src/site/league-setup";
import { loadReady, rememberFacts } from "../src/site/ready";
import { SAVED_LEAGUE_KEYS } from "../src/site/saved-league";

afterEach(cleanup);

const SERVER = "https://otc.example";
const ID = "461000006288";

const LEAGUE: LeagueFormat = {
  teams: 12,
  lineup: "1qb",
  scoring: "half",
  bench: 6,
  flex: 1,
  tePremium: 0,
  kicker: true,
  slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 },
  passTd: 4,
  defenders: 0,
  draftType: "snake",
  reversalRound: 0,
  formatName: "",
  slot: null,
  budget: 200,
  maxKeepers: null,
  draftDate: null,
  drafted: false,
  scoringLeftOut: [],
  catchPoints: null,
  leagueTeams: null,
  leagueBudget: null,
};

const setupAnswer = (change: Partial<LeagueFormat> = {}): YahooSetupOut => ({
  teamName: null,
  leagueName: "Made Up League",
  status: "pre_draft",
  unread: [],
  scoringNotRead: 0,
  league: { ...LEAGUE, ...change },
});

const rosterAnswer = (players: LeagueReadOut["players"]): LeagueReadOut => ({
  leagueName: "Made Up League",
  league: LEAGUE,
  players,
  costSeason: null,
  roundsEarlier: 0,
});

const PLAYER = {
  playerId: "1",
  name: "Ann Back",
  position: "RB",
  team: "KC",
  points: 250,
  round: null,
  price: null,
  drafted: false,
};

function store() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
  };
}

/** A browser that filled in the Yahoo league when the answer was `read`. */
function filled(read: YahooSetupOut, change: Partial<LeagueSetup> = {}, at = Date.now()) {
  const kept = store();
  const patch = setupFromYahoo(read, ID);
  saveSetup(kept, { ...loadSetup(kept), settingsRead: true, ...patch, ...change });
  rememberRead(kept, patch, read.league.drafted, at);
  rememberFacts(kept, `yahoo:${ID}`, { dateMs: null, readAt: at, drafted: read.league.drafted });
  return kept;
}

/** The same storage under another object, as a page load ten minutes later sees it. */
const reopened = (kept: ReturnType<typeof store>) => {
  const reads = JSON.parse(kept.getItem(LAST_READ_KEY) ?? "{}") as Record<string, { at: number }>;
  for (const read of Object.values(reads)) read.at -= 600_000;
  kept.setItem(LAST_READ_KEY, JSON.stringify(reads));
  return { ...kept };
};

function server(answers: Record<string, { status: number; body: unknown }>) {
  const asked: string[] = [];
  const fetch = (url: string) => {
    asked.push(url);
    const found = Object.entries(answers).find(([part]) => url.includes(part))?.[1];
    const { status, body } = found ?? { status: 404, body: { detail: "nothing here" } };
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  const yahoo = () => asked.filter((url) => url.includes("/api/v1/yahoo/"));
  return { fetch, asked, yahoo };
}

const setupRoute = (change: Partial<LeagueFormat>) => ({
  [`/yahoo/leagues/${ID}/setup`]: { status: 200, body: setupAnswer(change) },
});
const later = () => new Promise((done) => setTimeout(done, 30));

describe("reading the league again", () => {
  const read = setupAnswer({ slot: 3 });

  it("is wanted before the order is set, after a day, and never after the draft", () => {
    const before = filled(setupAnswer(), {}, 1000);
    expect(wantsRead(before, loadSetup(before), { drafted: false }, 1001 + NO_ORDER_MS)).toBe(true);
    const set = filled(read, {}, 1000);
    expect(wantsRead(set, loadSetup(set), { drafted: false }, 1001)).toBe(false);
    expect(wantsRead(set, loadSetup(set), { drafted: false }, 1001 + STALE_MS)).toBe(true);
    expect(wantsRead(set, loadSetup(set), { drafted: true }, 1001 + STALE_MS)).toBe(false);
  });

  it("takes only what the person left as it was read", () => {
    const kept = filled(setupAnswer(), { slot: 5, teams: 10 });
    const patch = setupFromYahoo(setupAnswer({ slot: 3, scoring: "ppr" }), ID);
    expect(newsOf(kept, loadSetup(kept), patch)).toEqual({ scoring: "ppr" });
  });

  it("takes only an unknown spot when no read was kept", () => {
    const kept = filled(setupAnswer());
    kept.setItem(LAST_READ_KEY, "not json");
    const patch = setupFromYahoo(setupAnswer({ slot: 3, scoring: "ppr" }), ID);
    expect(newsOf(kept, loadSetup(kept), patch)).toEqual({ slot: 3 });
  });

  it("is forgotten with the saved league", () => {
    expect(SAVED_LEAGUE_KEYS).toContain(LAST_READ_KEY);
  });
});

describe("Practice with a Yahoo league", () => {
  const open = (kept: ReturnType<typeof store>, fetch: ReturnType<typeof server>["fetch"]) =>
    render(<PracticeApp serverUrl={SERVER} storage={kept} fetch={fetch} />);
  const spot = () => screen.getByLabelText<HTMLSelectElement>("Draft spot").value;

  it("starts at the person's own spot once the order is set", async () => {
    const kept = filled(setupAnswer());
    const first = server(setupRoute({}));
    open(kept, first.fetch);
    await later();
    expect(spot()).toBe("0");
    cleanup();

    const second = server(setupRoute({ slot: 3 }));
    open(reopened(kept), second.fetch);
    await waitFor(() => expect(spot()).toBe("3"));
    expect(screen.getByText("Yahoo has your draft spot: pick 3.")).toBeTruthy();
    expect(second.yahoo()).toHaveLength(1);
  });

  it("keeps a spot typed by hand", async () => {
    const kept = filled(setupAnswer(), { slot: 8 });
    const next = server(setupRoute({ slot: 3 }));
    open(kept, next.fetch);
    await later();
    expect(spot()).toBe("8");
    expect(loadSetup(kept).slot).toBe(8);
  });

  it("has picks entered by hand when the Draft page asked for that", () => {
    globalThis.location.hash = "#by-hand";
    open(filled(setupAnswer({ slot: 3 })), server({}).fetch);
    globalThis.location.hash = "";
    expect(
      screen.getByRole<HTMLInputElement>("radio", { name: "I enter every pick" }).checked,
    ).toBe(true);
  });

  it("offers the league's settings, not its managers", () => {
    open(filled(setupAnswer({ slot: 3 })), server({}).fetch);
    expect(screen.queryByText("This league's managers")).toBeNull();
    expect(screen.queryByText("Practice with")).toBeNull();
  });

  it("changes nothing when Yahoo can't be read, or after the draft", async () => {
    const down = server({ "/setup": { status: 503, body: {} } });
    const kept = filled(setupAnswer());
    open(kept, down.fetch);
    await later();
    expect(loadSetup(kept).slot).toBe(0);
    cleanup();

    const done = filled(setupAnswer({ drafted: true }));
    const unasked = server(setupRoute({ slot: 3 }));
    open(done, unasked.fetch);
    await later();
    expect(unasked.yahoo()).toEqual([]);
  });

  it("learns the draft happened and asks no more", async () => {
    const kept = reopened(filled(setupAnswer()));
    const api = server(setupRoute({ slot: 3, drafted: true }));
    open(kept, api.fetch);
    await waitFor(() => expect(loadReady(kept).facts[`yahoo:${ID}`]?.drafted).toBe(true));
    cleanup();
    open(reopened(kept), api.fetch);
    await later();
    expect(api.yahoo()).toHaveLength(1);
  });
});

const PAGES = {
  board: (kept: ReturnType<typeof store>, fetch: ReturnType<typeof server>["fetch"]) => (
    <BoardApp serverUrl={SERVER} storage={kept} fetch={fetch} />
  ),
  "cheat sheet": (kept: ReturnType<typeof store>, fetch: ReturnType<typeof server>["fetch"]) => (
    <CheatSheetApp serverUrl={SERVER} storage={kept} fetch={fetch} />
  ),
  practice: (kept: ReturnType<typeof store>, fetch: ReturnType<typeof server>["fetch"]) => (
    <PracticeApp serverUrl={SERVER} storage={kept} fetch={fetch} />
  ),
  keepers: (kept: ReturnType<typeof store>, fetch: ReturnType<typeof server>["fetch"]) => (
    <KeepersApp serverUrl={SERVER} storage={kept} fetch={fetch} />
  ),
  scouting: (kept: ReturnType<typeof store>, fetch: ReturnType<typeof server>["fetch"]) => (
    <ScoutingApp serverUrl={SERVER} storage={kept} fetch={fetch} />
  ),
};

/** What a person is asked to do: buttons, links, folds and boxes to type into. The words
 * inside a list of choices are settings, not something to do. */
const offered = (): string =>
  [...document.querySelectorAll("button, label, summary, a.ot-btn")]
    .filter((el) => el.querySelector("select") === null)
    .map((el) => el.textContent ?? "")
    .join(" | ");

describe.each(Object.entries(PAGES))("the %s page with a Yahoo league", (_name, page) => {
  it("offers nothing from Sleeper, and reads the league once", async () => {
    const api = server(setupRoute({ slot: 3 }));
    const setups = (): string[] => api.yahoo().filter((url) => url.endsWith("/setup"));
    render(page(filled(setupAnswer({ slot: 3 }), {}, 0), api.fetch));
    await waitFor(() => expect(setups()).toHaveLength(1));
    await later();
    expect(offered()).not.toContain("Sleeper");
    expect(setups()).toHaveLength(1);
  });

  it("asks Yahoo nothing when the read is fresh", async () => {
    const api = server({});
    render(page(filled(setupAnswer({ slot: 3 })), api.fetch));
    await later();
    expect(api.yahoo().filter((url) => url.endsWith("/setup"))).toEqual([]);
  });
});

describe("Keepers with a Yahoo league", () => {
  const FILL = { name: "Fill in my players" };
  const route = `/yahoo/leagues/${ID}/keepers`;

  function open(status: number, body: unknown) {
    const api = server({ [route]: { status, body } });
    render(
      <KeepersApp
        serverUrl={SERVER}
        storage={filled(setupAnswer({ slot: 3 }))}
        fetch={api.fetch}
      />,
    );
    return api;
  }

  const tap = () => fireEvent.click(screen.getByRole("button", FILL));

  it("fills in the person's own players in one tap, and leaves each cost to them", async () => {
    const api = open(200, rosterAnswer([PLAYER]));
    expect(api.yahoo()).toEqual([]);
    expect(document.querySelector(".otk-fill-from")?.textContent).toBe(
      "From Made Up League on Yahoo",
    );
    tap();
    await screen.findByText("Yahoo doesn't say what a keeper costs, so fill in each round.");
    expect(screen.getByLabelText<HTMLInputElement>("Costs round").value).toBe("");
    expect(api.yahoo()).toEqual([`${SERVER}/api/v1${route}`]);
    expect(screen.queryByLabelText("Your Sleeper username")).toBeNull();
  });

  it("says which draft filled the rounds when last season's team was read", async () => {
    open(200, { ...rosterAnswer([{ ...PLAYER, round: 4, drafted: true }]), costSeason: "2025" });
    tap();
    await screen.findByText("Costs are the 2025 draft's rounds.");
    expect(screen.getByLabelText<HTMLInputElement>("Costs round").value).toBe("4");
  });

  it.each([
    [200, rosterAnswer([]), "Your team has no players on Yahoo yet. Add your players by name."],
    [
      424,
      { detail: "Connect your Yahoo account first." },
      "Connect your Yahoo account first. Or add your players by name.",
    ],
    [
      503,
      { detail: "Yahoo is unavailable. Try again in a few minutes." },
      "Yahoo is unavailable. Try again in a few minutes. Or add your players by name.",
    ],
  ])("says what happened on a %i", async (status, body, words) => {
    open(status, body);
    tap();
    expect((await screen.findByRole("alert")).textContent).toBe(words);
    expect(screen.queryByText("Change league or username")).toBeNull();
    expect(screen.queryByText("Read my keepers from Sleeper")).toBeNull();
    expect(screen.queryByText("Connect Yahoo") !== null).toBe(status === 424);
    expect(screen.getByLabelText("Add a player (type a name)")).toBeTruthy();
  });
});
