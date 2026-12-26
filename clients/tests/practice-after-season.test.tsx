/** The Draft page's row to a practice draft (#1494): for someone with no league and for someone
 * whose league's season is over, and for nobody else. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { App, practiceFrom, type AppProps } from "../src/dashboard/app";
import type { TextStore } from "../src/dashboard/remembered";
import { ESPN_CHOICE_KEY, savePlatform } from "../src/league/load";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const OLD = "1180000000000000002";
const NEW = "1180000000000000009";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function league(leagueId: string, extra: Partial<SleeperUserLeague> = {}): SleeperUserLeague {
  return {
    leagueId,
    name: "Office League",
    teams: 12,
    guillotine: false,
    formatName: "",
    status: "pre_draft",
    draftId: "900009",
    draftStart: Date.now() + 86_400_000,
    season: "2028",
    previousLeagueId: null,
    lastSeason: false,
    ...extra,
  };
}

/** The page as someone whose chosen Sleeper league reads as `kind`. */
function open(
  kind: "drafted" | "over",
  leagues: readonly SleeperUserLeague[] = [],
  props: Partial<AppProps> = {},
): void {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      leagueId={OLD}
      leagueUser="me"
      readLeague={() =>
        Promise.resolve({
          state: { kind },
          name: "Office League",
          draftSlot: null,
          draftedId: "900002",
        })
      }
      loadLeagues={() => Promise.resolve({ kind: "ok", leagues })}
      {...props}
    />,
  );
}

const practice = () => screen.queryByRole("link", { name: "Practice a draft" });

describe("the Draft page's practice row (#1494)", () => {
  it("is there for someone with no league, on Practice's own settings", () => {
    render(<App serverUrl="https://draft.example" storage={new Store()} />);
    expect(practice()?.getAttribute("href")).toBe("/app/practice/");
    expect(screen.getByRole("link", { name: "Get ready for a draft" })).toBeTruthy();
  });

  it("opens a new practice draft on the finished league's settings", async () => {
    open("over");
    await screen.findByRole("link", { name: "See the season recap" });
    expect(practice()?.getAttribute("href")).toBe(`/app/practice/?league=${OLD}`);
    // The old draft itself is not what the row opens.
    expect(practice()?.getAttribute("href")).not.toContain("900002");
    expect(screen.getByRole("link", { name: "Get ready for a draft" })).toBeTruthy();
  });

  it("is not there while the season of a drafted league is on", async () => {
    open("drafted");
    await screen.findByRole("link", { name: "See your week" });
    expect(practice()).toBeNull();
  });

  it("leaves practice to the card of a renewed league that drafts next", async () => {
    open("over", [league(NEW, { previousLeagueId: OLD })]);
    await screen.findByRole("button", { name: "Go to this year's league" });
    // The new league leads the page, and its own card is where its draft is practiced.
    expect(practice()).toBeNull();
  });

  it("is not there while the page still reads the league", () => {
    open("over", [], { readLeague: () => new Promise(() => undefined) });
    expect(practice()).toBeNull();
  });
});

describe("practiceFrom", () => {
  it("names a finished ESPN league by its own number", () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "44556");
    expect(practiceFrom({ kind: "lobby", stage: "over" }, { leagueId: null, storage: store })).toBe(
      "/app/practice/?espn=44556",
    );
  });

  it("offers nothing for a chosen ESPN league whose draft is not known yet", () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "44556");
    expect(practiceFrom({ kind: "form" }, { leagueId: null, storage: store })).toBeNull();
  });

  it.each(["before", "after"] as const)("offers nothing at the stage %s", (stage) => {
    expect(
      practiceFrom({ kind: "lobby", stage }, { leagueId: OLD, storage: new Store() }),
    ).toBeNull();
  });

  it("falls back to Practice's own settings for a finished Yahoo league", () => {
    const store = new Store();
    savePlatform(store, "yahoo");
    expect(practiceFrom({ kind: "lobby", stage: "over" }, { leagueId: OLD, storage: store })).toBe(
      "/app/practice/",
    );
  });
});
