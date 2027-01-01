// "Fill in from Yahoo" in the league row's form (#1396), and the row reading a Yahoo league
// chosen on the League page by itself. Made-up league. While Yahoo is switched off nothing
// is asked of the server and nothing about Yahoo shows.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import type { JSX } from "preact";
import { useState } from "preact/hooks";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { LeagueFormat, YahooSetupOut } from "../src/core/api.gen";
import { loadPlatform, loadYahooChoice } from "../src/league/load";
import { forgetAccountProbe, probeAccount } from "../src/site/account-probe";
import { LeagueBar } from "../src/site/LeagueBar";
import { loadLeagueForm } from "../src/site/league-form-later";
import { rememberPlatform, rememberYahoo } from "../src/site/league-link";
import { loadSetupWithLeague } from "../src/site/league-link";
import { loadSetup, saveSetup, type LeagueSetup } from "../src/site/league-setup";
import { YAHOO_AGAIN, YAHOO_DOWN } from "../src/site/problem-words";
import { loadReady } from "../src/site/ready";

// What "Change" opens is a script of its own: here before the page is drawn.
beforeAll(async () => void (await loadLeagueForm()));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});

const SERVER = "https://otc.example";
const ID = "461000006288";
const OTHER = "461000000042";

const LEAGUE: LeagueFormat = {
  teams: 10,
  lineup: "sf",
  scoring: "half",
  bench: 6,
  flex: 1,
  tePremium: 0,
  kicker: true,
  slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPER_FLEX: 1, K: 1, DEF: 1, BN: 6 },
  passTd: 6,
  defenders: 0,
  draftType: "snake",
  reversalRound: 0,
  formatName: "",
  slot: 7,
  budget: 200,
  maxKeepers: null,
  draftDate: 1_820_000_000_000,
  drafted: false,
  scoringLeftOut: [],
  catchPoints: null,
  leagueTeams: null,
  leagueBudget: null,
};

const READ: YahooSetupOut = {
  teamName: null,
  leagueName: "Made Up League",
  status: "pre_draft",
  unread: [],
  scoringNotRead: 0,
  league: LEAGUE,
};

const LISTED = [
  { leagueId: ID, name: "Made Up League", teams: 10, season: "2027", status: "pre_draft" },
];
const SECOND = { leagueId: OTHER, name: "Second One", teams: 12, season: "2027", status: "x" };

class Memory {
  data: Record<string, string> = {};
  getItem(key: string): string | null {
    return this.data[key] ?? null;
  }
  setItem(key: string, value: string): void {
    this.data[key] = value;
  }
}

type Answer = { status: number; body: unknown };

function server(answers: Record<string, Answer>) {
  const asked: string[] = [];
  const fetch = (url: string) => {
    asked.push(url);
    const found = Object.entries(answers).find(([end]) => url.endsWith(end))?.[1];
    const { status, body } = found ?? { status: 404, body: { detail: "nothing here" } };
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  const yahoo = (): string[] => asked.filter((url) => url.includes("/api/v1/yahoo/"));
  return { fetch, yahoo };
}

/** The server's `GET /auth/me`, with the Yahoo switch on or off for this account. */
async function switched(on: boolean): Promise<void> {
  forgetAccountProbe();
  const body = { google: true, signedIn: true, features: on ? ["yahoo_leagues"] : [] };
  vi.stubGlobal("fetch", () =>
    Promise.resolve(new Response(JSON.stringify(body), { status: 200 })),
  );
  await probeAccount();
}

function Row(props: { storage: Memory; fetch: ReturnType<typeof server>["fetch"] }): JSX.Element {
  const [setup, setSetup] = useState<LeagueSetup>(() => loadSetupWithLeague(props.storage));
  return (
    <LeagueBar
      setup={setup}
      onChange={setSetup}
      storage={props.storage}
      serverUrl={SERVER}
      token="key-0123456789"
      fetch={props.fetch}
    />
  );
}

const open = (): void => {
  fireEvent.click(screen.getByRole("button", { name: "Change" }));
};
const later = (): Promise<void> => new Promise((done) => setTimeout(done, 30));
const yahooButtons = (): string[] =>
  screen
    .queryAllByRole("button")
    .map((b) => b.textContent ?? "")
    .filter((text) => text.includes("Yahoo"));

describe("while Yahoo is switched off", () => {
  it("asks the server nothing about Yahoo and offers nothing from it", async () => {
    await switched(false);
    const api = server({ "/api/v1/yahoo/leagues": { status: 200, body: LISTED } });
    render(<Row storage={new Memory()} fetch={api.fetch} />);
    open();
    await screen.findByText("Fill in from a league");
    await later();
    expect(api.yahoo()).toEqual([]);
    expect(document.body.textContent).not.toContain("Yahoo");
  });

  it("is the same when the account check never answers", async () => {
    forgetAccountProbe();
    vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
    const api = server({ "/api/v1/yahoo/leagues": { status: 200, body: LISTED } });
    render(<Row storage={new Memory()} fetch={api.fetch} />);
    open();
    await screen.findByText("Fill in from a league");
    await later();
    expect(api.yahoo()).toEqual([]);
    expect(document.body.textContent).not.toContain("Yahoo");
  });
});

describe("Fill in from Yahoo", () => {
  it("fills in the one league in a press, and makes it the League page's league", async () => {
    await switched(true);
    const storage = new Memory();
    const api = server({
      "/api/v1/yahoo/leagues": { status: 200, body: LISTED },
      [`/yahoo/leagues/${ID}/setup`]: { status: 200, body: READ },
    });
    render(<Row storage={storage} fetch={api.fetch} />);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Fill in from Yahoo" }));
    await waitFor(() => expect(loadSetup(storage).source.kind).toBe("yahoo"));
    const setup = loadSetup(storage);
    expect(setup.source).toEqual({ kind: "yahoo", id: ID, name: "Made Up League" });
    expect([setup.teams, setup.scoring, setup.passTd, setup.slot]).toEqual([10, "half", 6, 7]);
    expect(setup.settingsRead).toBe(true);
    expect(loadPlatform(storage)).toBe("yahoo");
    expect(loadYahooChoice(storage)).toMatchObject({ leagueId: ID, name: "Made Up League" });
    expect(loadReady(storage).facts[`yahoo:${ID}`]?.dateMs).toBe(LEAGUE.draftDate);
    expect(await screen.findAllByText(/Filled in from your Yahoo league\./)).not.toHaveLength(0);
    expect(document.querySelector(".ots-league-line strong")?.textContent).toBe("Made Up League");
    // Yahoo's source line stands under the row from then on.
    expect(
      screen.getByRole("link", { name: "Fantasy data provided by Yahoo Fantasy" }),
    ).toBeTruthy();
    // One list, one read: nothing is asked twice.
    expect(api.yahoo().filter((url) => url.endsWith("/setup"))).toHaveLength(1);
  });

  it("names each league when the account has several", async () => {
    await switched(true);
    const api = server({ "/api/v1/yahoo/leagues": { status: 200, body: [...LISTED, SECOND] } });
    render(<Row storage={new Memory()} fetch={api.fetch} />);
    open();
    await screen.findByRole("button", { name: "Fill in from Yahoo: Second One" });
    expect(yahooButtons()).toEqual([
      "Fill in from Yahoo: Made Up League",
      "Fill in from Yahoo: Second One",
    ]);
  });

  it("offers nothing to an account with no Yahoo league, or one not connected", async () => {
    await switched(true);
    for (const answer of [
      { status: 200, body: [] },
      { status: 424, body: { detail: "Connect your Yahoo account first." } },
      { status: 503, body: { detail: "Yahoo is unavailable." } },
    ]) {
      const api = server({ "/api/v1/yahoo/leagues": answer });
      render(<Row storage={new Memory()} fetch={api.fetch} />);
      open();
      await screen.findByText("Fill in from a league");
      await waitFor(() => expect(api.yahoo()).toHaveLength(1));
      await later();
      expect(yahooButtons()).toEqual([]);
      cleanup();
    }
  });

  it.each([
    [424, { detail: YAHOO_AGAIN }, YAHOO_AGAIN],
    [503, { detail: "Yahoo is unavailable." }, YAHOO_DOWN],
  ])(
    "says why when the league can't be read (%i), and changes nothing",
    async (status, body, said) => {
      await switched(true);
      const storage = new Memory();
      const api = server({
        "/api/v1/yahoo/leagues": { status: 200, body: LISTED },
        [`/yahoo/leagues/${ID}/setup`]: { status, body },
      });
      render(<Row storage={storage} fetch={api.fetch} />);
      open();
      fireEvent.click(await screen.findByRole("button", { name: "Fill in from Yahoo" }));
      expect(await screen.findByText(said)).toBeTruthy();
      expect(loadSetup(storage).source.kind).toBe("typed");
      expect(loadPlatform(storage)).toBe("sleeper");
    },
  );

  it("leads for a Yahoo league, with the other sites folded away", async () => {
    await switched(true);
    const storage = new Memory();
    saveSetup(storage, {
      ...loadSetup(storage),
      settingsRead: true,
      source: { kind: "yahoo", id: ID, name: "Made Up League" },
    });
    const api = server({ "/api/v1/yahoo/leagues": { status: 200, body: LISTED } });
    render(<Row storage={storage} fetch={api.fetch} />);
    open();
    await screen.findByRole("button", { name: "Fill in from Yahoo" });
    const fold = screen.getByText("Fill in from another site").closest("details");
    expect(fold?.open).toBe(false);
    expect(fold?.textContent).toContain("Sleeper");
  });
});

describe("a Yahoo league chosen on the League page", () => {
  it("is read by itself when a prep page opens, without a username", async () => {
    const storage = new Memory();
    rememberPlatform(storage, "yahoo");
    rememberYahoo(storage, { leagueId: ID, name: "Made Up League" });
    const api = server({ [`/yahoo/leagues/${ID}/setup`]: { status: 200, body: READ } });
    render(<Row storage={storage} fetch={api.fetch} />);
    await waitFor(() => expect(loadSetup(storage).settingsRead).toBe(true));
    expect(loadSetup(storage)).toMatchObject({ teams: 10, slot: 7, scoring: "half" });
    await later();
    expect(api.yahoo().filter((url) => url.endsWith("/setup"))).toHaveLength(1);
    expect(api.yahoo().some((url) => url.includes("user="))).toBe(false);
    expect(document.body.textContent).not.toContain("Sleeper username");
  });

  it("keeps the guessed numbers and says so when Yahoo wants connecting again", async () => {
    const storage = new Memory();
    rememberPlatform(storage, "yahoo");
    rememberYahoo(storage, { leagueId: ID, name: "Made Up League" });
    const api = server({
      [`/yahoo/leagues/${ID}/setup`]: { status: 424, body: { detail: YAHOO_AGAIN } },
    });
    render(<Row storage={storage} fetch={api.fetch} />);
    expect(await screen.findByText(YAHOO_AGAIN)).toBeTruthy();
    expect(loadSetupWithLeague(storage).settingsRead).toBe(false);
    // Connecting is the only cure: the read isn't tried again by itself.
    await later();
    expect(api.yahoo()).toHaveLength(1);
  });
});
