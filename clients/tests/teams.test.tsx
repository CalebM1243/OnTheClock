import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  NflTeamOut,
  OffSeasonOut,
  OpenWorkOut,
  SpotOut,
  TradeLeagueOut,
} from "../src/core/api.gen";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { saveRemembered } from "../src/dashboard/remembered";
import { CLUBS, clubFromHash, clubOf, DIVISION_NAMES } from "../src/teams/clubs";
import { loadTeam } from "../src/teams/load";
import { nameKey, ownersOf } from "../src/teams/owners";
import { TeamsApp, type Hash } from "../src/teams/TeamsApp";
import { kickoffWords, readWords } from "../src/teams/words";

afterEach(cleanup);

const SERVER = "https://otc.example";
const LEAGUE = "1180208371531350016";
const NOW = Date.parse("2026-12-27T18:00:00Z");

const spot = (over: Partial<SpotOut> & { name: string }): SpotOut => ({
  playerId: over.name.replace(/ /g, ""),
  place: 1,
  injury: null,
  bodyPart: null,
  nextUp: false,
  espnId: null,
  yahooId: null,
  ...over,
});

const TEAM: NflTeamOut = {
  team: "LAR",
  positions: [
    { position: "QB", players: [spot({ name: "Al Arm", espnId: 11 })] },
    {
      position: "RB",
      players: [
        spot({ name: "Bo Back", injury: "Out", bodyPart: "Knee", espnId: 22 }),
        spot({ name: "Cy Second", place: 2, nextUp: true }),
      ],
    },
    { position: "WR", players: [] },
    { position: "TE", players: [] },
    { position: "K", players: [] },
  ],
  defenseId: "LAR",
  games: [
    { week: 16, opponent: "SF", home: false, kickoff: "2026-12-28T18:00:00Z" },
    { week: 17, opponent: "ARI", home: true, kickoff: "2027-01-03T18:00:00Z" },
  ],
  bye: 8,
  readAt: "2026-12-27T12:00:00Z",
  offSeason: null,
};

const trader = (playerId: string, name: string, position = "RB", team = "LAR") => ({
  playerId,
  name,
  position,
  team,
  injury: null,
  rosPoints: 1,
});

const ROSTERS: TradeLeagueOut = {
  deadlineAt: null,
  deadlineWeek: null,
  keepsPlayers: false,
  maxPlayers: 4,
  projectionsAt: null,
  week: 16,
  weeksCounted: 2,
  weeklySource: "sleeper",
  teams: [
    {
      teamId: "1",
      label: "My Guys",
      mine: true,
      record: "1-0",
      tendency: null,
      players: [trader("AlArm", "Al Arm", "QB"), trader("LAR", "LAR D/ST", "DEF")],
      reserve: [],
    },
    {
      teamId: "2",
      label: "Rival Club",
      mine: false,
      record: "0-1",
      tendency: null,
      players: [trader("BoBack", "Bo Back")],
      reserve: [],
    },
  ],
};

function memory() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
}

function signedIn(league: boolean) {
  const storage = memory();
  saveRemembered(storage, { token: "key", draftId: null, slots: {} });
  if (league) {
    saveSetup(storage, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: LEAGUE } });
    saveChoice(storage, { leagueId: LEAGUE, username: "someone" });
  }
  return storage;
}

function server(team: unknown = TEAM, status = 200): LeagueFetch & ReturnType<typeof vi.fn> {
  return vi.fn((url: string) => {
    const roster = url.includes("/trade-league");
    const nfl = url.includes("/nfl/teams/");
    const body = roster ? ROSTERS : nfl ? team : [];
    const code = nfl ? status : 200;
    return Promise.resolve({ status: code, json: () => Promise.resolve(body) });
  });
}

function hashAt(first: string): Hash & { go: (next: string) => void } {
  let now = first;
  let tell = (): void => undefined;
  return {
    read: () => now,
    watch: (changed) => {
      tell = changed;
      return () => undefined;
    },
    go: (next) => {
      now = next;
      tell();
    },
  };
}

function page(fetch: LeagueFetch, hash: Hash, storage = signedIn(false)) {
  return render(
    <TeamsApp serverUrl={SERVER} storage={storage} fetch={fetch} hash={hash} now={() => NOW} />,
  );
}

describe("the clubs", () => {
  it("are 32, four in each division", () => {
    expect(CLUBS).toHaveLength(32);
    expect(new Set(CLUBS.map((c) => c.code)).size).toBe(32);
    for (const d of DIVISION_NAMES)
      expect(
        CLUBS.filter((c) => c.division === d),
        d,
      ).toHaveLength(4);
  });

  it.each([
    ["#team/LAR", "LAR"],
    ["#team/la", "LAR"],
    ["#team/wsh", "WAS"],
    ["#team/JAC", "JAX"],
    ["#team/OAK", "LV"],
    ["#team/sd", "LAC"],
    ["#team/XYZ", null],
    ["#team/", null],
    ["", null],
  ])("reads %s from the address", (hash, code) => {
    expect(clubFromHash(hash)?.code ?? null).toBe(code);
  });

  it("knows a club by name", () => {
    expect(clubOf("kc")?.city).toBe("Kansas City");
  });
});

describe("loadTeam", () => {
  const fetching =
    (status: number, body: unknown): LeagueFetch =>
    () =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });

  it("reads a club", async () => {
    const got = await loadTeam(fetching(200, TEAM), SERVER, "k", "LAR");
    expect(got).toEqual({ kind: "ok", team: TEAM });
  });

  it("says when it fails", async () => {
    const down = await loadTeam(fetching(500, {}), SERVER, "k", "LAR");
    expect(down.kind).toBe("problem");
    const odd = await loadTeam(fetching(200, {}), SERVER, "k", "LAR");
    expect(odd.kind).toBe("problem");
    const locked = await loadTeam(fetching(401, {}), SERVER, "", "LAR");
    expect(locked).toEqual({ kind: "needs-key", wrongKey: false });
  });
});

describe("who has a player", () => {
  const al = spot({ name: "Al Arm", espnId: 11 });

  it("matches Sleeper players by id and calls the rest free", () => {
    const owners = ownersOf(ROSTERS, "sleeper");
    expect(owners.of(al, "QB")).toBe("Yours");
    expect(owners.of(spot({ name: "Bo Back" }), "RB")).toBe("Rival Club");
    expect(owners.of(spot({ name: "Cy Second" }), "RB")).toBe("Free");
    expect(owners.defense("LAR", "LAR")).toBe("Yours");
    expect(owners.defense("SF", "SF")).toBe("Free");
    expect(owners.defense("SF", null)).toBeNull();
  });

  it("matches ESPN players by ESPN's number", () => {
    const league: TradeLeagueOut = {
      ...ROSTERS,
      teams: [
        { ...ROSTERS.teams[0], players: [trader("11", "Albert Armstrong", "QB")] } as never,
        { ...ROSTERS.teams[1], players: [trader("-16014", "Rams D/ST", "DST")] } as never,
      ],
    };
    const owners = ownersOf(league, "espn");
    expect(owners.of(al, "QB")).toBe("Yours");
    expect(owners.of(spot({ name: "Bo Back", espnId: 22 }), "RB")).toBe("Free");
    expect(owners.defense("LAR", "LAR")).toBe("Rival Club");
    expect(owners.defense("SF", "SF")).toBe("Free");
  });

  it("falls back to the name, and says nothing when that doesn't match", () => {
    const owners = ownersOf(ROSTERS, "espn");
    expect(owners.of(spot({ name: "Bo Back Jr." }), "RB")).toBe("Rival Club");
    expect(owners.of(spot({ name: "Nobody Known" }), "RB")).toBeNull();
  });

  it("compares names without case, punctuation or suffix", () => {
    expect(nameKey("D.J. O'Moore-Lee III")).toBe("dj omoore lee");
    expect(nameKey("José Núñez")).toBe("jose nunez");
  });
});

describe("the words", () => {
  it("says when the list was read, or that it isn't yet", () => {
    expect(readWords(null, NOW)).toMatch(/still reading/);
    expect(readWords("2026-12-27T12:00:00Z", NOW)).toMatch(/^Player list read today at /);
    expect(readWords("2026-12-25T12:00:00Z", NOW)).toMatch(/read Dec 25 at /);
    expect(readWords("nonsense", NOW)).toBe("");
    expect(kickoffWords("nonsense")).toBe("");
  });
});

describe("the page", () => {
  it("lists the clubs by division, each a link to its page", () => {
    page(server(), hashAt(""));
    for (const d of DIVISION_NAMES) expect(screen.getByRole("region", { name: d })).toBeTruthy();
    const rams = screen.getByRole("link", { name: /Rams/ });
    expect(rams.getAttribute("href")).toBe("#team/LAR");
  });

  it("shows a club: games, bye, who is hurt and who is next up", async () => {
    page(server(), hashAt("#team/LAR"));
    await screen.findByRole("heading", { name: "Running backs" });
    expect(screen.getByRole("heading", { name: /Los Angeles.*Rams/ })).toBeTruthy();
    expect(screen.getByText("@ SF")).toBeTruthy();
    expect(screen.getByText("vs ARI")).toBeTruthy();
    expect(screen.getByText("Bye: week 8")).toBeTruthy();
    expect(screen.getByText("Knee")).toBeTruthy();
    const next = screen.getByText("Next up").closest("li") as HTMLElement;
    expect(within(next).getByText("Cy Second")).toBeTruthy();
    expect(screen.getByRole("link", { name: /backup running back/ }).getAttribute("href")).toBe(
      "/app/handcuffs/",
    );
    expect(screen.getByText("Rams defense")).toBeTruthy();
    expect(screen.queryByText("Free")).toBeNull();
    expect(screen.getAllByText("Nobody is listed here.")).toHaveLength(3);
  });

  it("opens a player's view with what the page knows when no league is chosen", async () => {
    page(server(), hashAt("#team/LAR"));
    const bo = await screen.findByRole("button", { name: /Bo Back/ });
    fireEvent.click(bo);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("1st RB")).toBeTruthy();
    expect(within(dialog).getByText("@ SF")).toBeTruthy();
  });

  it("says who has each player once a league is chosen", async () => {
    page(server(), hashAt("#team/LAR"), signedIn(true));
    await waitFor(() => expect(screen.getAllByText("Yours")).toHaveLength(2));
    expect(screen.getByText("Rival Club")).toBeTruthy();
    expect(screen.getByText("Free")).toBeTruthy();
  });

  it("says why when the rosters can't be read, and still shows the chart", async () => {
    const fetch: LeagueFetch = (url) => {
      const roster = url.includes("/trade-league");
      return Promise.resolve({
        status: roster ? 500 : 200,
        json: () => Promise.resolve(url.includes("/nfl/") ? TEAM : {}),
      });
    };
    page(fetch, hashAt("#team/LAR"), signedIn(true));
    await screen.findByText(/Who has each player can't be read/);
    expect(screen.getByText("Cy Second")).toBeTruthy();
  });

  it("says the list isn't read yet", async () => {
    const empty = { ...TEAM, positions: [], games: [], bye: null, readAt: null };
    page(server(empty), hashAt("#team/LAR"));
    await screen.findByText(/still reading the player list/);
    expect(screen.queryByRole("heading", { name: "Next games" })).toBeNull();
    expect(screen.queryByText("Rams defense")).toBeNull();
  });

  it("offers to try again when the read fails", async () => {
    const fetch = server(TEAM, 500);
    page(fetch, hashAt("#team/LAR"));
    fireEvent.click(await screen.findByRole("button", { name: /try again/i }));
    await waitFor(() =>
      expect(fetch.mock.calls.filter(([url]) => String(url).includes("/nfl/"))).toHaveLength(2),
    );
  });

  it("follows the address to another club and back to the list", async () => {
    const hash = hashAt("");
    page(server(), hash);
    hash.go("#team/LAR");
    await screen.findByRole("link", { name: "All teams" });
    hash.go("#");
    await screen.findByRole("region", { name: "AFC East" });
  });

  it("asks to sign in when the server wants a key", async () => {
    page(server({}, 401), hashAt("#team/LAR"), memory());
    await screen.findByRole("heading", { name: /Sign in to see depth charts/ });
  });
});

describe("this off-season (#2716)", () => {
  const offSeason: OffSeasonOut = {
    season: 2026,
    inSeason: false,
    targetsFree: 0.384,
    carriesFree: 0.12,
    gone: [
      {
        playerId: "g1",
        name: "Gone Guy",
        position: "WR",
        other: null,
        targetShare: 0.3,
        carryShare: 0.001,
      },
    ],
    new: [
      {
        playerId: "n1",
        name: "New Guy",
        position: "TE",
        other: "NE",
        targetShare: 0.14,
        carryShare: 0,
      },
    ],
    rookies: [{ name: "Kid Catch", position: "WR", round: 1, pick: 20, playerId: null }],
  };

  it("shows who left, who came and the rookies above the depth chart", async () => {
    page(server({ ...TEAM, offSeason }), hashAt("#team/LAR"));
    await screen.findByRole("heading", { name: "This off-season" });
    screen.getByText("38% of 2026 targets are free");
    screen.getByText("WR · 30% of targets");
    screen.getByText("Not signed");
    screen.getByText("Round 1, pick 20", { exact: false });
    const titles = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(titles.indexOf("This off-season")).toBeLessThan(titles.indexOf("Quarterbacks"));
  });

  it("folds to one line while a season is played", async () => {
    const { container } = page(
      server({ ...TEAM, offSeason: { ...offSeason, inSeason: true } }),
      hashAt("#team/LAR"),
    );
    await screen.findByText("This off-season: 38% of 2026 targets are free");
    expect(container.querySelector("details.ont-off")?.hasAttribute("open")).toBe(false);
  });

  it("lists every club's free work, sorted by either, and each opens its club", async () => {
    const row = (team: string, targetsFree: number, carriesFree: number) => ({
      team,
      targetsFree,
      carriesFree,
      gone: offSeason.gone[0] ?? null,
      new: null,
    });
    const work: OpenWorkOut = {
      season: 2026,
      inSeason: false,
      clubs: [row("KC", 0.1, 0.5), row("SF", 0.4, 0.2)],
    };
    const fetch: LeagueFetch = () =>
      Promise.resolve({ status: 200, json: () => Promise.resolve(work) });
    page(fetch, hashAt("#free"));
    await screen.findByRole("heading", { name: "Free work" });
    const first = () => within(screen.getAllByRole("row")[1]!).getByRole("link");
    expect(first().getAttribute("href")).toBe("#team/SF");
    fireEvent.click(screen.getByRole("button", { name: "Carries" }));
    expect(first().getAttribute("href")).toBe("#team/KC");
  });

  it("says so while last season's numbers aren't held", async () => {
    const fetch: LeagueFetch = () =>
      Promise.resolve({
        status: 200,
        json: () => Promise.resolve({ season: null, inSeason: false, clubs: [] }),
      });
    page(fetch, hashAt("#free"));
    await screen.findByText("Last season's numbers aren't ready yet.");
  });
});
