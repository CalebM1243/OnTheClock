import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import {
  call,
  leagueTeams,
  dollars,
  makePick,
  nominate,
  placeBid,
  playersLeft,
  problemFor,
  startPractice,
  DEFAULT_SETTINGS,
  type PracticeFetch,
  type PracticeState,
} from "../src/practice/load";
import { DEFAULT_SETUP, saveSetup, SETUP_KEY } from "../src/site/league-setup";
import { PracticeApp, rememberedDraft } from "../src/practice/PracticeApp";
import { loadReady } from "../src/site/ready";
import { NEEDS_HTTPS } from "../src/stats/load";
import { loadLeagueForm } from "../src/site/league-form-later";

// What "Change" opens is a script of its own: here before the page is drawn.
beforeAll(async () => void (await loadLeagueForm()));

afterEach(cleanup);

const BASE = "https://otc.example";
const DRAFT = `practice-${"ab12".repeat(8)}`;

function memory(start: Record<string, string> = {}): TextStore & { data: Record<string, string> } {
  const data = { ...start };
  return {
    data,
    getItem: (key) => data[key] ?? null,
    setItem: (key, value) => {
      data[key] = value;
    },
  };
}

function state(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: DRAFT,
    slot: 3,
    managerId: "m3",
    teams: 8,
    rounds: 15,
    picksMade: 2,
    totalPicks: 120,
    complete: false,
    yourTurn: true,
    clock: { pickNo: 3, round: 1, roundPick: 3, slot: 3, managerId: "m3" },
    clockTeam: "You",
    recent: [
      {
        pickNo: 1,
        round: 1,
        team: "Team 1",
        isYou: false,
        name: "Bijan Robinson",
        position: "RB",
        price: null,
        playerId: null,
        nflTeam: null,
      },
    ],
    mine: [],
    leaguemates: [],
    notes: ["Every computer seat starts from the average drafter."],
    auction: null,
    byHand: false,
    entered: [],
    canUndo: false,
    ...extra,
  };
}

const PLAYERS = [
  { playerId: "9509", name: "Ja'Marr Chase", position: "WR", nflTeam: "CIN", adp: 2.1 },
  { playerId: "4866", name: "Saquon Barkley", position: "RB", nflTeam: "PHI", adp: 3.4 },
];

type Seen = { url: string; method: string; headers: Record<string, string>; body?: string };

/** A league of eight, the fewest a practice draft takes; team "4" is Gridiron Gurus. */
const EIGHT = Array.from({ length: 8 }, (_, i) => ({
  teamId: `${i + 1}`,
  name: i === 3 ? "Gridiron Gurus" : `Team ${i + 1}`,
}));

function server(answers: (seen: Seen) => { status: number; body?: unknown }): {
  fetch: PracticeFetch;
  seen: Seen[];
} {
  const seen: Seen[] = [];
  const fetch: PracticeFetch = (url, init) => {
    const one: Seen = { url, method: init.method ?? "GET", headers: init.headers };
    if (init.body !== undefined) one.body = init.body;
    seen.push(one);
    const answer = answers(one);
    return Promise.resolve({ status: answer.status, json: () => Promise.resolve(answer.body) });
  };
  return { fetch, seen };
}

describe("the practice routes", () => {
  it("sends the key, the body and the method", async () => {
    const { fetch, seen } = server(() => ({ status: 201, body: state() }));
    const answer = await startPractice({ fetch, baseUrl: BASE, token: "k" }, DEFAULT_SETTINGS);
    expect(answer).toEqual({ ok: true, value: state() });
    expect(seen[0]?.url).toBe(`${BASE}/api/v1/practice`);
    expect(seen[0]?.method).toBe("POST");
    expect(seen[0]?.headers.Authorization).toBe("Bearer k");
    expect(JSON.parse(seen[0]?.body ?? "{}")).toMatchObject({ teams: 12, slot: null });
  });

  it("sends no key when signed in by cookie", async () => {
    const { fetch, seen } = server(() => ({ status: 200, body: { teams: [] } }));
    await leagueTeams({ fetch, baseUrl: BASE, token: "" }, "123456789");
    expect(seen[0]?.headers.Authorization).toBeUndefined();
    expect(seen[0]?.url).toBe(`${BASE}/api/v1/practice/leagues/123456789`);
  });

  it("asks for players with a search and a position", async () => {
    const { fetch, seen } = server(() => ({ status: 200, body: { players: PLAYERS } }));
    const answer = await playersLeft({ fetch, baseUrl: BASE, token: "" }, DRAFT, " cha ", "WR");
    expect(answer).toEqual({ ok: true, value: PLAYERS });
    const url = new URL(seen[0]?.url ?? "");
    expect(url.searchParams.get("q")).toBe("cha");
    expect(url.searchParams.get("position")).toBe("WR");
  });

  it("says what a refusal means", async () => {
    const { fetch } = server(() => ({ status: 409, body: { detail: "it is not your turn" } }));
    expect(await makePick({ fetch, baseUrl: BASE, token: "" }, DRAFT, "1")).toEqual({
      ok: false,
      status: 409,
      message: "it is not your turn",
    });
    expect(problemFor(401, null)).toMatch(/Sign in/);
    expect(problemFor(404, "x")).toMatch(/ended/);
    expect(problemFor(503, null)).toMatch(/busy/);
    expect(problemFor(500, null)).toBe(
      "Something went wrong on our side. Try again in a minute. (500)",
    );
  });

  it("never sends the key over plain http and survives a network failure", async () => {
    const fetch = vi.fn<PracticeFetch>(() => Promise.reject(new Error("offline")));
    expect(await call({ fetch, baseUrl: "http://otc.example", token: "k" }, "")).toEqual({
      ok: false,
      status: 0,
      message: NEEDS_HTTPS,
    });
    expect(fetch).not.toHaveBeenCalled();
    const answer = await call({ fetch, baseUrl: BASE, token: "k" }, "");
    expect(answer.ok).toBe(false);
  });
});

describe("the practice page", () => {
  it("remembers only a practice draft id", () => {
    expect(rememberedDraft(memory({ "ontheclock.practice.v1": DRAFT }))).toBe(DRAFT);
    expect(rememberedDraft(memory({ "ontheclock.practice.v1": "../x" }))).toBeNull();
    expect(rememberedDraft(memory())).toBeNull();
  });

  it("starts a draft, opens the channel for the person's team and drafts a player", async () => {
    const after = state({
      picksMade: 13,
      yourTurn: true,
      mine: [{ ...state().recent[0]!, isYou: true, team: "You", pickNo: 3 }],
    });
    const { fetch, seen } = server((one) => {
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      if (one.url.endsWith("/pick")) return { status: 200, body: after };
      return { status: 201, body: state() };
    });
    const opened: { draftId: string; slot: unknown }[] = [];
    const storage = memory();
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={storage}
        fetch={fetch}
        createClient={(options) => {
          opened.push({ draftId: options.draftId, slot: options.hello.slot });
          return { start: () => undefined, stop: () => undefined, retry: () => undefined };
        }}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Start the practice draft" }));
    await screen.findByText("You're on the clock.");
    expect(storage.data["ontheclock.practice.v1"]).toBe(DRAFT);
    await waitFor(() => expect(opened).toEqual([{ draftId: DRAFT, slot: 3 }]));
    fireEvent.click(await screen.findByRole("button", { name: "Draft Ja'Marr Chase" }));
    await waitFor(() => expect(seen.some((s) => s.url.endsWith("/pick"))).toBe(true));
    const picked = seen.find((s) => s.url.endsWith("/pick"));
    expect(JSON.parse(picked?.body ?? "{}")).toEqual({ playerId: "9509" });
    await screen.findByRole("region", { name: "Your team" });
  });

  it("does not let the person draft when it is not their turn", async () => {
    const { fetch } = server((one) =>
      one.url.includes("/players")
        ? { status: 200, body: { players: PLAYERS } }
        : { status: 200, body: state({ yourTurn: false, clockTeam: "Team 4" }) },
    );
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory({ "ontheclock.practice.v1": DRAFT })}
        fetch={fetch}
        createClient={() => ({
          start: () => undefined,
          stop: () => undefined,
          retry: () => undefined,
        })}
      />,
    );
    await screen.findByText(/Team 4 is picking/);
    const button = await screen.findByRole("button", { name: "Draft Ja'Marr Chase" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
  });

  it("goes back to the settings when the remembered draft has ended", async () => {
    const storage = memory({ "ontheclock.practice.v1": DRAFT });
    const { fetch } = server(() => ({ status: 404, body: { detail: "gone" } }));
    render(<PracticeApp serverUrl={BASE} storage={storage} fetch={fetch} />);
    await screen.findByRole("button", { name: "Start the practice draft" });
    expect(storage.data["ontheclock.practice.v1"]).toBe("");
  });

  /** "Your league" as saved on the other Prep pages. */
  const record = (change: Partial<typeof DEFAULT_SETUP>): Record<string, string> => {
    const saved = memory();
    saveSetup(saved, { ...DEFAULT_SETUP, ...change });
    return { [SETUP_KEY]: saved.getItem(SETUP_KEY) ?? "" };
  };
  const quiet = () => ({ start: () => undefined, stop: () => undefined, retry: () => undefined });
  const teamsServer = () =>
    server((one) =>
      one.url.includes("/leagues/")
        ? { status: 200, body: { teams: EIGHT } }
        : { status: 201, body: state() },
    );

  it("practices in the Sleeper league chosen in Your league, after the person's team is chosen", async () => {
    const { fetch, seen } = teamsServer();
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory(record({ source: { kind: "sleeper", id: "1180000000000000001" } }))}
        fetch={fetch}
        createClient={quiet}
      />,
    );
    const start = screen.getByRole("button", { name: "Start the practice draft" });
    expect((start as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByLabelText(/Sleeper league link/)).toBeNull();
    fireEvent.change(await screen.findByLabelText("Which team is yours?"), {
      target: { value: "4" },
    });
    fireEvent.click(start);
    await screen.findByText("You're on the clock.");
    const body = JSON.parse(seen.find((s) => s.method === "POST")?.body ?? "{}");
    expect(body).toMatchObject({ sleeperLeague: "1180000000000000001", team: "4" });
  });

  it("practices with the league's settings only when asked", async () => {
    const { fetch, seen } = teamsServer();
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory(
          record({ source: { kind: "sleeper", id: "1180000000000000001" }, teams: 10, slot: 3 }),
        )}
        fetch={fetch}
        createClient={quiet}
      />,
    );
    await screen.findByLabelText("Which team is yours?");
    fireEvent.click(screen.getByRole("radio", { name: "Your league's settings" }));
    expect(screen.queryByLabelText("Which team is yours?")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await screen.findByText("You're on the clock.");
    const body = JSON.parse(seen.find((s) => s.method === "POST")?.body ?? "{}");
    expect(body).toMatchObject({ teams: 10, slot: 3 });
    expect(body.sleeperLeague).toBeUndefined();
  });

  it("sends the settings Your league holds, and no draft spot when it is not known", async () => {
    const { fetch, seen } = server(() => ({ status: 201, body: state() }));
    const slots = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 2, SUPER_FLEX: 1, BN: 7 };
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory(
          record({
            teams: 10,
            scoring: "half",
            tePremium: 0.5,
            auction: true,
            budget: 300,
            slot: 0,
            slots,
          } as never),
        )}
        fetch={fetch}
        createClient={quiet}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Start the practice draft" }));
    await screen.findByText("You're on the clock.");
    const body = JSON.parse(seen.find((s) => s.method === "POST")?.body ?? "{}");
    expect(body).toMatchObject({
      teams: 10,
      scoring: "half",
      lineup: "sf",
      flex: 2,
      bench: 7,
      kicker: false,
      tePremium: 0.5,
      draftType: "auction",
      budget: 300,
    });
    expect(body.slot).toBeNull();
  });

  it("says what a practice draft changes about the settings it sends, and only then", async () => {
    const { fetch } = teamsServer();
    const slots = { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, DEF: 1, BN: 25 };
    const view = render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory(record({ slots, passTd: 6 } as never))}
        fetch={fetch}
        createClient={quiet}
      />,
    );
    await screen.findByText(
      "Practice uses 20 bench spots (yours has 25); 2 RB, 2 WR, 1 TE and 1 DEF to start, whatever your league starts; 4-point passing touchdowns.",
    );
    view.unmount();
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory(
          record({
            slots,
            passTd: 6,
            source: { kind: "sleeper", id: "1180000000000000001" },
          } as never),
        )}
        fetch={fetch}
        createClient={quiet}
      />,
    );
    await screen.findByLabelText("Which team is yours?");
    expect(screen.queryByText(/Practice uses/)).toBeNull();
  });

  it("practices in the league named in the address, reading its teams by itself", async () => {
    const { fetch, seen } = teamsServer();
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory()}
        fetch={fetch}
        leagueFromAddress="1180000000000000001"
      />,
    );
    await screen.findByLabelText("Which team is yours?");
    expect(screen.getByText(/Sleeper league 1180000000000000001/)).toBeTruthy();
    expect(screen.queryByLabelText(/Sleeper league link/)).toBeNull();
    expect(seen.filter((s) => s.url.includes("/leagues/1180000000000000001"))).toHaveLength(1);
  });

  const teamsOf = (n: number) => ({
    teams: Array.from({ length: n }, (_, i) => ({ teamId: `${i}`, name: `T${i}` })),
  });
  const DYNASTY = { detail: "dynasty leagues can't be practiced yet" };

  function openLeague(status: number, body: unknown, address?: string) {
    const made = server((one) =>
      one.url.includes("/leagues/") ? { status, body } : { status: 201, body: state() },
    );
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory()}
        fetch={made.fetch}
        {...(address === undefined ? {} : { leagueFromAddress: address })}
      />,
    );
    return made;
  }

  const posted = (seen: Seen[]): unknown =>
    JSON.parse(seen.find((s) => s.method === "POST")?.body ?? "{}");

  it.each([
    [422, DYNASTY, /dynasty league yet\./, 12],
    [200, teamsOf(18), /Yours has 18\./, 16],
    [200, teamsOf(6), /Yours has 6\./, 8],
  ])(
    "offers the settings for a league that can't be copied (%s)",
    async (status, body, words, size) => {
      const { seen } = openLeague(status, body, "1180000000000000001");
      await screen.findByText(words);
      expect(screen.queryByRole("alert")).toBeNull();
      screen.getByText(`You can still practice with ${size} teams and PPR scoring.`);
      fireEvent.click(screen.getByRole("button", { name: `Practice with ${size} teams` }));
      await screen.findByText("You're on the clock.");
      expect(posted(seen)).toMatchObject({ teams: size });
      expect(posted(seen)).not.toHaveProperty("sleeperLeague");
      expect(posted(seen)).not.toHaveProperty("mode");
    },
  );

  it("keeps entering every pick by hand for the offered draft", async () => {
    const { seen } = openLeague(422, DYNASTY, "1180000000000000001");
    await screen.findByText(/dynasty league yet/);
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Practice with 12 teams" }));
    await waitFor(() => expect(seen.some((s) => s.method === "POST")).toBe(true));
    expect(posted(seen)).toMatchObject({
      mode: "byHand",
      draftType: "snake",
      teams: 12,
      slot: 1,
    });
  });

  it("drops the offer with the league it was for", async () => {
    openLeague(422, DYNASTY, "1180000000000000001");
    await screen.findByText(/dynasty league yet/);
    fireEvent.click(screen.getByRole("radio", { name: "Your league's settings" }));
    expect(screen.queryByText(/dynasty league yet/)).toBeNull();
    screen.getByRole("button", { name: "Start the practice draft" });
  });

  it("ignores an address that isn't a league's number", async () => {
    const { fetch, seen } = server(() => ({ status: 201, body: state() }));
    render(
      <PracticeApp serverUrl={BASE} storage={memory()} fetch={fetch} leagueFromAddress="../etc" />,
    );
    const start = await screen.findByRole("button", { name: "Start the practice draft" });
    expect((start as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByLabelText("Which team is yours?")).toBeNull();
    // (The page asks which ESPN leagues were sent; it reads no Sleeper league.)
    expect(seen.filter((s) => s.url.includes("/leagues/"))).toEqual([]);
  });
});

function auctionState(extra: Partial<NonNullable<PracticeState["auction"]>> = {}): PracticeState {
  return state({
    clock: null,
    clockTeam: null,
    auction: {
      budget: 200,
      budgetLeft: 180,
      maxBid: 166,
      spotsLeft: 15,
      phase: "bid",
      block: {
        playerId: "4866",
        name: "Saquon Barkley",
        position: "RB",
        nflTeam: "PHI",
        nominator: "Team 4",
      },
      lastSale: { name: "Bijan Robinson", team: "Team 1", price: 61, yourBid: 40 },
      ...extra,
    },
  });
}

function page(fetch: PracticeFetch): void {
  render(
    <PracticeApp
      serverUrl={BASE}
      storage={memory({ "ontheclock.practice.v1": DRAFT })}
      fetch={fetch}
      createClient={() => ({
        start: () => undefined,
        stop: () => undefined,
        retry: () => undefined,
      })}
    />,
  );
}

describe("a practice auction", () => {
  it("reads a typed most-to-pay", () => {
    expect(dollars("12", 50)).toBe(12);
    expect(dollars(" $7 ", 50)).toBe(7);
    expect(dollars("0", 50)).toBe(0);
    expect(dollars("51", 50)).toBeNull();
    expect(dollars("1.5", 50)).toBeNull();
    expect(dollars("", 50)).toBeNull();
    expect(dollars("-3", 50)).toBeNull();
  });

  it("sends a nomination and a bid", async () => {
    const { fetch, seen } = server(() => ({ status: 200, body: auctionState() }));
    const api = { fetch, baseUrl: BASE, token: "k" };
    expect((await nominate(api, DRAFT, "9509", 25)).ok).toBe(true);
    expect((await placeBid(api, DRAFT, 0)).ok).toBe(true);
    expect(seen.map((s) => [s.method, s.url.split("/").pop()])).toEqual([
      ["POST", "nominate"],
      ["POST", "bid"],
    ]);
    expect(JSON.parse(seen[0]?.body ?? "{}")).toEqual({ playerId: "9509", maxBid: 25 });
    expect(JSON.parse(seen[1]?.body ?? "{}")).toEqual({ maxBid: 0 });
  });

  it("shows who is up, the money and the last sale, and bids", async () => {
    const { fetch, seen } = server((one) =>
      one.url.includes("/players")
        ? { status: 200, body: { players: PLAYERS } }
        : { status: 200, body: auctionState() },
    );
    page(fetch);
    await screen.findByText(/Up for bids:/);
    screen.getByText(/put up by Team 4/);
    screen.getByText(/Last sale: Bijan Robinson to Team 1 for \$61\. You bid \$40\./);
    screen.getByText(/most you can bid/);
    const putUp = await screen.findByRole("button", { name: "Put up Ja'Marr Chase" });
    expect((putUp as HTMLButtonElement).disabled).toBe(true);
    const field = screen.getByLabelText("The most you'll pay");
    fireEvent.input(field, { target: { value: "500" } });
    fireEvent.click(screen.getByRole("button", { name: "Bid" }));
    await screen.findByText(/at most \$166, or pass/);
    expect(seen.some((s) => s.url.endsWith("/bid"))).toBe(false);
    fireEvent.input(field, { target: { value: "30" } });
    fireEvent.click(screen.getByRole("button", { name: "Bid" }));
    await waitFor(() => expect(seen.some((s) => s.url.endsWith("/bid"))).toBe(true));
    expect(JSON.parse(seen.find((s) => s.url.endsWith("/bid"))?.body ?? "{}")).toEqual({
      maxBid: 30,
    });
  });

  it("passes", async () => {
    const { fetch, seen } = server((one) =>
      one.url.includes("/players")
        ? { status: 200, body: { players: PLAYERS } }
        : { status: 200, body: auctionState({ lastSale: null }) },
    );
    page(fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Pass" }));
    await waitFor(() => expect(seen.some((s) => s.url.endsWith("/bid"))).toBe(true));
    expect(JSON.parse(seen.find((s) => s.url.endsWith("/bid"))?.body ?? "{}")).toEqual({
      maxBid: 0,
    });
  });

  it("puts a player up at the most the person typed", async () => {
    const nominating = auctionState({ phase: "nominate", block: null });
    const { fetch, seen } = server((one) =>
      one.url.includes("/players")
        ? { status: 200, body: { players: PLAYERS } }
        : { status: 200, body: nominating },
    );
    page(fetch);
    await screen.findByText("Your turn to put a player up.");
    const button = await screen.findByRole("button", { name: "Put up Ja'Marr Chase" });
    fireEvent.click(button);
    await screen.findByText(/First say the most you'll pay/);
    fireEvent.input(screen.getByLabelText("The most you'll pay"), { target: { value: "45" } });
    fireEvent.click(button);
    await waitFor(() => expect(seen.some((s) => s.url.endsWith("/nominate"))).toBe(true));
    expect(JSON.parse(seen.find((s) => s.url.endsWith("/nominate"))?.body ?? "{}")).toEqual({
      playerId: "9509",
      maxBid: 45,
    });
  });

  it("lists what each team paid", async () => {
    const done = auctionState({ phase: null, block: null });
    const { fetch } = server((one) =>
      one.url.includes("/players")
        ? { status: 200, body: { players: PLAYERS } }
        : {
            status: 200,
            body: {
              ...done,
              mine: [{ ...state().recent[0]!, isYou: true, team: "You", price: 52 }],
            },
          },
    );
    page(fetch);
    const team = await screen.findByRole("region", { name: "Your team" });
    expect(team.textContent).toContain("$52");
  });
});

describe("practicing an ESPN league", () => {
  function setupPage(
    fetch: PracticeFetch,
    saved: Record<string, string> = {},
    espnFromAddress: string | null = null,
    leagueFromAddress: string | null = null,
  ): ReturnType<typeof memory> {
    const storage = memory(saved);
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={storage}
        fetch={fetch}
        espnFromAddress={espnFromAddress}
        leagueFromAddress={leagueFromAddress}
        createClient={() => ({
          start: () => undefined,
          stop: () => undefined,
          retry: () => undefined,
        })}
      />,
    );
    return storage;
  }

  const TWO_ESPN = [
    {
      leagueId: "11",
      name: "Work league",
      season: 2026,
      teams: 10,
      draftType: "snake",
      yourTeam: "Tacos",
    },
    { leagueId: "22", name: "Family", season: 2026, teams: 12, draftType: "snake", yourTeam: null },
  ];
  const espnServer = () =>
    server((one) => {
      if (one.url.endsWith("/espn-leagues")) return { status: 200, body: TWO_ESPN };
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      return { status: 201, body: state() };
    });

  const barSetup = (
    id: string,
    change: Partial<typeof DEFAULT_SETUP> = {},
  ): Record<string, string> => {
    const saved = memory();
    saveSetup(saved, { ...DEFAULT_SETUP, source: { kind: "espn", id }, ...change });
    return { [SETUP_KEY]: saved.getItem(SETUP_KEY) ?? "" };
  };
  const startButton = (): HTMLButtonElement =>
    screen.getByRole<HTMLButtonElement>("button", { name: "Start the practice draft" });
  const posted = (seen: { method: string; body?: string }[]): Record<string, unknown> =>
    JSON.parse(seen.find((s) => s.method === "POST")?.body ?? "{}");

  it("practices in the ESPN league named in the address (#996)", async () => {
    const { fetch, seen } = espnServer();
    setupPage(fetch, {}, "22");
    await screen.findByText(/ESPN league Family \(12 teams, snake\)/);
    fireEvent.click(startButton());
    await screen.findByText("You're on the clock.");
    expect(posted(seen)).toMatchObject({ espnLeague: "22" });
  });

  it("says so when the league in the address isn't kept, and starts nothing in another", async () => {
    const { fetch } = espnServer();
    setupPage(fetch, {}, "99");
    await screen.findByText(/Open this league on ESPN on your computer once/);
    expect(screen.queryByText(/you practice with its settings/)).toBeNull();
    expect(startButton().disabled).toBe(true);
  });

  it("ignores a damaged league number in the address", async () => {
    const { fetch } = espnServer();
    setupPage(fetch, {}, "12ab");
    await screen.findByRole("button", { name: "Start the practice draft" });
    expect(startButton().disabled).toBe(false);
    expect(screen.queryByText(/Open this league on ESPN/)).toBeNull();
  });

  it("practices in the ESPN league chosen in Your league when the extension sent it", async () => {
    const { fetch, seen } = espnServer();
    setupPage(fetch, barSetup("22"));
    await screen.findByText(/ESPN league Family/);
    fireEvent.click(startButton());
    await screen.findByText("You're on the clock.");
    expect(posted(seen)).toMatchObject({ espnLeague: "22" });
  });

  it("waits to know whether the extension sent the league before Start can be pressed", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const { fetch: inner } = espnServer();
    const fetch: PracticeFetch = (url, init) =>
      url.endsWith("/espn-leagues") ? gate.then(() => inner(url, init)) : inner(url, init);
    setupPage(fetch, barSetup("22"));
    await screen.findByText("Looking for your ESPN leagues…");
    expect(startButton().disabled).toBe(true);
    release();
    await screen.findByText(/ESPN league Family/);
    expect(startButton().disabled).toBe(false);
  });

  it("practices with the league's settings, saying so, when the extension did not send it", async () => {
    const { fetch, seen } = espnServer();
    setupPage(fetch, barSetup("99", { teams: 10, slot: 4 }));
    await screen.findByText(/Until then you practice with its settings/);
    fireEvent.click(startButton());
    await screen.findByText("You're on the clock.");
    const body = posted(seen);
    expect(body).toMatchObject({ teams: 10, slot: 4 });
    expect(body.espnLeague).toBeUndefined();
  });

  it("practices with an ESPN league's settings alone when asked", async () => {
    const { fetch, seen } = espnServer();
    setupPage(fetch, barSetup("22", { slot: 2 }));
    await screen.findByText(/ESPN league Family/);
    fireEvent.click(screen.getByRole("radio", { name: "Your league's settings" }));
    expect(screen.queryByText(/ESPN league Family/)).toBeNull();
    fireEvent.click(startButton());
    await screen.findByText("You're on the clock.");
    const body = posted(seen);
    expect(body).toMatchObject({ slot: 2 });
    expect(body.espnLeague).toBeUndefined();
  });

  it("counts a finished practice draft for the ESPN league it was started for", async () => {
    const done = state({ complete: true, yourTurn: false, clock: null });
    const { fetch } = server((one) => {
      if (one.url.endsWith("/espn-leagues")) return { status: 200, body: TWO_ESPN };
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      if (one.url.endsWith("/pick")) return { status: 200, body: done };
      return { status: 201, body: state() };
    });
    const storage = setupPage(fetch, barSetup("22"));
    await screen.findByText(/ESPN league Family/);
    fireEvent.click(startButton());
    await screen.findByText("You're on the clock.");
    expect(loadReady(storage).practiced).toEqual({});
    fireEvent.click(await screen.findByRole("button", { name: "Draft Ja'Marr Chase" }));
    await waitFor(() => expect(Object.keys(loadReady(storage).practiced)).toEqual(["espn:22"]));
    expect(loadReady(storage).practicing).toEqual({});
  });

  it("opens on the Sleeper league in the address even with an ESPN league in the bar", async () => {
    const { fetch } = server((one) =>
      one.url.endsWith("/espn-leagues")
        ? { status: 200, body: TWO_ESPN }
        : { status: 200, body: { teams: [] } },
    );
    setupPage(fetch, barSetup("22"), null, "1180208371531350016");
    await screen.findByText(/Sleeper league 1180208371531350016/);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByText(/ESPN league Family/)).toBeNull();
    // The address league can be left for the bar's league's settings.
    expect(screen.getByRole("radio", { name: "Your league's settings" })).toBeTruthy();
  });

  it("lets a league in the address be left: for the league's settings, or for another league in the bar", async () => {
    const { fetch, seen } = espnServer();
    setupPage(fetch, {}, "99");
    await screen.findByText(/Open this league on ESPN on your computer once/);
    expect(startButton().disabled).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "Your league's settings" }));
    expect(screen.queryByText(/Open this league on ESPN/)).toBeNull();
    expect(startButton().disabled).toBe(false);
    fireEvent.click(startButton());
    await screen.findByText("You're on the clock.");
    expect(posted(seen).espnLeague).toBeUndefined();
  });

  it("drops the league in the address once another league is chosen in the bar", async () => {
    const read = {
      league: {
        teams: 12, lineup: "1qb", scoring: "ppr", bench: 6, flex: 1, tePremium: 0, kicker: true,
        draftType: "snake", slot: null, budget: 200, reversalRound: 0, maxKeepers: 2,
      },
      players: [], costSeason: null, roundsEarlier: 0,
    }; // prettier-ignore
    const { fetch } = server((one) => {
      if (one.url.includes("/keepers/sleeper/")) return { status: 200, body: read };
      if (one.url.endsWith("/espn-leagues")) return { status: 200, body: TWO_ESPN };
      return { status: 200, body: { teams: [] } };
    });
    setupPage(fetch, {}, "99");
    await screen.findByText(/Open this league on ESPN on your computer once/);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Sleeper league link"), {
      target: { value: "1180208371531350016" },
    });
    fireEvent.input(screen.getAllByLabelText("Your Sleeper username")[0] as HTMLElement, {
      target: { value: "me_1" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await screen.findAllByText(/Sleeper league 1180208371531350016/);
    expect(screen.queryByText(/Open this league on ESPN/)).toBeNull();
  });

  it("says to open the league on ESPN, with the extension's link, when none is kept at all", async () => {
    const { fetch } = server(() => ({ status: 200, body: [] }));
    setupPage(fetch, {}, "22");
    await screen.findByText(/Open this league on ESPN on your computer once/);
    expect(screen.getByRole("link", { name: "Get the extension" })).toBeTruthy();
  });

  it("says when the leagues can't be read, and practices with the settings meanwhile", async () => {
    const { fetch } = server(() => ({ status: 401, body: {} }));
    setupPage(fetch, barSetup("22"));
    await screen.findByText(/Sign in to start your practice draft/);
    await waitFor(() => expect(startButton().disabled).toBe(false));
  });

  it("takes an access key itself once the server turns it away", async () => {
    const { fetch, seen } = server((asked) =>
      asked.headers.Authorization === "Bearer otc_good"
        ? { status: 200, body: state() }
        : { status: 401, body: {} },
    );
    const storage = setupPage(fetch);
    expect(screen.queryByLabelText("Access key")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Start the practice draft" }));
    fireEvent.input(await screen.findByLabelText("Access key"), {
      target: { value: "otc_bad" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await waitFor(() =>
      expect(screen.queryByText(/Sign in to start your practice draft/)).toBeNull(),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Start the practice draft" }));
    await screen.findByText(/That key didn't work/);
    fireEvent.input(screen.getByLabelText("Access key"), { target: { value: "otc_good" } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start the practice draft" }));
    await screen.findByText("You're on the clock.");
    expect(seen.at(-1)?.headers.Authorization).toBe("Bearer otc_good");
    expect(JSON.stringify(storage)).toContain("otc_good");
  });

  it("keeps a saved draft through a refusal and comes back to it with a good key", async () => {
    const { fetch } = server((asked) =>
      asked.headers.Authorization === "Bearer otc_good"
        ? { status: 200, body: state() }
        : { status: 401, body: {} },
    );
    const storage = setupPage(fetch, { "ontheclock.practice.v1": DRAFT });
    fireEvent.input(await screen.findByLabelText("Access key"), {
      target: { value: "otc_good" },
    });
    expect(storage.data["ontheclock.practice.v1"]).toBe(DRAFT);
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await screen.findByText("You're on the clock.");
  });

  it("asks for a key during a draft when a pick is refused", async () => {
    let refuse = false;
    const { fetch } = server((asked) => {
      if (refuse) return { status: 401, body: {} };
      return {
        status: 200,
        body: asked.url.includes("/players") ? { players: PLAYERS } : state(),
      };
    });
    setupPage(fetch, { "ontheclock.practice.v1": DRAFT });
    const pick = await screen.findByRole("button", { name: "Draft Ja'Marr Chase" });
    expect(screen.queryByLabelText("Access key")).toBeNull();
    refuse = true;
    fireEvent.click(pick);
    await screen.findByLabelText("Access key");
    refuse = false;
    fireEvent.input(screen.getByLabelText("Access key"), { target: { value: "otc_good" } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await waitFor(() =>
      expect(screen.queryByText(/Sign in to start your practice draft/)).toBeNull(),
    );
  });
});
