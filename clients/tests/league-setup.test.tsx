/** "Your league": one record told once and read by every prep page. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import type { JSX } from "preact";
import { useState } from "preact/hooks";
import { beforeAll, afterEach, describe, expect, it } from "vitest";

import type { LeagueFormat } from "../src/core/api.gen";
import { BoardApp } from "../src/board/BoardApp";
import { CheatSheetApp } from "../src/cheatsheet/CheatSheetApp";
import { formatFromSetup } from "../src/keepers/load";
import { KeepersApp } from "../src/keepers/KeepersApp";
import { ScoutingApp } from "../src/scouting/ScoutingApp";
import { ESPN_CHOICE_KEY, loadChoice, loadPlatform } from "../src/league/load";
import { LeagueBar } from "../src/site/LeagueBar";
import { rememberSleeper } from "../src/site/league-link";
import {
  DEFAULT_SETUP,
  SETUP_KEY,
  boardFormat,
  describeSetup,
  describeShort,
  lineupOf,
  cleanSetup,
  loadSetup,
  setupFromSleeper,
  sleeperFillNote,
  saveSetup,
  sheetSettings,
  type LeagueSetup,
} from "../src/site/league-setup";
import { loadLeagueForm } from "../src/site/league-form-later";

// What "Change" opens is a script of its own: here before the page is drawn.
beforeAll(async () => void (await loadLeagueForm()));

afterEach(cleanup);

class Memory {
  data: Record<string, string> = {};
  getItem(key: string): string | null {
    return this.data[key] ?? null;
  }
  setItem(key: string, value: string): void {
    this.data[key] = value;
  }
}

const ok = (body: unknown) => Promise.resolve({ status: 200, json: () => Promise.resolve(body) });

describe("the saved setup", () => {
  it("keeps a draft spot that isn't known, and reads an old save that left it blank", () => {
    expect(DEFAULT_SETUP.slot).toBe(0);
    const store = new Memory();
    store.setItem("ontheclock.keepers.format.v1", JSON.stringify({ teams: 10, slot: 0 }));
    expect(loadSetup(store).slot).toBe(0);
    saveSetup(store, { ...DEFAULT_SETUP, slot: 0 });
    expect(loadSetup(store).slot).toBe(0);
    // The cheat sheet needs a spot: 1 when it is not known.
    expect(sheetSettings({ ...DEFAULT_SETUP, slot: 0 }).slot).toBe(1);
    expect(sheetSettings({ ...DEFAULT_SETUP, slot: 6 }).slot).toBe(6);
  });

  it.each([
    [true, 0, 200, 200],
    [true, 1, 200, 199],
    [true, 7, 200, 193],
    [true, 7, 100, 93],
    [false, 7, 200, 200],
    // Too small to keep anything from: the server's own refusal stands.
    [true, 7, 5, 5],
  ])(
    "keeps $1 a defender from an auction's money (%s, %i, $%i)",
    (auction, defenders, budget, sent) => {
      expect(sheetSettings({ ...DEFAULT_SETUP, auction, defenders, budget }).budget).toBe(sent);
    },
  );

  it("starts from ESPN's usual league when nothing was saved", () => {
    expect(loadSetup(new Memory())).toEqual(DEFAULT_SETUP);
    expect(describeSetup(DEFAULT_SETUP)).toBe("10 teams · PPR · 1 QB · snake");
  });

  it("round-trips, and keeps what is good in damaged data", () => {
    const store = new Memory();
    const mine: LeagueSetup = {
      ...DEFAULT_SETUP,
      teams: 12,
      scoring: "half",
      passTd: 6,
      slot: 4,
      slots: { QB: 1, RB: 2, WR: 2, TE: 1, SUPER_FLEX: 1, BN: 6 },
    };
    saveSetup(store, mine);
    expect(loadSetup(store)).toEqual(mine);
    store.setItem(SETUP_KEY, JSON.stringify({ teams: 99, scoring: "half", passTd: 5, slot: 3 }));
    const got = loadSetup(store);
    expect(got.teams).toBe(DEFAULT_SETUP.teams);
    expect(got.scoring).toBe("half");
    expect(got.passTd).toBe(4);
    expect(got.slot).toBe(3);
    store.setItem(SETUP_KEY, "{nope");
    expect(loadSetup(store)).toEqual(DEFAULT_SETUP);
  });

  it("comes from the cheat sheet's old save first, then the keepers', then the board's", () => {
    const store = new Memory();
    store.setItem(
      "ontheclock.board.format.v1",
      '{"scoring":"std","superflex":true,"teams":8,"passTd":6}',
    );
    expect(loadSetup(store)).toMatchObject({ teams: 8, scoring: "std", passTd: 6 });
    expect(lineupOf(loadSetup(store).slots)).toBe("sf");
    store.setItem(
      "ontheclock.keepers.format.v1",
      '{"teams":14,"lineup":"2qb","scoring":"half","bench":5,"flex":2,"kicker":false,"draftType":"auction","budget":300,"slot":3}',
    );
    const kept = loadSetup(store);
    expect(kept).toMatchObject({ teams: 14, scoring: "half", auction: true, budget: 300, slot: 3 });
    expect(lineupOf(kept.slots)).toBe("2qb");
    expect(kept.slots).toMatchObject({ BN: 5, FLEX: 2 });
    expect(kept.slots.K ?? 0).toBe(0);
    store.setItem(
      "ontheclock.cheatsheet.v1",
      JSON.stringify({ teams: 6, scoring: "ppr", slot: 2 }),
    );
    expect(loadSetup(store)).toMatchObject({ teams: 6, slot: 2 });
    // The old keys are read, never deleted.
    expect(store.getItem("ontheclock.board.format.v1")).not.toBeNull();
  });

  it("takes a field the first old save lacks (or has damaged) from the next one", () => {
    const store = new Memory();
    store.setItem(
      "ontheclock.board.format.v1",
      '{"scoring":"half","superflex":false,"teams":12,"passTd":6}',
    );
    store.setItem(
      "ontheclock.cheatsheet.v1",
      JSON.stringify({ teams: 99, scoring: "std", slots: "junk" }),
    );
    const got = loadSetup(store);
    expect(got).toMatchObject({ scoring: "std", teams: 12, passTd: 6 });
    expect(got.slots).toEqual(DEFAULT_SETUP.slots);
    store.setItem("ontheclock.cheatsheet.v1", "{broken");
    expect(loadSetup(store)).toMatchObject({ scoring: "half", teams: 12, passTd: 6 });
  });

  it("survives storage that throws", () => {
    const blocked = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(loadSetup(blocked)).toEqual(DEFAULT_SETUP);
    expect(() => saveSetup(blocked, DEFAULT_SETUP)).not.toThrow();
  });

  it("gives each page what it needs", () => {
    const setup: LeagueSetup = {
      ...DEFAULT_SETUP,
      teams: 10,
      scoring: "half",
      passTd: 6,
      slot: 3,
      slots: { QB: 1, RB: 2, WR: 2, TE: 1, SUPER_FLEX: 1, K: 1, BN: 6 },
    };
    expect(boardFormat(setup)).toEqual({
      scoring: "half",
      superflex: true,
      teams: 10,
      passTd: 6,
      slots: setup.slots,
    });
    expect(sheetSettings(setup)).toMatchObject({
      teams: 10,
      scoring: "half",
      lineup: "sf",
      bench: 6,
      slot: 3,
      kicker: true,
    });
  });
});

function bar(
  over: Partial<LeagueSetup> = {},
  fetch = (() => ok([])) as never,
  saved: Record<string, string> = {},
) {
  const store = new Memory();
  store.data = { ...saved };
  let current: LeagueSetup = { ...DEFAULT_SETUP, ...over };
  function Held(): JSX.Element {
    const [setup, setSetup] = useState(current);
    return (
      <LeagueBar
        setup={setup}
        onChange={(next) => {
          current = next;
          setSetup(next);
        }}
        storage={store}
        serverUrl="https://otc.example"
        token=""
        fetch={fetch}
      />
    );
  }
  render(<Held />);
  return { store, now: () => current };
}

describe("the Your league bar", () => {
  it("says the league in one line and opens the form with Change", () => {
    bar();
    expect(screen.getByText("10 teams · PPR · 1 QB · snake")).toBeTruthy();
    expect(screen.queryByLabelText("Teams")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    for (const name of [
      "Teams",
      "Scoring",
      "Quarterbacks",
      "Flex spots",
      "Bench",
      "Your draft spot",
      "Draft type",
    ])
      expect(screen.getByLabelText(name)).toBeTruthy();
  });

  it("names the league, never by its number", () => {
    const id = "1180000000000000001";
    const row = (source: LeagueSetup["source"], saved: Record<string, string> = {}): string => {
      cleanup();
      bar({ source, settingsRead: true, formatRead: true }, undefined, saved);
      return document.querySelector(".ots-league-line strong")?.textContent ?? "";
    };
    const long = "The Extraordinarily Long League Name Of Doom, Gloom And 2027";
    expect(row({ kind: "typed" })).toBe("Settings");
    expect(row({ kind: "sleeper", id, name: "Porch League" })).toBe("Porch League");
    expect(row({ kind: "sleeper", id })).toBe("Sleeper league");
    expect(row({ kind: "espn", id: "11111111" })).toBe("ESPN league");
    expect(row({ kind: "espn", id: "11111111", name: long })).toBe(long);
    // The League page knew the name when the league was chosen there.
    const choice = JSON.stringify({ leagueId: id, username: "me", name: "Lakeside League" });
    expect(row({ kind: "sleeper", id }, { "ontheclock.league.v1": choice })).toBe(
      "Lakeside League",
    );
    expect(document.querySelector(".ots-league-line")?.textContent).not.toMatch(/\d{6}/);
  });

  it("shortens the settings for a phone to what isn't usual", () => {
    expect(describeShort({ ...DEFAULT_SETUP, teams: 12, slot: 3 })).toBe("12 teams · PPR · pick 3");
    expect(describeShort({ ...DEFAULT_SETUP, teams: 12, scoringChecked: false })).toBe(
      "12 teams · check scoring",
    );
    expect(describeShort({ ...DEFAULT_SETUP, teams: 12, auction: true })).toBe(
      "12 teams · PPR · auction",
    );
    expect(describeShort({ ...DEFAULT_SETUP, settingsRead: false })).toBe("Settings not read yet");
  });

  it("still says what the settings lack once the draft is over", () => {
    const source = { kind: "espn", id: "111" } as const;
    const facts = { "espn:111": { dateMs: null, readAt: null, drafted: true } };
    bar({ source, scoringChecked: false, slot: 4 }, undefined, {
      "ontheclock.ready.v1": JSON.stringify({ facts }),
    });
    fireEvent.click(screen.getByRole("button", { name: "1 to do" }));
    expect(screen.queryByText("Get ready")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Check it" }));
    expect(document.activeElement).toBe(screen.getByRole("combobox", { name: /Scoring/ }));
  });

  it("saves each change where every page finds it", () => {
    const { store, now } = bar();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("Quarterbacks"), { target: { value: "sf" } });
    fireEvent.change(screen.getByLabelText("Scoring"), { target: { value: "half" } });
    expect(now()).toMatchObject({ teams: 12, scoring: "half" });
    expect(lineupOf(now().slots)).toBe("sf");
    expect(loadSetup(store)).toEqual(now());
  });

  it("keeps the draft spot among the teams", () => {
    const { now } = bar({ slot: 8 });
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "6" } });
    expect(now().slot).toBe(6);
  });

  it("lets a number be typed key by key", () => {
    const { now } = bar({ slot: 7 });
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    const teams = screen.getByLabelText<HTMLInputElement>("Teams");
    // Clear the box, then type 1 and 2: nothing is taken over or rounded up on the way.
    for (const typed of ["", "1", "12"]) {
      fireEvent.input(teams, { target: { value: typed } });
      expect(teams.value).toBe(typed);
    }
    expect(now()).toMatchObject({ teams: 12, slot: 7 });
    const tep = screen.getByLabelText<HTMLInputElement>("TE premium");
    for (const typed of ["0", "0.", "0.5"]) fireEvent.input(tep, { target: { value: typed } });
    expect(tep.value).toBe("0.5");
    expect(now().tePremium).toBe(0.5);
    // Out of range: shown while typed, not taken; the saved value returns on leaving.
    fireEvent.input(teams, { target: { value: "30" } });
    expect(now().teams).toBe(12);
    fireEvent.blur(teams);
    expect(teams.value).toBe("12");
  });

  it("takes only the sizes every page can use", () => {
    const { now } = bar();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "3" } });
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "18" } });
    expect(now().teams).toBe(10);
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "16" } });
    expect(now().teams).toBe(16);
  });

  it("opens even when storage is blocked", () => {
    const blocked = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    render(
      <LeagueBar
        setup={DEFAULT_SETUP}
        onChange={() => undefined}
        storage={blocked}
        serverUrl="https://otc.example"
        token=""
        fetch={() => ok([])}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    expect(screen.getByLabelText("Your Sleeper username")).toBeTruthy();
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "12" } });
  });

  it("says ESPN's scoring needs checking until it has been looked at", async () => {
    const espn = [
      {
        leagueId: "123456",
        season: 2027,
        readAt: "2027-08-01T00:00:00Z",
        teams: 8,
        slots: { QB: 1, RB: 2, BN: 5 },
      },
    ];
    const fetch = ((url: string) => ok(url.includes("/espn/leagues") ? espn : {})) as never;
    const { now } = bar({}, fetch);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.click(await screen.findByRole("button", { name: /Use ESPN league 123456/ }));
    expect(now()).toMatchObject({ teams: 8, scoringChecked: false, source: { kind: "espn" } });
    expect(describeSetup(now())).toContain("scoring: check this");
    // The note is there while the form is open, and Done does not count as checking it.
    expect(screen.getByText(/scoring isn't read from your league/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(now().scoringChecked).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.click(screen.getByRole("button", { name: "PPR is right" }));
    expect(now().scoringChecked).toBe(true);
    expect(describeSetup(now())).toContain("PPR");
  });

  it("uses the nearest size for an ESPN league the pages can't take", async () => {
    const espn = [
      { leagueId: "999", season: 2027, readAt: "2027-08-01T00:00:00Z", teams: 20, slots: {} },
    ];
    const fetch = ((url: string) => ok(url.includes("/espn/leagues") ? espn : {})) as never;
    const { now } = bar({ slot: 3 }, fetch);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.click(await screen.findByRole("button", { name: /Use ESPN league 999/ }));
    expect(now().teams).toBe(16);
    expect(
      screen.getAllByText(/Your league has 20 teams; these pages take 4 to 16, so 16 is used/)
        .length,
    ).toBeGreaterThan(0);
  });

  it("uses the nearest size for a Sleeper league the pages can't take", async () => {
    const read = {
      league: {
        teams: 18,
        lineup: "1qb",
        scoring: "half",
        bench: 6,
        flex: 1,
        tePremium: 0,
        kicker: true,
        draftType: "snake",
        slot: 17,
        budget: 200,
        reversalRound: 0,
        formatName: "",
        maxKeepers: 2,
        scoringLeftOut: [],
        catchPoints: null,
        leagueTeams: null,
        leagueBudget: null,
        slots: {},
        passTd: 4,
      },
      players: [],
      costSeason: null,
      roundsEarlier: 0,
    };
    const { now } = bar({}, ((url: string) =>
      ok(url.includes("/espn/leagues") ? [] : read)) as never);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Sleeper league link"), {
      target: { value: "1180000000000000001" },
    });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), {
      target: { value: "someone" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await waitFor(() => expect(now().source.kind).toBe("sleeper"));
    expect(now()).toMatchObject({ teams: 16, slot: 16 });
    expect(screen.getByRole("status").textContent).toContain(
      "Your league has 18 teams; these pages take 4 to 16, so 16 is used.",
    );
  });

  it("fills in from a Sleeper league", async () => {
    const read = {
      league: {
        teams: 10,
        lineup: "sf",
        scoring: "half",
        bench: 5,
        flex: 2,
        tePremium: 0.5,
        kicker: false,
        draftType: "snake",
        slot: 4,
        budget: 200,
        reversalRound: 0,
        maxKeepers: 2,
        scoringLeftOut: [],
        catchPoints: null,
        leagueTeams: null,
        leagueBudget: null,
        slots: {},
        passTd: 4,
      },
      players: [],
      costSeason: null,
      roundsEarlier: 0,
      leagueName: " Porch League ",
    };
    const asked: string[] = [];
    const fetch = ((url: string) => {
      asked.push(url);
      return ok(url.includes("/espn/leagues") ? [] : read);
    }) as never;
    const { now } = bar({}, fetch);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Sleeper league link"), {
      target: { value: "https://sleeper.com/leagues/1180000000000000001/team" },
    });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), {
      target: { value: "someone" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await waitFor(() =>
      expect(now().source).toEqual({
        kind: "sleeper",
        id: "1180000000000000001",
        name: "Porch League",
      }),
    );
    expect(now()).toMatchObject({ teams: 10, scoring: "half", tePremium: 0.5, slot: 4 });
    expect(lineupOf(now().slots)).toBe("sf");
    expect(describeSetup(now())).toBe("10 teams · half PPR · superflex · snake · pick 4");
    expect(asked.some((u) => u.includes("/keepers/sleeper/1180000000000000001"))).toBe(true);
  });

  const league3wr = {
    teams: 12,
    lineup: "1qb",
    scoring: "ppr",
    bench: 6,
    flex: 2,
    tePremium: 0,
    kicker: false,
    draftType: "snake",
    slot: null,
    budget: 200,
    reversalRound: 0,
    maxKeepers: 2,
    scoringLeftOut: [],
    catchPoints: null,
    leagueTeams: null,
    leagueBudget: null,
    slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, WRRB_FLEX: 1, BN: 6 },
    passTd: 6,
  };
  const readOf = (league: unknown) => ({
    league,
    players: [],
    costSeason: null,
    roundsEarlier: 0,
  });
  const fillFrom = async (league: unknown, over: Partial<LeagueSetup> = {}) => {
    const fetch = ((url: string) =>
      ok(url.includes("/espn/leagues") ? [] : readOf(league))) as never;
    const held = bar({ passTd: 4, ...over }, fetch);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Sleeper league link"), {
      target: { value: "1180000000000000001" },
    });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), {
      target: { value: "someone" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await waitFor(() => expect(held.now().source.kind).toBe("sleeper"));
    return held;
  };

  it("fills in a Sleeper league's own lineup and passing touchdown", async () => {
    const { now } = await fillFrom(league3wr, {
      slots: { QB: 1, RB: 3, WR: 3, TE: 1, K: 1, DEF: 1, BN: 4 },
    });
    // Its own spots (3 WR, two flex kinds, no kicker, no D/ST), not the last league's.
    expect(now().slots).toEqual({
      QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, WRRB_FLEX: 1, BN: 6,
    }); // prettier-ignore
    expect(now().passTd).toBe(6);
    expect(now().formatRead).toBe(true);
    expect(sheetSettings(now())).toMatchObject({ slots: now().slots });
    expect(boardFormat(now()).passTd).toBe(6);
    await screen.findByText(/Filled in from your Sleeper league\./);
    expect(document.body.textContent).not.toMatch(/Sleeper doesn't say/);
  });

  it("uses the nearest passing touchdown and says so, and the usual one when not said", async () => {
    const five = await fillFrom({ ...league3wr, passTd: 5 });
    expect(five.now().passTd).toBe(4);
    await screen.findByText(/pays 5 for a passing touchdown.*so 4 is used/);
    cleanup();
    const none = await fillFrom({ ...league3wr, passTd: null });
    expect(none.now().passTd).toBe(4);
    await screen.findByText(/Sleeper didn't say what a passing touchdown pays/);
  });

  it("uses the usual lineup, and says so, when Sleeper lists none the pages can hold", async () => {
    const { now } = await fillFrom({ ...league3wr, slots: {} });
    expect(now().slots).toEqual({ QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 2, DEF: 1, BN: 6 });
    await screen.findByText(/one these pages can't hold/);
  });

  it("reads a Sleeper setup saved before the lineup was read, once, and keeps edits", async () => {
    const asked: string[] = [];
    const fetch = ((url: string) => {
      asked.push(url);
      return ok(url.includes("/espn/leagues") ? [] : readOf(league3wr));
    }) as never;
    const old: Partial<LeagueSetup> = {
      source: { kind: "sleeper", id: "1180000000000000001" },
      platform: "sleeper",
      scoring: "half",
    };
    const held = bar(old, fetch, { "ontheclock.keepers.sleeperUser.v1": "someone" });
    await waitFor(() => expect(held.now().formatRead).toBe(true));
    expect(held.now().slots.WR).toBe(3);
    expect(held.now().passTd).toBe(6);
    expect(held.now().scoring).toBe("half"); // only the lineup and touchdown come over
    await screen.findByText(/lineup and passing touchdown were read/);
    expect(asked.filter((u) => u.includes("/keepers/sleeper/")).length).toBe(1);
    cleanup();
    // The person changed the touchdown before: it stands, and nothing is read.
    const asked2: string[] = [];
    bar(
      { ...old, passTd: 6, formatRead: true },
      ((url: string) => {
        asked2.push(url);
        return ok([]);
      }) as never,
      { "ontheclock.keepers.sleeperUser.v1": "someone" },
    );
    await new Promise((r) => setTimeout(r, 20));
    expect(asked2.some((u) => u.includes("/keepers/sleeper/"))).toBe(false);
  });

  it("marks a lineup edit as the person's own", () => {
    const { now } = bar({ source: { kind: "sleeper", id: "1" }, platform: "sleeper" });
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.change(screen.getByLabelText("Quarterbacks"), { target: { value: "sf" } });
    expect(now().formatRead).toBe(true);
  });

  it("keeps the defense when a Sleeper league has no kicker", async () => {
    const read = {
      league: {
        teams: 10,
        lineup: "1qb",
        scoring: "ppr",
        bench: 6,
        flex: 1,
        tePremium: 0,
        kicker: false,
        draftType: "snake",
        slot: null,
        budget: 200,
        reversalRound: 0,
        maxKeepers: 2,
        scoringLeftOut: [],
        catchPoints: null,
        leagueTeams: null,
        leagueBudget: null,
        slots: {},
        passTd: 4,
      },
      players: [],
      costSeason: null,
      roundsEarlier: 0,
    };
    const { now } = bar({}, ((url: string) =>
      ok(url.includes("/espn/leagues") ? [] : read)) as never);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Sleeper league link"), {
      target: { value: "1180000000000000001" },
    });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), {
      target: { value: "someone" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await waitFor(() => expect(now().source.kind).toBe("sleeper"));
    expect(now().slots.K ?? 0).toBe(0);
    expect(now().slots.DEF).toBe(1);
  });

  it("says a league named without its settings, and fills them in from it", async () => {
    const read = {
      league: {
        teams: 12,
        lineup: "sf",
        scoring: "half",
        bench: 5,
        flex: 2,
        tePremium: 0,
        kicker: true,
        draftType: "snake",
        slot: 3,
        budget: 200,
        reversalRound: 0,
        maxKeepers: 2,
        scoringLeftOut: [],
        catchPoints: null,
        leagueTeams: null,
        leagueBudget: null,
        slots: {},
        passTd: 4,
      },
      players: [],
      costSeason: null,
      roundsEarlier: 0,
    };
    const { now, store } = bar(
      { source: { kind: "sleeper", id: "1180000000000000001" }, settingsRead: false },
      ((url: string) => ok(url.includes("/espn/leagues") ? [] : read)) as never,
    );
    expect(screen.getByText("Settings not read yet")).toBeTruthy();
    expect(screen.queryByText(/settings were not read/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    expect(screen.getByText(/settings were not read/)).toBeTruthy();
    // No username is known yet: the form asks for it.
    fireEvent.click(screen.getByRole("button", { name: "Fill in from this league" }));
    await screen.findByText(/Type your Sleeper username below/);
    store.setItem("ontheclock.keepers.sleeperUser.v1", "someone");
    fireEvent.click(screen.getByRole("button", { name: "Fill in from this league" }));
    await waitFor(() => expect(now().settingsRead).toBe(true));
    expect(now()).toMatchObject({ teams: 12, scoring: "half", slot: 3 });
    expect(screen.queryByText(/settings were not read/)).toBeNull();
  });

  it("makes a league filled in the League page's league too", async () => {
    const read = {
      league: {
        teams: 10, lineup: "1qb", scoring: "ppr", bench: 6, flex: 1, tePremium: 0, kicker: true,
        draftType: "snake", slot: null, budget: 200, reversalRound: 0, maxKeepers: 2, scoringLeftOut: [],
      },
      players: [], costSeason: null, roundsEarlier: 0,
    }; // prettier-ignore
    const espn = [
      { leagueId: "123456", season: 2027, readAt: "2027-08-01T00:00:00Z", teams: 8, slots: {} },
    ];
    const { store } = bar({}, ((url: string) =>
      ok(url.includes("/espn/leagues") ? espn : read)) as never);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Sleeper league link"), {
      target: { value: "1180000000000000001" },
    });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), {
      target: { value: "someone" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await waitFor(() => expect(loadChoice(store)?.leagueId).toBe("1180000000000000001"));
    expect(loadChoice(store)?.username).toBe("someone");
    fireEvent.click(await screen.findByRole("button", { name: /Use ESPN league 123456/ }));
    expect(store.getItem(ESPN_CHOICE_KEY)).toBe("123456");
    expect(loadPlatform(store)).toBe("espn");
  });

  const READ_12 = {
    league: {
      teams: 12, lineup: "1qb", scoring: "ppr", bench: 6, flex: 1, tePremium: 0, kicker: true,
      draftType: "snake", slot: null, budget: 200, reversalRound: 0, maxKeepers: 2, scoringLeftOut: [],
    },
    players: [], costSeason: null, roundsEarlier: 0,
  }; // prettier-ignore

  it("reads a league chosen on the League page by itself, with the name it was chosen with", async () => {
    const store = new Memory();
    // The League page's own chooser: its choice, written into the record.
    rememberSleeper(store, { leagueId: "1180000000000000001", username: "me" });
    expect(loadSetup(store).settingsRead).toBe(false);
    const asked: string[] = [];
    const fetch = ((url: string) => {
      asked.push(url);
      return ok(url.includes("/keepers/sleeper/") ? READ_12 : []);
    }) as never;
    render(<BoardApp serverUrl="https://otc.example" storage={store} fetch={fetch} />);
    await waitFor(() => expect(loadSetup(store).settingsRead).toBe(true));
    expect(loadSetup(store).teams).toBe(12);
    expect(asked.some((u) => u.includes("/keepers/sleeper/1180000000000000001?user=me"))).toBe(
      true,
    );
    expect(screen.getByText(/^12 teams · PPR · 1 QB/)).toBeTruthy();
  });

  it("keeps what is typed while the automatic read is still running", async () => {
    for (const status of [200, 503]) {
      cleanup();
      const store = new Memory();
      rememberSleeper(store, { leagueId: "1180000000000000001", username: "me" });
      const slow = ((url: string) =>
        new Promise((resolve) =>
          setTimeout(() => {
            const keepers = url.includes("/keepers/sleeper/");
            resolve({
              status: keepers ? status : 200,
              json: () => Promise.resolve(keepers ? READ_12 : []),
            });
          }, 60),
        )) as never;
      let current = loadSetup(store);
      function Held(): JSX.Element {
        const [setup, setSetup] = useState(current);
        return (
          <LeagueBar
            setup={setup}
            onChange={(next) => {
              current = next;
              setSetup(next);
            }}
            storage={store}
            serverUrl="https://otc.example"
            token=""
            fetch={slow}
          />
        );
      }
      render(<Held />);
      fireEvent.click(screen.getByRole("button", { name: "Change" }));
      fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "8" } });
      fireEvent.input(screen.getByLabelText("Your draft spot"), { target: { value: "7" } });
      await new Promise((r) => setTimeout(r, 200));
      expect(current).toMatchObject({ teams: 8, slot: 7, settingsRead: true });
      // The answer is not used, and says nothing.
      expect(screen.queryByText(/Filled in from your Sleeper league/)).toBeNull();
      expect(screen.queryByText(/couldn't|server answered|Try again/i)).toBeNull();
    }
  });

  it("ignores an automatic read that lands after another league was picked", async () => {
    const store = new Memory();
    rememberSleeper(store, { leagueId: "1180000000000000001", username: "me" });
    const slow = ((url: string) =>
      new Promise((resolve) =>
        setTimeout(
          () =>
            resolve({
              status: 200,
              json: () => Promise.resolve(url.includes("/keepers/sleeper/") ? READ_12 : []),
            }),
          60,
        ),
      )) as never;
    let current = loadSetup(store);
    function Held(): JSX.Element {
      const [setup, setSetup] = useState(current);
      return (
        <LeagueBar
          setup={setup}
          onChange={(next) => {
            current = next;
            setSetup(next);
          }}
          storage={store}
          serverUrl="https://otc.example"
          token=""
          fetch={slow}
        />
      );
    }
    render(<Held />);
    // Meanwhile another league is named on the League page.
    rememberSleeper(store, { leagueId: "1180000000000000009", username: "me" });
    await new Promise((r) => setTimeout(r, 200));
    expect(loadSetup(store)).toMatchObject({
      source: { kind: "sleeper", id: "1180000000000000009" },
      settingsRead: false,
      teams: 10,
    });
  });

  it("fills in with a username typed in the form when none is known", async () => {
    const { now } = bar(
      { source: { kind: "sleeper", id: "1180000000000000001" }, settingsRead: false },
      ((url: string) => ok(url.includes("/keepers/sleeper/") ? READ_12 : [])) as never,
    );
    // The to-do list leads to the way to fill it in.
    fireEvent.click(screen.getByRole("button", { name: /to do$/ }));
    fireEvent.click(screen.getByRole("button", { name: "Fill them in" }));
    expect(document.activeElement?.textContent).toBe("Fill in from this league");
    fireEvent.click(screen.getByRole("button", { name: "Fill in from this league" }));
    await screen.findByText(/Type your Sleeper username below/);
    // The form's link box already holds the league.
    expect(screen.getByLabelText<HTMLInputElement>("Sleeper league link").value).toBe(
      "1180000000000000001",
    );
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await waitFor(() => expect(now().settingsRead).toBe(true));
    expect(now().teams).toBe(12);
  });

  it("takes an edit as the person's own settings", () => {
    const { now } = bar({
      source: { kind: "sleeper", id: "1180000000000000001" },
      settingsRead: false,
    });
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "12" } });
    expect(now().settingsRead).toBe(true);
  });

  it("fills an ESPN league named without its settings from what the extension read", async () => {
    const espn = [
      { leagueId: "123456", season: 2027, readAt: "2027-08-01T00:00:00Z", teams: 8, slots: {} },
    ];
    const { now } = bar({ source: { kind: "espn", id: "123456" }, settingsRead: false }, ((
      url: string,
    ) => ok(url.includes("/espn/leagues") ? espn : {})) as never);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.click(screen.getByRole("button", { name: "Fill in from this league" }));
    await waitFor(() => expect(now().settingsRead).toBe(true));
    expect(now().teams).toBe(8);
  });

  it("leaves the draft spot empty when it isn't known", () => {
    const { now } = bar();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    const spot = screen.getByLabelText<HTMLInputElement>("Your draft spot");
    expect(spot.value).toBe("");
    fireEvent.input(spot, { target: { value: "4" } });
    expect(now().slot).toBe(4);
    fireEvent.input(spot, { target: { value: "" } });
    expect(now().slot).toBe(0);
    expect(spot.value).toBe("");
  });

  it("says when a Sleeper link isn't one", async () => {
    bar();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Sleeper league link"), { target: { value: "hello" } });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await screen.findByText("That isn't a Sleeper league link or number.");
  });
});

describe("one setup for the prep pages", () => {
  it("is set on the board and found by the cheat sheet", async () => {
    const store = new Memory();
    const asked: string[] = [];
    const fetch = ((url: string) => {
      asked.push(url);
      return ok(url.includes("/board") ? { players: [], tiers: [] } : []);
    }) as never;
    render(<BoardApp serverUrl="https://otc.example" storage={store} fetch={fetch} />);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText("Quarterbacks"), { target: { value: "sf" } });
    await waitFor(() =>
      expect(asked.some((u) => u.includes("teams=8") && u.includes("superflex=true"))).toBe(true),
    );
    cleanup();
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fetch} />);
    expect(screen.getByText("8 teams · PPR · superflex · snake")).toBeTruthy();
    // The keeper page asks the server about the same league.
    cleanup();
    const bodies: string[] = [];
    const keepers = ((url: string, init: { body?: string }) => {
      if (init.body !== undefined) bodies.push(init.body);
      return ok(url.includes("/keepers/players") ? [] : {});
    }) as never;
    render(
      <KeepersApp
        serverUrl="https://otc.example"
        storage={store}
        fetch={keepers}
        search={`?k=${encodeURIComponent("5|Ann Back|1")}`}
      />,
    );
    expect(screen.getByText("8 teams · PPR · superflex · snake")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Compare my keepers" }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(JSON.parse(bodies[0] ?? "{}").league).toMatchObject({ teams: 8, lineup: "sf" });
    // And the scouting page shows it too, with no league form of its own.
    cleanup();
    render(<ScoutingApp serverUrl="https://otc.example" storage={store} fetch={fetch} />);
    expect(screen.getByText("8 teams · PPR · superflex · snake")).toBeTruthy();
  });
});

describe("a Sleeper league's lineup read over a saved setup", () => {
  const L = {
    teams: 12, lineup: "1qb", scoring: "ppr", bench: 6, flex: 2, tePremium: 0, kicker: false, defenders: 0,
    draftType: "snake", slot: null, budget: 200, reversalRound: 0, maxKeepers: 2,
    slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, WRRB_FLEX: 1, BN: 6 }, passTd: 6,
    draftDate: null, drafted: false,
    scoringLeftOut: [], catchPoints: null, leagueTeams: null, leagueBudget: null, formatName: "",
  } as const; // prettier-ignore
  const body = (league: unknown) => ({ league, players: [], costSeason: null, roundsEarlier: 0 });
  const old: LeagueSetup = {
    ...DEFAULT_SETUP,
    source: { kind: "sleeper", id: "118" },
    platform: "sleeper",
    teams: 12,
  };
  const extras = { maxKeepers: 2, reversalRound: 0, linear: false };
  const user = { "ontheclock.keepers.sleeperUser.v1": "someone" };
  const reply = (b: unknown, status = 200) =>
    Promise.resolve({ status, json: () => Promise.resolve(b) });

  it("sends every kind of flex spot to the keeper calculator, at most 3", () => {
    const one = cleanSetup({ ...DEFAULT_SETUP, ...setupFromSleeper(L, "118") });
    expect(formatFromSetup(one, extras).flex).toBe(2);
    const four = { ...L, flex: 3, slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 4, BN: 6 } };
    const many = cleanSetup({ ...DEFAULT_SETUP, ...setupFromSleeper(four, "118") });
    expect(formatFromSetup(many, extras).flex).toBe(3);
  });

  it("keeps what is edited while the automatic read runs", async () => {
    let answer: (() => void) | undefined;
    const fetch = ((url: string) =>
      url.includes("/keepers/sleeper/")
        ? new Promise((resolve) => {
            answer = () => resolve({ status: 200, json: () => Promise.resolve(body(L)) });
          })
        : reply([])) as never;
    const { now } = bar(old, fetch, user);
    await waitFor(() => expect(answer).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText("Scoring"), { target: { value: "half" } });
    answer?.();
    await waitFor(() => expect(now().slots.WR).toBe(3));
    expect([now().teams, now().scoring]).toEqual([8, "half"]);
  });

  it("does not read over a lineup or passing touchdown edited before the read ran", async () => {
    let asked = 0;
    const fetch = ((url: string) => {
      if (url.includes("/keepers/sleeper/")) asked += 1;
      return reply(url.includes("/keepers/sleeper/") ? body({ ...L, passTd: 5 }) : []);
    }) as never;
    let answer: (() => void) | undefined;
    const slow = ((url: string) =>
      url.includes("/keepers/sleeper/")
        ? new Promise((resolve) => {
            answer = () => resolve({ status: 200, json: () => Promise.resolve(body(L)) });
          })
        : reply([])) as never;
    // Edited while the read runs: the touchdown alone marks it, and the answer is dropped.
    const held = bar(old, slow, user);
    await waitFor(() => expect(answer).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.change(screen.getByLabelText("Passing TD"), { target: { value: "6" } });
    expect(held.now().formatRead).toBe(true);
    answer?.();
    await new Promise((r) => setTimeout(r, 20));
    expect(held.now().slots.WR).toBe(2);
    cleanup();
    // A save from before this change with its own numbers counts as read already.
    const memory = new Memory();
    memory.data = {
      [SETUP_KEY]: JSON.stringify({
        ...old,
        formatRead: undefined,
        passTd: 6,
        slots: { ...DEFAULT_SETUP.slots, WR: 4 },
      }),
    };
    const mine = bar(loadSetup(memory), fetch, user);
    await new Promise((r) => setTimeout(r, 30));
    expect([mine.now().passTd, mine.now().slots.WR, asked]).toEqual([6, 4, 0]);
  });

  it("reads a saved setup with the old fill's numbers, and says what had to change", async () => {
    const memory = new Memory();
    memory.data = { [SETUP_KEY]: JSON.stringify({ ...old, formatRead: undefined }) };
    const saved = bar(
      loadSetup(memory),
      ((url: string) =>
        reply(url.includes("/keepers/sleeper/") ? body({ ...L, passTd: 5 }) : [])) as never,
      user,
    );
    expect(saved.now().formatRead).toBe(false);
    await screen.findByText(/were read\..*pays 5 for a passing touchdown.*so 4 is used/);
  });

  it("reads nothing before the settings were read, after a failure, or after the page is gone", async () => {
    const asks: string[] = [];
    const failing = ((url: string) => {
      asks.push(url);
      return reply(url.includes("/keepers/sleeper/") ? { detail: "no" } : [], 500);
    }) as never;
    // A setup whose settings were never read is filled by its own read once, not twice.
    const okAsks: string[] = [];
    const filling = ((url: string) => {
      okAsks.push(url);
      return reply(url.includes("/keepers/sleeper/") ? body(L) : []);
    }) as never;
    bar({ ...old, settingsRead: false }, filling, user);
    await new Promise((r) => setTimeout(r, 40));
    expect(okAsks.filter((u) => u.includes("/keepers/sleeper/")).length).toBeLessThanOrEqual(1);
    cleanup();
    // A server problem changes nothing, and the next visit tries again.
    const second = bar(old, failing, user);
    await waitFor(() => expect(asks.some((u) => u.includes("/keepers/sleeper/"))).toBe(true));
    await new Promise((r) => setTimeout(r, 20));
    expect(second.now().formatRead).toBe(false);
    expect(second.now().slots.WR).toBe(2);
    cleanup();
    // The page is gone before the answer comes: it is dropped.
    let answer: (() => void) | undefined;
    const slow = ((url: string) =>
      url.includes("/keepers/sleeper/")
        ? new Promise((resolve) => {
            answer = () => resolve({ status: 200, json: () => Promise.resolve(body(L)) });
          })
        : reply([])) as never;
    const third = bar(old, slow, user);
    await waitFor(() => expect(answer).toBeTruthy());
    cleanup();
    await new Promise((r) => setTimeout(r, 5)); // preact runs the effect cleanups a tick later
    answer?.();
    await new Promise((r) => setTimeout(r, 20));
    expect(third.now().slots.WR).toBe(2);
  });

  it("marks a lineup typed on the cheat sheet as the person's own", () => {
    const store = new Memory();
    store.data = { [SETUP_KEY]: JSON.stringify(old) };
    render(
      <CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={() => reply([])} />,
    );
    fireEvent.input(screen.getByLabelText("WR"), { target: { value: "4" } });
    const now = loadSetup(store);
    expect([now.slots.WR, now.formatRead]).toEqual([4, true]);
  });

  it("caps a bench deeper than 30", () => {
    const deep = { ...L, bench: 30, slots: { ...L.slots, BN: 30 } };
    const got = cleanSetup({ ...DEFAULT_SETUP, ...setupFromSleeper(deep, "1") });
    expect(got.slots.BN).toBe(30);
  });
});

describe("what the prep pages don't count of a Sleeper league", () => {
  const PLAIN: LeagueFormat = {
    teams: 12, lineup: "1qb", scoring: "std", bench: 6, flex: 1, tePremium: 0, kicker: true,
    draftType: "snake", slot: 3, budget: 200, reversalRound: 0, maxKeepers: null,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, BN: 6 }, passTd: 4,
    draftDate: null, drafted: false,
    scoringLeftOut: [], catchPoints: null, leagueTeams: null, leagueBudget: null, formatName: "",
    defenders: 0,
  }; // prettier-ignore
  const said = (change: Partial<LeagueFormat>): string =>
    sleeperFillNote({ ...PLAIN, ...change }).replace("Filled in from your Sleeper league.", "");

  it("adds nothing for a league the pages hold", () => {
    expect(said({})).toBe("");
    expect(said({ scoring: "ppr" })).toBe("");
  });

  it("adds nothing when the server is older than the page and names no rules", () => {
    const { scoringLeftOut, ...older } = PLAIN;
    expect(scoringLeftOut).toEqual([]);
    expect(sleeperFillNote(older as LeagueFormat)).toBe("Filled in from your Sleeper league.");
  });

  it("names the other rules and the scoring used instead", () => {
    expect(said({ scoringLeftOut: ["first_downs", "carries"] }).trim()).toBe(
      "Your league also scores first downs and carries. These pages count standard scoring, so its players will be ranked a little differently. Your live draft uses your league's own scoring.",
    );
    expect(said({ scoringLeftOut: ["yardage_bonuses", "quarterback"] })).toContain(
      "yardage bonuses and quarterback completions, attempts or sacks.",
    );
  });

  it("says what a catch pays, or that only some catches differ", () => {
    const odd = { scoring: "half", scoringLeftOut: ["receptions"] } as const;
    expect(said({ ...odd, catchPoints: 0.25 }).trim()).toBe(
      "Your league pays 0.25 a catch. These pages use half PPR scoring. Your live draft uses your league's own scoring.",
    );
    expect(said(odd)).toContain("Your league pays some catches differently.");
    expect(
      said({ ...odd, catchPoints: 0.25, scoringLeftOut: ["receptions", "first_downs"] }),
    ).toContain("It also scores first downs, which these pages don't count.");
  });

  it("names an auction budget above $1000, only in an auction", () => {
    const rich = { budget: 1000, leagueBudget: 1500 };
    expect(said({ ...rich, draftType: "auction" })).toContain("budget is $1500");
    expect(said(rich)).toBe("");
  });

  it("calls a linear draft linear until the draft type is picked again", () => {
    const linear = cleanSetup({
      ...DEFAULT_SETUP,
      ...setupFromSleeper({ ...PLAIN, draftType: "linear" }, "1"),
    });
    expect(describeSetup(linear)).toContain("· linear · pick 3");
    const store = new Memory();
    store.data = { [SETUP_KEY]: JSON.stringify(linear) };
    expect(describeSetup(loadSetup(store))).toContain("linear");
  });
});
