import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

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

  it("reads a Sleeper league's teams before starting with it", async () => {
    const { fetch, seen } = server((one) =>
      one.url.includes("/leagues/")
        ? { status: 200, body: { teams: EIGHT } }
        : { status: 201, body: state() },
    );
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory()}
        fetch={fetch}
        createClient={() => ({
          start: () => undefined,
          stop: () => undefined,
          retry: () => undefined,
        })}
      />,
    );
    fireEvent.click(screen.getByRole("radio", { name: "Sleeper league" }));
    const start = screen.getByRole("button", { name: "Start the practice draft" });
    expect((start as HTMLButtonElement).disabled).toBe(true);
    fireEvent.input(screen.getByLabelText(/Sleeper league link/), {
      target: { value: "https://sleeper.com/leagues/1180000000000000001/team" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Find my league's teams" }));
    fireEvent.change(await screen.findByLabelText("Which team is yours?"), {
      target: { value: "4" },
    });
    fireEvent.click(start);
    await screen.findByText("You're on the clock.");
    const body = JSON.parse(seen.find((s) => s.method === "POST")?.body ?? "{}");
    expect(body).toMatchObject({ sleeperLeague: "1180000000000000001", team: "4" });
  });

  it("opens on the league named in the address and reads its teams by itself", async () => {
    const { fetch, seen } = server((one) =>
      one.url.includes("/leagues/")
        ? { status: 200, body: { teams: EIGHT } }
        : { status: 201, body: state() },
    );
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={memory()}
        fetch={fetch}
        leagueFromAddress="1180000000000000001"
      />,
    );
    expect((await screen.findByLabelText<HTMLInputElement>(/Sleeper league link/)).value).toBe(
      "1180000000000000001",
    );
    expect(screen.getByRole("radio", { name: "Sleeper league" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    await screen.findByLabelText("Which team is yours?");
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

  it("drops the offer when the way of practicing changes", async () => {
    openLeague(422, DYNASTY);
    fireEvent.click(screen.getByRole("radio", { name: "Sleeper league" }));
    fireEvent.input(screen.getByLabelText(/Sleeper league link/), {
      target: { value: "1180000000000000001" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Find my league's teams" }));
    await screen.findByText(/dynasty league yet/);
    fireEvent.click(screen.getByRole("radio", { name: "ESPN league" }));
    fireEvent.click(screen.getByRole("radio", { name: "Sleeper league" }));
    expect(screen.queryByText(/dynasty league yet/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Practice with 12 teams" })).toBeNull();
    screen.getByRole("button", { name: "Start the practice draft" });
  });

  it("ignores an address that isn't a league's number", async () => {
    const { fetch, seen } = server(() => ({ status: 201, body: state() }));
    render(
      <PracticeApp serverUrl={BASE} storage={memory()} fetch={fetch} leagueFromAddress="../etc" />,
    );
    await screen.findByRole("button", { name: "Start the practice draft" });
    expect(screen.getByRole("radio", { name: "Settings" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    expect(seen).toEqual([]);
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

  it("opens on the ESPN league named in the address and starts in it (#996)", async () => {
    const { fetch, seen } = espnServer();
    setupPage(fetch, {}, "22");
    const choice = await screen.findByLabelText<HTMLSelectElement>("Which ESPN league?");
    await waitFor(() => expect(choice.value).toBe("22"));
    expect(screen.getByRole("radio", { name: "ESPN league" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await screen.findByText("You're on the clock.");
    const started = seen.find((s) => s.method === "POST");
    expect(JSON.parse(started?.body ?? "{}")).toMatchObject({ espnLeague: "22" });
  });

  it("says so when the league in the address isn't kept, and starts nothing in another", async () => {
    const { fetch } = espnServer();
    setupPage(fetch, {}, "99");
    await screen.findByText(/Open this league on ESPN on your computer once/);
    const start = screen.getByRole("button", { name: "Start the practice draft" });
    expect((start as HTMLButtonElement).disabled).toBe(true);
    // The other modes still work.
    fireEvent.click(screen.getByRole("radio", { name: "Settings" }));
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: "Start the practice draft" }).disabled,
    ).toBe(false);
  });

  it("ignores a damaged league number in the address", async () => {
    const { fetch } = espnServer();
    setupPage(fetch, {}, "12ab");
    await screen.findByRole("button", { name: "Start the practice draft" });
    expect(screen.getByRole("radio", { name: "Settings" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    expect(screen.queryByText(/Open this league on ESPN/)).toBeNull();
  });

  /** The same server, but the list of ESPN leagues answers only when `release()` is called. */
  function slowList(inner: PracticeFetch): { fetch: PracticeFetch; release: () => void } {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const fetch: PracticeFetch = (url, init) =>
      url.endsWith("/espn-leagues") ? gate.then(() => inner(url, init)) : inner(url, init);
    return { fetch, release };
  }

  const barSetup = (id: string): Record<string, string> => {
    const saved = memory();
    saveSetup(saved, { ...DEFAULT_SETUP, source: { kind: "espn", id } });
    return { [SETUP_KEY]: saved.getItem(SETUP_KEY) ?? "" };
  };

  /** The form is touched with `act`, the bar's league answers late, and the form is still
   * on Settings (the check waits a moment after the answer, which comes at once). */
  async function stillOnSettings(act: () => Promise<void>): Promise<void> {
    const { fetch: inner } = espnServer();
    const { fetch, release } = slowList(inner);
    setupPage(fetch, barSetup("22"));
    await act();
    release();
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(screen.getByRole("radio", { name: "Settings" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    expect(screen.queryByLabelText("Which ESPN league?")).toBeNull();
  }

  it("leaves a form alone when a field was changed before the bar's league arrived", async () => {
    await stillOnSettings(async () => {
      const teams = await screen.findByLabelText<HTMLSelectElement>("Teams");
      fireEvent.change(teams, { target: { value: "10" } });
    });
    expect(screen.getByLabelText<HTMLSelectElement>("Teams").value).toBe("10");
  });

  it("leaves a form alone when 'I enter every pick' was pressed before it arrived", async () => {
    await stillOnSettings(async () => {
      fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    });
  });

  it("leaves the mode alone when a mode was tapped before the bar's league arrived", async () => {
    const { fetch: inner } = espnServer();
    const { fetch, release } = slowList(inner);
    setupPage(fetch, barSetup("22"));
    fireEvent.click(await screen.findByRole("radio", { name: "Sleeper league" }));
    release();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.getByRole("radio", { name: "Sleeper league" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    expect(screen.queryByLabelText("Which ESPN league?")).toBeNull();
  });

  it("stays on Settings, saying nothing, when the bar's league isn't kept", async () => {
    const { fetch, seen } = espnServer();
    setupPage(fetch, barSetup("99"));
    await waitFor(() => expect(seen.some((s) => s.url.endsWith("/espn-leagues"))).toBe(true));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.getByRole("radio", { name: "Settings" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    expect(screen.queryByText(/Open this league on ESPN/)).toBeNull();
  });

  it("opens on the Sleeper league in the address even with an ESPN league in the bar", async () => {
    const { fetch } = server((one) =>
      one.url.endsWith("/espn-leagues")
        ? { status: 200, body: TWO_ESPN }
        : { status: 200, body: { teams: [] } },
    );
    setupPage(fetch, barSetup("22"), null, "1180208371531350016");
    expect(
      (await screen.findByRole("radio", { name: "Sleeper league" })).getAttribute("aria-checked"),
    ).toBe("true");
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByLabelText("Which ESPN league?")).toBeNull();
  });

  it("says to open the league on ESPN when none is kept at all", async () => {
    const { fetch } = server(() => ({ status: 200, body: [] }));
    setupPage(fetch, {}, "22");
    await screen.findByText(/Open this league on ESPN on your computer once/);
    expect(screen.queryByLabelText("Which ESPN league?")).toBeNull();
  });

  it("gives the league box a first line while nothing is chosen", async () => {
    const { fetch } = espnServer();
    setupPage(fetch, {}, "99");
    await screen.findByLabelText("Which ESPN league?");
    // (Chromium shows it selected: the browser test checks that.)
    expect(screen.getByText("Choose a league")).toBeTruthy();
  });

  it("starts from the Your league bar's ESPN league when it is kept", async () => {
    const { fetch } = espnServer();
    const saved = memory();
    saveSetup(saved, { ...DEFAULT_SETUP, source: { kind: "espn", id: "22" } });
    setupPage(fetch, { [SETUP_KEY]: saved.getItem(SETUP_KEY) ?? "" });
    const choice = await screen.findByLabelText<HTMLSelectElement>("Which ESPN league?");
    await waitFor(() => expect(choice.value).toBe("22"));
  });

  it("lists the leagues the extension sent and starts with the chosen one", async () => {
    const leagues = [
      {
        leagueId: "11",
        name: "Work league",
        season: 2026,
        teams: 10,
        draftType: "snake",
        yourTeam: "Tacos",
      },
      {
        leagueId: "22",
        name: "Family",
        season: 2026,
        teams: 12,
        draftType: "auction",
        yourTeam: null,
      },
    ];
    const { fetch, seen } = server((one) => {
      if (one.url.endsWith("/espn-leagues")) return { status: 200, body: leagues };
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      return { status: 201, body: state() };
    });
    setupPage(fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "ESPN league" }));
    const choice = await screen.findByLabelText("Which ESPN league?");
    screen.getByRole("option", { name: "Work league (10 teams, snake, you: Tacos)" });
    fireEvent.change(choice, { target: { value: "22" } });
    fireEvent.click(await screen.findByRole("button", { name: "Start the practice draft" }));
    await screen.findByText("You're on the clock.");
    const started = seen.find((s) => s.method === "POST");
    expect(JSON.parse(started?.body ?? "{}")).toMatchObject({ espnLeague: "22" });
  });

  it("counts a finished practice draft for the ESPN league it was started for", async () => {
    const leagues = [
      {
        leagueId: "22",
        name: "Family",
        season: 2026,
        teams: 12,
        draftType: "snake",
        yourTeam: "Me",
      },
    ];
    const done = state({ complete: true, yourTurn: false, clock: null });
    const { fetch } = server((one) => {
      if (one.url.endsWith("/espn-leagues")) return { status: 200, body: leagues };
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      if (one.url.endsWith("/pick")) return { status: 200, body: done };
      return { status: 201, body: state() };
    });
    const storage = memory();
    render(
      <PracticeApp
        serverUrl={BASE}
        storage={storage}
        fetch={fetch}
        createClient={() => ({
          start: () => undefined,
          stop: () => undefined,
          retry: () => undefined,
        })}
      />,
    );
    fireEvent.click(await screen.findByRole("radio", { name: "ESPN league" }));
    fireEvent.change(await screen.findByLabelText("Which ESPN league?"), {
      target: { value: "22" },
    });
    fireEvent.click(await screen.findByRole("button", { name: "Start the practice draft" }));
    await screen.findByText("You're on the clock.");
    expect(loadReady(storage).practiced).toEqual({});
    fireEvent.click(await screen.findByRole("button", { name: "Draft Ja'Marr Chase" }));
    await waitFor(() => expect(Object.keys(loadReady(storage).practiced)).toEqual(["espn:22"]));
    expect(loadReady(storage).practicing).toEqual({});
  });

  it("says how to send a league when there is none", async () => {
    const { fetch } = server(() => ({ status: 200, body: [] }));
    setupPage(fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "ESPN league" }));
    await screen.findByText(/Open your league on fantasy.espn.com/);
    const start = screen.getByRole("button", { name: "Start the practice draft" });
    expect((start as HTMLButtonElement).disabled).toBe(true);
  });

  it("says when the leagues can't be read", async () => {
    const { fetch } = server(() => ({ status: 401, body: {} }));
    setupPage(fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "ESPN league" }));
    await screen.findByText(/Sign in to start your practice draft/);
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
