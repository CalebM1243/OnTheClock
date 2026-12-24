/** Before the draft, a league that starts defenders is told on the League page, the prep
 * pages (Board and the rest) and Practice that we don't rate them (#1126). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { IDP_NOTICE } from "../src/core/idp";
import type { LeagueFormat } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import {
  saveChoice,
  loadSleeperGuillotine,
  loadSleeperKind,
  type LeagueFetch,
} from "../src/league/load";
import { PracticeApp } from "../src/practice/PracticeApp";
import { setupFromKnown } from "../src/site/espn-known";
import { LeagueBar } from "../src/site/LeagueBar";
import {
  rememberEspn,
  rememberLinked,
  rememberPlatform,
  rememberSleeper,
} from "../src/site/league-link";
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
    [
      "a tapped alert's league",
      (s: Store) =>
        rememberLinked(s, {
          platform: "sleeper",
          leagueId: "1180208371531350017",
          username: "me",
          tab: "lineup",
        }),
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

  it("reads the guillotine flag and the defender count, and is null on a failed read", async () => {
    expect(await read(200, { guillotine: true, defenders: 3 })).toEqual({
      guillotine: true,
      defenders: 3,
    });
    expect(await read(200, { guillotine: false, defenders: "x" })).toEqual({
      guillotine: false,
      defenders: 0,
    });
    expect(await read(404, { detail: "no" })).toBeNull();
  });

  it("keeps the guillotine reader's answers", async () => {
    const guillotine = (status: number, body: unknown) =>
      loadSleeperGuillotine(
        () => Promise.resolve(answer(status, body)),
        "https://x.test",
        TOKEN,
        LEAGUE,
      );
    expect(await guillotine(200, { guillotine: true })).toBe(true);
    expect(await guillotine(404, { guillotine: true })).toBe(false);
  });
});

describe("Practice", () => {
  const practice = (defenders: number) => {
    const fetch = (url: string) =>
      Promise.resolve(
        url.includes("/leagues/")
          ? answer(200, { teams: [{ teamId: "4", name: "Gridiron Gurus" }], defenders })
          : answer(404),
      );
    render(
      <PracticeApp
        serverUrl="https://otc.example"
        storage={new Store()}
        fetch={fetch as never}
        createClient={() => ({
          start: () => undefined,
          stop: () => undefined,
          retry: () => undefined,
        })}
      />,
    );
    fireEvent.click(screen.getByRole("radio", { name: "Sleeper league" }));
    fireEvent.input(screen.getByLabelText(/Sleeper league link/), {
      target: { value: `https://sleeper.com/leagues/${LEAGUE}/team` },
    });
    fireEvent.click(screen.getByRole("button", { name: "Find my league's teams" }));
  };

  it("says so when the league is read, before any team is chosen, and offers the settings", async () => {
    practice(5);
    expect(await screen.findByText(IDP_NOTICE)).toBeTruthy();
    expect(screen.queryByLabelText("Which team is yours?")).toBeNull();
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: "Start the practice draft" }).disabled,
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Practice from the settings" }));
    expect(screen.getByRole("radio", { name: "Settings" }).getAttribute("aria-checked")).toBe(
      "true",
    );
  });

  it("asks which team is yours in a league that starts no defenders", async () => {
    practice(0);
    expect(await screen.findByLabelText("Which team is yours?")).toBeTruthy();
    expect(screen.queryByText(IDP_NOTICE)).toBeNull();
  });
});
