/** The League page's tabs once the season is over (#3175): the pages that have something, and
 * never another row while a visit lasts. */
import { cleanup, render, screen } from "@testing-library/preact";
import { act } from "preact/test-utils";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { afterIds, ROW_KEY } from "../src/league/after-tabs";
import { ClosedTab } from "../src/league/ClosedTab";
import { rememberNoMoves, rememberPlay } from "../src/league/kind";
import { LeagueApp } from "../src/league/LeagueApp";
import {
  ESPN_CHOICE_KEY,
  saveChoice,
  savePlatform,
  YAHOO_CHOICE_KEY,
  type LeagueFetch,
} from "../src/league/load";
import { SEASON_OVER } from "../src/league/off-season";
import { isOver, rememberOver } from "../src/league/over-leagues";
import type { Play } from "../src/league/play";
import { keepEspnLeagues } from "../src/site/espn-names";
import { rememberKind } from "../src/site/league-kind";
import { leagueCode } from "./league-code";
import { startOn } from "./more-tabs";

beforeAll(leagueCode);
afterEach(cleanup);

const LEAGUE = "1180208371531350016";
const ESPN = "222333";
const YAHOO = "461000012345";
const SEASON = ["This week", "Lineup", "Waivers", "Trades", "More"];
const AFTER = ["Off-season", "Recap", "Standings", "History", "More"];
const JANUARY = "2027-01-04T18:00:00Z";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

type Site = "sleeper" | "espn" | "yahoo";

/** A device that knows one league, played as `play`; `over`: and that its season is. */
function device(over: boolean, site: Site = "sleeper", play: Play = "usual"): Store {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
  savePlatform(store, site);
  if (site === "espn") {
    store.setItem(ESPN_CHOICE_KEY, ESPN);
    keepEspnLeagues(store, [{ id: ESPN, name: "L", season: 2026 }]);
  } else if (site === "yahoo") {
    store.setItem(YAHOO_CHOICE_KEY, JSON.stringify({ leagueId: YAHOO, name: "L" }));
  } else saveChoice(store, { leagueId: LEAGUE, username: "me", name: "L" });
  const id = { sleeper: LEAGUE, espn: ESPN, yahoo: YAHOO }[site];
  rememberPlay(store, `${site}:${id}`, play);
  if (over) rememberOver({ storage: store, platform: site }, id);
  return store;
}

const fetch: LeagueFetch = () => Promise.resolve({ status: 404, json: () => Promise.resolve({}) });

function visit(store: Store, day: string, extra: Record<string, unknown> = {}): string[] {
  const now = (): number => Date.parse(day);
  render(
    <LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={now} {...extra} />,
  );
  return tabs();
}

const tabs = (): string[] =>
  [...screen.getByRole("group", { name: "Section" }).querySelectorAll("button")].map(
    (b) => b.textContent ?? "",
  );

describe("the tabs of a league whose season is over", () => {
  it.each([
    ["the Monday of week 17, for a league that ended early", "2026-12-28T18:00:00Z"],
    ["4 January", JANUARY],
    ["the day after the Super Bowl", "2027-02-15T18:00:00Z"],
    ["1 June", "2027-06-01T18:00:00Z"],
  ])("are the pages that have something: %s", (_, day) => {
    expect(visit(device(true), day)).toEqual(AFTER);
  });

  it("give way when the next season's week 1 opens, whatever was kept", () => {
    expect(visit(device(true), "2027-09-12T18:00:00Z").slice(1)).toEqual(SEASON.slice(1));
  });

  it("stay the season's while the league plays, or when nobody has said", () => {
    expect(visit(device(false), JANUARY)).toEqual(SEASON);
  });

  it("are the same in an ESPN league, until its next season is read", () => {
    const store = device(true, "espn");
    expect(visit(store, JANUARY)).toEqual(AFTER);
    cleanup();
    keepEspnLeagues(store, [{ id: ESPN, name: "L", season: 2027 }]);
    expect(visit(store, "2027-08-20T18:00:00Z")).toEqual(SEASON);
  });

  it("leave out what a league hasn't got: a guillotine league's standings and history", () => {
    const got = visit(device(true, "sleeper", "guillotine"), JANUARY);
    expect(got[0]).toBe("Off-season");
    expect(got).not.toContain("Standings");
    expect(got.at(-1)).toBe("More");
  });

  it("offer a Yahoo league only pages it has", () => {
    const got = visit(device(true, "yahoo"), JANUARY);
    expect(got[0]).toBe("Off-season");
    expect(got).not.toContain("Waivers");
  });

  it("keep Trades in a dynasty league, unless it never trades", () => {
    const store = device(true);
    rememberKind(store, LEAGUE, "dynasty");
    expect(visit(store, JANUARY)).toEqual(["Off-season", "Recap", "Standings", "Trades", "More"]);
    cleanup();
    rememberNoMoves(store, `sleeper:${LEAGUE}`, { trades: true, pickups: false });
    expect(visit(store, JANUARY)).toEqual(AFTER);
  });

  it("belong to one league: the other one, still in its final, has its own", () => {
    const store = device(true);
    expect(visit(store, "2027-01-02T18:00:00Z")).toEqual(AFTER);
    expect(store.getItem(ROW_KEY)).toBe("recap standings league-history");
    cleanup();
    saveChoice(store, { leagueId: "1180208371531350099", username: "me", name: "M" });
    expect(visit(store, "2027-01-02T18:00:00Z")).toEqual(SEASON);
    expect(store.getItem(ROW_KEY)).toBe("");
  });

  it("change on the next visit, never under a thumb", async () => {
    const store = device(false);
    const over = JSON.stringify({
      detail: "This league's season ended after week 17. The pages under More still work.",
    });
    const ended: LeagueFetch = () =>
      Promise.resolve({ status: 409, json: () => Promise.resolve(JSON.parse(over) as unknown) });
    visit(store, JANUARY, { fetch: ended, tabHistory: startOn("waivers") });
    await vi.waitFor(() => expect(isOver({ storage: store, platform: "sleeper" })).toBe(true));
    await act(() => Promise.resolve());
    expect(tabs().slice(1)).toEqual(SEASON.slice(1));
    // Back from another app, nothing is being touched: the row is the new one.
    await act(() => void document.dispatchEvent(new Event("visibilitychange")));
    expect(tabs()).toEqual(AFTER);
    cleanup();
    expect(visit(store, JANUARY)).toEqual(AFTER);
  });

  it("an old address still opens its page, with no tab lit", () => {
    visit(device(true), JANUARY, { tabHistory: startOn("waivers") });
    expect(tabs()).toEqual(AFTER);
    const lit = screen
      .getByRole("group", { name: "Section" })
      .querySelectorAll('[aria-pressed="true"]');
    expect(lit).toHaveLength(0);
  });
});

describe("afterIds", () => {
  it("puts trades last, in place of history", () => {
    const all = new Set(["recap", "standings", "league-history", "luck"]);
    expect(afterIds(all, false)).toEqual(["recap", "standings", "league-history"]);
    expect(afterIds(all, true)).toEqual(["recap", "standings", "trade"]);
    expect(afterIds(new Set(), false)).toEqual([]);
  });
});

describe("the closed Trades page", () => {
  const page = (store: Store) =>
    render(
      <ClosedTab
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        token="t"
        onKey={() => undefined}
        platform="sleeper"
        now={() => Date.parse(JANUARY)}
        tab="trade"
        message={SEASON_OVER}
      />,
    );

  it("leads a dynasty league to its values, any other to week 1", () => {
    const store = device(true);
    page(store);
    expect(screen.queryByRole("link", { name: "Check a trade" })).toBeNull();
    expect(document.body.textContent).toContain("Trades open again with week 1.");
    cleanup();
    rememberKind(store, LEAGUE, "dynasty");
    page(store);
    expect(screen.getByRole("link", { name: "Check a trade" }).getAttribute("href")).toBe(
      "/app/dynasty/#trade",
    );
    expect(document.body.textContent).toContain("can still trade");
  });
});
