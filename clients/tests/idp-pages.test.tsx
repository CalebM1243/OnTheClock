/** Before the draft, a league that starts defenders is told on the League page, the prep
 * pages (Board and the rest) and Practice that we don't rate them (#1126). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { IDP_NOTICE } from "../src/core/idp";
import type { LeagueFormat } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { saveChoice, loadSleeperKind, type LeagueFetch } from "../src/league/load";
import { NO_DEFENDERS } from "../src/practice/cant-copy";
import type { Client, PracticeFetch } from "../src/practice/load";
import { SetupForm } from "../src/practice/Setup";
import { setupFromKnown } from "../src/site/espn-known";
import { LeagueBar } from "../src/site/LeagueBar";
import { rememberEspn, rememberPlatform, rememberSleeper } from "../src/site/league-link";
import {
  DEFAULT_SETUP,
  cleanSetup,
  loadSetup,
  saveSetup,
  setupFromSleeper,
} from "../src/site/league-setup";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  constructor() {
    this.data.set("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  }
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const answer = (status: number, body: unknown = {}) => ({
  status,
  json: () => Promise.resolve(body),
});

const FORMAT = (defenders: number): LeagueFormat => ({
  teams: 12,
  lineup: "1qb",
  scoring: "ppr",
  bench: 6,
  flex: 1,
  tePremium: 0,
  kicker: true,
  defenders,
  slots: {},
  passTd: null,
  draftType: "snake",
  reversalRound: 0,
  slot: null,
  budget: 200,
  maxKeepers: null,
  draftDate: null,
  drafted: false,
  catchPoints: null,
  formatName: "",
  leagueBudget: null,
  leagueTeams: null,
  scoringLeftOut: [],
});

describe("the setup", () => {
  it("keeps the defender spots a Sleeper league read has", () => {
    expect(setupFromSleeper(FORMAT(5), LEAGUE).defenders).toBe(5);
    expect(setupFromSleeper(FORMAT(0), LEAGUE).defenders).toBe(0);
    // An older server sends no count.
    const { defenders: _none, ...old } = FORMAT(0);
    expect(setupFromSleeper(old as LeagueFormat, LEAGUE).defenders).toBe(0);
  });

  it("is cleared by an ESPN fill and by a bad saved value", () => {
    const filled = cleanSetup({ defenders: 5 });
    expect(filled.defenders).toBe(5);
    expect(cleanSetup({ defenders: -1 }, filled).defenders).toBe(5);
    expect(cleanSetup({ defenders: "7" }, filled).defenders).toBe(5);
    expect(cleanSetup({ defenders: 99 }, filled).defenders).toBe(5);
    const espn = setupFromKnown(
      {
        leagueId: "1",
        name: null,
        teams: null,
        draftSlot: null,
        scoring: null,
        tePremium: null,
        passTd: null,
        auction: null,
        budget: null,
        slots: {},
      } as never,
      filled,
    );
    expect(espn.defenders).toBe(0);
  });
});

describe("switching leagues", () => {
  const idp = () => {
    const store = new Store();
    saveSetup(store, {
      ...DEFAULT_SETUP,
      platform: "sleeper",
      source: { kind: "sleeper", id: LEAGUE },
      defenders: 5,
    });
    return store;
  };

  it.each([
    [
      "another Sleeper league",
      (s: Store) => {
        rememberPlatform(s, "sleeper");
        rememberSleeper(s, { leagueId: "1180208371531350017", username: "me" });
      },
    ],
    [
      "an ESPN league",
      (s: Store) => {
        rememberPlatform(s, "espn");
        rememberEspn(s, "7");
      },
    ],
  ])("forgets the old league's defenders on choosing %s", (_name, choose) => {
    const store = idp();
    choose(store);
    expect(loadSetup(store).defenders).toBe(0);
  });

  it("keeps them when the same league is chosen again", () => {
    const store = idp();
    rememberPlatform(store, "sleeper");
    rememberSleeper(store, { leagueId: LEAGUE, username: "me" });
    expect(loadSetup(store).defenders).toBe(5);
  });
});

describe("the prep pages' league bar", () => {
  const bar = (defenders: number) =>
    render(
      <LeagueBar
        setup={{ ...DEFAULT_SETUP, defenders }}
        onChange={() => undefined}
        storage={new Store()}
        serverUrl="https://x.test"
        token={TOKEN}
        fetch={() => Promise.resolve(answer(404))}
      />,
    );

  it("says we don't rate defenders when the league starts some", () => {
    bar(5);
    expect(screen.getByText(IDP_NOTICE)).toBeTruthy();
  });

  it("says nothing in a league that starts none", () => {
    bar(0);
    expect(screen.queryByText(IDP_NOTICE)).toBeNull();
  });
});

describe("the League page", () => {
  const view = (defenders: unknown) => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "me", name: "Office League" });
    const fetch: LeagueFetch = (url) =>
      Promise.resolve(
        url.endsWith("/format") ? answer(200, { guillotine: false, defenders }) : answer(404),
      );
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => 0} />);
  };

  it("says it under the league's name once the server says defenders start", async () => {
    view(5);
    expect(await screen.findByText(IDP_NOTICE)).toBeTruthy();
  });

  it("says nothing when none start, or when the server sends no count", async () => {
    view(0);
    await waitFor(() => expect(screen.getByText("Office League")).toBeTruthy());
    expect(screen.queryByText(IDP_NOTICE)).toBeNull();
    cleanup();
    view(undefined);
    await waitFor(() => expect(screen.getByText("Office League")).toBeTruthy());
    expect(screen.queryByText(IDP_NOTICE)).toBeNull();
  });
});

describe("loadSleeperKind", () => {
  const read = (status: number, body: unknown) =>
    loadSleeperKind(() => Promise.resolve(answer(status, body)), "https://x.test", TOKEN, LEAGUE);

  it("reads the defender count with the kind, and is null on a failed read", async () => {
    expect((await read(200, { guillotine: true, defenders: 3 }))?.defenders).toBe(3);
    expect((await read(200, { guillotine: false, defenders: "x" }))?.defenders).toBe(0);
    expect(await read(404, { detail: "no" })).toBeNull();
  });
});

describe("Practice", () => {
  const SLEEPER = {
    ...DEFAULT_SETUP,
    teams: 12,
    source: { kind: "sleeper" as const, id: LEAGUE, name: "Office League" },
  };
  const practice = (defenders: number) => {
    const posts: Record<string, unknown>[] = [];
    const fetch: PracticeFetch = (_url, init) => {
      if (init.method === "POST") {
        posts.push(JSON.parse(init.body ?? "{}") as Record<string, unknown>);
        return Promise.resolve(answer(200, { draftId: "d" }));
      }
      const teams = Array.from({ length: 12 }, (_, i) => ({ teamId: `${i}`, name: `T${i}` }));
      return Promise.resolve(answer(200, { teams, defenders }));
    };
    const api: Client = { fetch, baseUrl: "https://otc.example", token: TOKEN };
    render(<SetupForm api={api} setup={SLEEPER} onStarted={() => undefined} tab={null} />);
    return posts;
  };

  it("leaves the defenders out: it says so and starts from the settings", async () => {
    const posts = practice(5);
    expect(await screen.findByText(NO_DEFENDERS)).toBeTruthy();
    expect(screen.queryByLabelText("Which team is yours?")).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: "Practice with your scoring and 12 teams" }),
    );
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).not.toHaveProperty("sleeperLeague");
  });

  it("asks which team is yours in a league that starts no defenders", async () => {
    practice(0);
    expect(await screen.findByLabelText("Which team is yours?")).toBeTruthy();
    expect(screen.queryByText(NO_DEFENDERS)).toBeNull();
  });
});
