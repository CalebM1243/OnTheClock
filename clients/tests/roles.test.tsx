/** The playing time page (`/app/roles/`). Made-up players only. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { NflRolesOut, RoleOut, TradeLeagueOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { ownersOf } from "../src/roles/owners";
import { RolesApp, SHOWN } from "../src/roles/RolesApp";
import * as words from "../src/roles/words";
import { forgetAccountProbe } from "../src/site/account-probe";

const TOKEN = "otc_account-token-0123456789";

const row = (name: string, changes: Partial<RoleOut> = {}): RoleOut => ({
  playerId: name,
  espnId: null,
  name,
  position: "WR",
  team: "SEA",
  way: "up",
  weeks: [3, 4],
  snapsBefore: 38,
  snapsNow: 71,
  targetsBefore: 3,
  targetsNow: 8,
  carriesBefore: 0,
  carriesNow: 0,
  leftEarly: [],
  ...changes,
});

const ROLES: NflRolesOut = {
  through: 4,
  enough: true,
  startersRest: false,
  rows: [row("Alan Up"), row("Ben Down", { way: "down", position: "RB" })],
  newTeam: [
    { playerId: "c", espnId: null, name: "Cal Moved", position: "TE", team: "NYG", games: 1 },
  ],
};

const LEAGUE = {
  week: 5,
  weeksCounted: 4,
  teams: [
    {
      teamId: "1",
      label: "Mine",
      mine: true,
      players: [{ playerId: "Alan Up", name: "Alan Up" }],
      record: "",
      reserve: [],
      tendency: null,
    },
  ],
} as unknown as TradeLeagueOut;

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function server(roles: unknown, status = 200): LeagueFetch {
  return (url) =>
    Promise.resolve(
      new Response(JSON.stringify(url.includes("/nfl/roles") ? roles : LEAGUE), {
        status: url.includes("/nfl/roles") ? status : 200,
      }),
    );
}

const show = (fetch: LeagueFetch, store = new Store()): void => {
  render(<RolesApp serverUrl="https://x.test" storage={store} fetch={fetch} />);
};

beforeEach(() => {
  forgetAccountProbe();
  vi.stubGlobal("fetch", () =>
    Promise.resolve(new Response(JSON.stringify({ google: false, signedIn: false }))),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const section = (name: string): HTMLElement => screen.getByRole("region", { name });

describe("the playing time page", () => {
  it("lists who plays more and who less, with the numbers, and says it is not advice", async () => {
    show(server(ROLES));
    await screen.findByRole("heading", { name: "Playing more" });
    expect(section("Playing more").textContent).toContain(
      "Snaps 38% to 71%, targets 3 to 8 a game",
    );
    expect(section("Playing less").textContent).toContain("Ben Down");
    expect(section("New team").textContent).toContain("1 game there");
    expect(document.body.textContent).toContain(words.NOT_ADVICE);
  });

  it("narrows by position", async () => {
    show(server(ROLES));
    fireEvent.click(await screen.findByRole("button", { name: "RB" }));
    expect(within(section("Playing more")).getByText(words.NOBODY)).toBeTruthy();
    expect(section("Playing less").textContent).toContain("Ben Down");
    expect(screen.queryByRole("heading", { name: "New team" })).toBeNull();
  });

  it("says how many each list holds when a filter changes", async () => {
    show(server(ROLES));
    fireEvent.click(await screen.findByRole("button", { name: "RB" }));
    expect(screen.getByRole("status").textContent).toBe("0 playing more, 1 playing less");
  });

  it("says who has each player in the saved league, and can show only free ones", async () => {
    const store = new Store();
    store.setItem("ontheclock.league.platform.v1", "sleeper");
    store.setItem(
      "ontheclock.setup.v1",
      JSON.stringify({ source: { kind: "sleeper", id: "123456789012" } }),
    );
    show(server(ROLES), store);
    const free = await screen.findByRole("button", { name: "Free only" });
    expect(section("Playing more").textContent).toContain("Yours");
    expect(section("Playing less").textContent).toContain("Free");
    fireEvent.click(free);
    await waitFor(() => expect(section("Playing more").textContent).not.toContain("Alan Up"));
  });

  it("shows the first few, then all", async () => {
    const many = Array.from({ length: SHOWN + 3 }, (_, i) => row(`Player ${i}`));
    show(server({ ...ROLES, rows: many, newTeam: [] }));
    const all = await screen.findByRole("button", { name: `Show all ${SHOWN + 3}` });
    fireEvent.click(all);
    expect(section("Playing more").querySelectorAll("li")).toHaveLength(SHOWN + 3);
  });

  it.each([
    [{ ...ROLES, through: null, rows: [] }, words.NO_SEASON],
    [{ ...ROLES, through: 2, enough: false, rows: [] }, words.TOO_EARLY],
  ])("says when there is nothing to show yet", async (roles, said) => {
    show(server(roles));
    expect(await screen.findByText(said)).toBeTruthy();
  });

  it("offers another try when the read fails", async () => {
    show(server({ detail: "no" }, 503));
    expect(await screen.findByRole("button", { name: "Try again" })).toBeTruthy();
  });
});

describe("the sentences", () => {
  it("leave out what a row didn't say and name a game left early", () => {
    const bare = row("A", {
      snapsBefore: null,
      snapsNow: null,
      targetsBefore: null,
      targetsNow: null,
      carriesBefore: 4,
      carriesNow: 11.5,
      leftEarly: [12],
    });
    expect(words.figures(bare)).toBe("Carries 4 to 11.5 a game");
    expect(words.when(bare)).toBe("Last two games: weeks 3 and 4. He left early in week 12.");
  });

  it("matches an ESPN league by ESPN's number, or by name without one", () => {
    const league = {
      teams: [{ label: "Theirs", mine: false, players: [{ playerId: "55", name: "A.J. Test" }] }],
    } as unknown as TradeLeagueOut;
    const who = ownersOf(league, true);
    expect(who({ playerId: "1", espnId: 55, name: "Other" })).toEqual({
      kind: "theirs",
      team: "Theirs",
    });
    expect(who({ playerId: "1", espnId: null, name: "AJ Test" }).kind).toBe("theirs");
    expect(who({ playerId: "55", espnId: null, name: "Nobody" }).kind).toBe("free");
  });
});
