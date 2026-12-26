/** An ESPN league this browser has seen keeps its name, its owner is not sent back to the
 * first step (#1455). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { EspnLeagueKept } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { loadMyLeagues } from "../src/league/all-leagues";
import { EspnSteps } from "../src/league/EspnSteps";
import { LeagueChooser } from "../src/league/LeagueChooser";
import { rememberEspnLeagues } from "../src/league/load";
import {
  ESPN_NAMES_KEY,
  keepEspnLeagues,
  keptEspnLeague,
  keptEspnLeagues,
} from "../src/site/espn-names";
import { clearSavedLeague } from "../src/site/saved-league";

afterEach(cleanup);

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

const league = (extra: Partial<EspnLeagueKept> = {}): EspnLeagueKept => ({
  leagueId: "4242",
  name: "Neighborhood League",
  season: 2027,
  readAt: "",
  teams: 10,
  drafted: false,
  seasonOver: false,
  guillotine: false,
  slots: {},
  pictures: {},
  leagueKind: null,
  ...extra,
});

const listed = (store: Store, ...leagues: EspnLeagueKept[]): void =>
  rememberEspnLeagues(store, { kind: "ok", leagues }, "");

describe("the kept names", () => {
  it("keeps each league's name and season beside its number", () => {
    const store = new Store();
    listed(store, league(), league({ leagueId: "99", name: "Work League" }));
    expect(keptEspnLeague(store, "4242")).toEqual({
      id: "4242",
      name: "Neighborhood League",
      season: 2027,
    });
    expect(keptEspnLeague(store, "99")?.name).toBe("Work League");
  });

  it("outlives a read that no longer has the league", () => {
    const store = new Store();
    listed(store, league());
    listed(store);
    listed(store, league({ leagueId: "99", name: "Work League" }));
    expect(keptEspnLeague(store, "4242")?.name).toBe("Neighborhood League");
  });

  it("takes a new name from ESPN, and keeps the old one when a read has none", () => {
    const store = new Store();
    listed(store, league());
    listed(store, league({ name: "Renamed" }));
    expect(keptEspnLeague(store, "4242")?.name).toBe("Renamed");
    listed(store, league({ name: null }));
    expect(keptEspnLeague(store, "4242")?.name).toBe("Renamed");
  });

  it("is forgotten with the rest of the saved league", () => {
    const store = new Store();
    listed(store, league());
    clearSavedLeague(store);
    expect(keptEspnLeagues(store)).toEqual([]);
  });

  it("drops what it can't trust and cuts long names", () => {
    const store = new Store();
    store.setItem(ESPN_NAMES_KEY, "not json");
    expect(keptEspnLeagues(store)).toEqual([]);
    store.setItem(ESPN_NAMES_KEY, JSON.stringify([{ id: "../x", name: "a" }, null, 4]));
    expect(keptEspnLeagues(store)).toEqual([]);
    keepEspnLeagues(store, [{ id: "1", name: "n".repeat(500) }]);
    expect(keptEspnLeague(store, "1")?.name?.length).toBeLessThanOrEqual(100);
  });

  it("keeps the latest twenty", () => {
    const store = new Store();
    for (let i = 1; i <= 25; i += 1) keepEspnLeagues(store, [{ id: `${i}` }]);
    expect(keptEspnLeagues(store)).toHaveLength(20);
    expect(keptEspnLeague(store, "25")).not.toBeNull();
    expect(keptEspnLeague(store, "1")).toBeNull();
  });
});

describe("the steps", () => {
  it("shows a new person all three", () => {
    render(<EspnSteps phone={false} onLook={() => undefined} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.queryByRole("button", { name: "Set up another computer" })).toBeNull();
  });

  it("starts someone returning at their league, with the full steps a tap away", () => {
    render(<EspnSteps returning phone={false} onLook={() => undefined} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.queryByText("Get the Chrome extension")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Set up another computer" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });

  it("keeps the send button on a phone", () => {
    render(<EspnSteps returning phone onLook={() => undefined} />);
    expect(screen.getByRole("button", { name: "Send the link to my computer" })).toBeTruthy();
    expect(screen.queryByText(/needs a computer, once/)).toBeNull();
  });
});

describe("before the draft", () => {
  it("names the person's own team, else the league", async () => {
    const { BeforeDraft } = await import("../src/league/BeforeDraft");
    const practice = (yourTeam: string | null) => [
      {
        leagueId: "4242",
        name: "Neighborhood League",
        season: 2027,
        teams: 10,
        draftType: "snake",
        yourTeam,
        slots: {},
        readAgeSeconds: 0,
      },
    ];
    for (const [yourTeam, shown] of [
      ["Gridiron Gophers", "Gridiron Gophers"],
      [null, "Neighborhood League"],
    ] as const) {
      render(
        <BeforeDraft
          state={{ kind: "pre-draft", draftId: null }}
          tab="week"
          leagueId={null}
          espnId="4242"
          platform="espn"
          serverUrl="https://draft.example"
          token="t"
          storage={new Store()}
          now={() => Date.now()}
          fetch={(url) =>
            Promise.resolve({
              status: 200,
              json: () =>
                Promise.resolve(url.includes("practice/espn-leagues") ? practice(yourTeam) : []),
            })
          }
        />,
      );
      await waitFor(() =>
        expect(document.querySelector(".otl-spot-name")?.textContent).toBe(shown),
      );
      cleanup();
    }
  });
});

describe("after the read is dropped", () => {
  const none = (): Promise<{ status: number; json: () => Promise<unknown> }> =>
    Promise.resolve({ status: 200, json: () => Promise.resolve([]) });
  const chooser = (store: Store) =>
    render(
      <LeagueChooser
        serverUrl="https://draft.example"
        storage={store}
        fetch={none}
        token="t"
        onKey={() => undefined}
        platform="espn"
        onPlatform={() => undefined}
        choice={null}
        onSleeper={() => undefined}
        onEspn={() => undefined}
        onYahoo={() => undefined}
      />,
    );

  it("does not tell someone with a league here that they have none yet", async () => {
    const store = new Store();
    listed(store, league());
    chooser(store);
    await waitFor(() => screen.getByText(/What we read from ESPN has expired: open your league/));
    expect(screen.queryByText(/No ESPN league yet/)).toBeNull();
  });

  it("still says so to someone who never had one", async () => {
    chooser(new Store());
    await waitFor(() => screen.getByText(/No ESPN league yet/));
  });

  it("names a league the practice copy no longer has", async () => {
    const at = {
      serverUrl: "https://draft.example",
      token: "t",
      fetch: (url: string) =>
        Promise.resolve({
          status: 200,
          json: () => Promise.resolve(url.endsWith("/api/v1/espn/leagues") ? [league()] : []),
        }),
    };
    const mine = await loadMyLeagues(at, null);
    expect(mine.leagues.map((l) => l.name)).toEqual(["Neighborhood League"]);
  });
});
