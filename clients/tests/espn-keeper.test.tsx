/** An ESPN keeper league is told who to keep, and a redraft one that nobody is (#1542). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { espnKeeping } from "../src/board/espn-keeping";
import { EspnFill } from "../src/keepers/EspnFill";
import { keeperCount } from "../src/core/espn-waivers";
import type { EspnLeagueKept } from "../src/core/api.gen";
import { keepsNobody, onEspn } from "../src/keepers/known-league";
import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_CHOICE_KEY, savePlatform, type LeagueFetch } from "../src/league/load";
import { espnKindKey, kindKnown, rememberKind, startsFresh } from "../src/site/league-kind";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";
import type { TextStore } from "../src/dashboard/remembered";
import { startOn } from "./more-tabs";

afterEach(cleanup);

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const espn = (more: Partial<EspnLeagueKept>): EspnLeagueKept => ({
  leagueId: "4242",
  name: "Office",
  season: 2027,
  readAt: new Date().toISOString(),
  teams: 10,
  slots: {},
  guillotine: false,
  drafted: false,
  seasonOver: false,
  leagueKind: "keeper",
  ...more,
});

function open(kept: EspnLeagueKept): Store {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
  savePlatform(store, "espn");
  store.setItem(ESPN_CHOICE_KEY, kept.leagueId);
  const answer = (status: number, body: unknown) =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });
  const fetch: LeagueFetch = (url) =>
    url.endsWith("/espn/leagues")
      ? answer(200, [kept])
      : answer(409, {
          detail: kept.seasonOver
            ? "This league's season ended after week 17. The look-back tabs still work."
            : "lineup advice is for the regular season",
        });
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      now={() => Date.parse("2027-01-20")}
      tabHistory={startOn("week")}
    />,
  );
  return store;
}

describe("how many players an ESPN team keeps", () => {
  it("is sent only when ESPN says a sensible number", () => {
    expect(keeperCount({ draftSettings: { keeperCount: 2 } })).toEqual({ keeperCount: 2 });
    expect(keeperCount({ draftSettings: { keeperCount: 0 } })).toEqual({ keeperCount: 0 });
    for (const odd of [undefined, "2", -1, 101]) {
      expect(keeperCount({ draftSettings: { keeperCount: odd } })).toEqual({});
    }
    expect(keeperCount({})).toEqual({});
  });
});

describe("the League page of an ESPN league", () => {
  it.each(["keeper", "redraft"] as const)("remembers that it is a %s one", async (leagueKind) => {
    const store = open(espn({ leagueKind }));
    await screen.findByRole("heading", { name: "Your draft hasn't happened yet" });
    await waitFor(() => expect(startsFresh(store, "espn:4242")).toBe(leagueKind === "redraft"));
    expect(kindKnown(store, "espn:4242")).toBe(true);
  });

  it("remembers nothing when an older extension sent no number", async () => {
    const store = open(espn({ leagueKind: null }));
    await screen.findByRole("heading", { name: "Your draft hasn't happened yet" });
    expect(kindKnown(store, "espn:4242")).toBe(false);
  });
});

describe("Keepers with an ESPN league chosen", () => {
  const setup: LeagueSetup = {
    ...DEFAULT_SETUP,
    source: { kind: "espn", id: "4242", name: "Office" },
  };

  it("says nobody is kept in a league that starts fresh", () => {
    const store = new Store();
    expect(keepsNobody(store, setup)).toBeNull();
    rememberKind(store, espnKindKey("4242"), "redraft");
    expect(keepsNobody(store, setup)).toEqual({
      id: "espn:4242",
      name: "Office",
      dynasty: false,
    });
    expect(onEspn(store, setup)).toBe(true);
    expect(onEspn(store, DEFAULT_SETUP)).toBe(false);
  });
});

const mine = [{ playerId: "p1", name: "Ann Back", position: "RB", team: "SF" }];

describe("an ESPN keeper league before its draft (#1635)", () => {
  const answers =
    (kept: EspnLeagueKept): LeagueFetch =>
    () =>
      Promise.resolve({ status: 200, json: () => Promise.resolve([kept]) });
  const ask = (kept: EspnLeagueKept) =>
    espnKeeping(answers(kept), "https://x.test", "league-token-0123456789", "4242");

  it("tells the Board who is kept, and how old an old read is", async () => {
    expect(await ask(espn({ kept: ["p1"] }))).toEqual({ kept: ["p1"], unset: false, old: "" });
    const old = await ask(espn({ keepersUnset: true, readAt: "2000-01-01T00:00:00Z" }));
    expect(old?.unset).toBe(true);
    expect(old?.old).toContain("Last read on ESPN");
    expect(await ask(espn({ leagueKind: "redraft" }))).toBeNull();
  });

  const fill = (kept: EspnLeagueKept, now = false) => {
    const given: unknown[] = [];
    render(
      <EspnFill
        storage={new Store()}
        setup={{ ...DEFAULT_SETUP, source: { kind: "espn", id: "4242" } }}
        fetch={answers(kept)}
        serverUrl="https://x.test"
        token="league-token-0123456789"
        onCandidates={(found) => given.push(found)}
        now={now}
      />,
    );
    return given;
  };

  it("fills in the person's own players, rounds left to type", async () => {
    const given = fill(espn({ myPlayers: mine }));
    fireEvent.click(await screen.findByRole("button", { name: "Fill in my players" }));
    expect(given).toEqual([[{ ...mine[0], cost: "" }]]);
    screen.getByText("From Office on ESPN");
  });

  it("fills them in at once when the link asked", async () => {
    const given = fill(espn({ myPlayers: mine }), true);
    await screen.findByRole("button", { name: "Fill in my players" });
    expect(given).toHaveLength(1);
  });

  it("offers nothing when the read names no player", async () => {
    fill(espn({}));
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByRole("button")).toBeNull();
  });
});
