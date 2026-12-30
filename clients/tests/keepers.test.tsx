import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import type { DraftPick, DraftSnapshot, KeeperPlanOut, LeagueReadOut } from "../src/core/api.gen";
import { buildView, keeperQuery } from "../src/core/view";
import { demoSnapshot } from "../src/demo/scenario";
import { readSummary } from "../src/keepers/FillIn";
import { KeepersApp, signed, verdict } from "../src/keepers/KeepersApp";
import {
  costProblem,
  DEFAULT_FORMAT,
  findPlayers,
  formatFrom,
  formatFromLink,
  candidatesFromRead,
  formatFromSetup,
  loadExtras,
  saveExtras,
  DEFAULT_EXTRAS,
  keepersFromLink,
  leagueIdFrom,
  loadPlan,
  looksLikePlan,
  looksLikeRead,
  parseCost,
  readLeague,
  requestBody,
  resolveLinked,
  type KeepersFetch,
} from "../src/keepers/load";
import { loadChoice, saveChoice } from "../src/league/load";
import {
  DEFAULT_SETUP,
  loadSetup,
  saveSetup,
  withSlots,
  type LeagueSetup,
} from "../src/site/league-setup";
import { Panel } from "../src/ui/Panel";
import { demo, demoState, NOW } from "./helpers";
import { loadLeagueForm } from "../src/site/league-form-later";
import { takeMine } from "../src/site/keepers-mine";

// What "Change" opens is a script of its own: here before the page is drawn.
beforeAll(async () => void (await loadLeagueForm()));

afterEach(cleanup);

const SERVER = "https://otc.example";

function store(): { getItem(k: string): string | null; setItem(k: string, v: string): void } {
  const map = new Map<string, string>();
  return { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => void map.set(k, v) };
}

type Option = KeeperPlanOut["options"][0];

function option(id: string, name: string, extra: Partial<Option> = {}): Option {
  return {
    playerId: id,
    name,
    position: "RB",
    nflTeam: "KC",
    round: 8,
    price: null,
    points: 250,
    value: 150,
    alternative: 60,
    surplus: 90,
    chanceThere: 0.02,
    pickNo: 92,
    keep: true,
    gain: 90,
    ...extra,
  };
}

const PLAN: KeeperPlanOut = {
  unit: "points",
  options: [
    option("1", "Ann Back"),
    option("2", "Bo Tight", { position: "TE", surplus: -20, keep: false, gain: 0, round: 3 }),
  ],
  best: { players: ["1"], gain: 90 },
  others: [{ players: ["1", "2"], gain: 70 }],
  leftOut: [],
  season: "2027",
  source: "madeup",
  standsInFor: null,
  unread: false,
  research: false,
  rounds: 15,
};

type Seen = { url: string; method: string; body: string | undefined; auth: string | undefined };

function fake(answers: Record<string, { status: number; body: unknown }>, seen: Seen[] = []) {
  const fetchFn: KeepersFetch = (url, init) => {
    seen.push({
      url,
      method: init.method ?? "GET",
      body: init.body,
      auth: init.headers.Authorization,
    });
    const key = Object.keys(answers).find((k) => url.includes(k));
    const answer = key === undefined ? { status: 404, body: {} } : answers[key]!;
    return Promise.resolve({ status: answer.status, json: () => Promise.resolve(answer.body) });
  };
  return fetchFn;
}

/** The round of each player on the list: what a folded line says, else what its box holds. */
function listed(): string[] {
  return [...document.querySelectorAll(".otk-list li")].map(
    (line) =>
      line.querySelector("input")?.value ??
      /^Round (\d+)/.exec(line.querySelector(".otk-line")?.textContent ?? "")?.[1] ??
      "",
  );
}

describe("the request", () => {
  it("parses costs by draft type", () => {
    expect(parseCost("8", "snake")).toBe(8);
    expect(parseCost("0", "snake")).toBeNull();
    expect(parseCost("41", "snake")).toBeNull();
    expect(parseCost("x", "snake")).toBeNull();
    expect(parseCost("0", "auction")).toBe(0);
    expect(parseCost("1001", "auction")).toBeNull();
  });

  it("builds a body only when every candidate has a cost", () => {
    const c = { playerId: "1", name: "A", position: "RB", team: null, cost: "8" };
    expect(requestBody(DEFAULT_FORMAT, [])).toBeNull();
    expect(requestBody(DEFAULT_FORMAT, [{ ...c, cost: "" }])).toBeNull();
    const snake = requestBody({ ...DEFAULT_FORMAT, slot: 4 }, [c]) as Record<string, unknown>;
    expect(snake).toEqual({
      league: {
        teams: 12, lineup: "1qb", scoring: "ppr", bench: 6, flex: 1, tePremium: 0, kicker: true,
        draftType: "snake", maxKeepers: 3, slot: 4,
      },
      candidates: [{ playerId: "1", round: 8 }],
    }); // prettier-ignore
    const auction = requestBody({ ...DEFAULT_FORMAT, draftType: "auction" }, [c]) as {
      league: Record<string, unknown>;
      candidates: unknown[];
    };
    expect(auction.league.budget).toBe(200);
    expect(auction.league.slot).toBeUndefined();
    expect(auction.candidates).toEqual([{ playerId: "1", price: 8 }]);
    const third = requestBody({ ...DEFAULT_FORMAT, reversalRound: 3 }, [c]) as {
      league: Record<string, unknown>;
    };
    expect(third.league.reversalRound).toBe(3);
    const linear = requestBody(
      { ...DEFAULT_FORMAT, draftType: "linear", reversalRound: 3, slot: 2 },
      [c],
    ) as { league: Record<string, unknown>; candidates: unknown[] };
    expect(linear.league).toMatchObject({ draftType: "linear", slot: 2 });
    expect(linear.league.reversalRound).toBeUndefined();
    expect(linear.candidates).toEqual([{ playerId: "1", round: 8 }]);
  });

  it("keeps only sane formats, from storage or a link", () => {
    expect(formatFrom({ teams: 99, lineup: "x", draftType: "auction" })).toEqual({
      ...DEFAULT_FORMAT,
      draftType: "auction",
    });
    const s = store();
    expect(loadExtras(s)).toEqual(DEFAULT_EXTRAS);
    s.setItem("ontheclock.keepers.format.v1", "{not json");
    expect(loadExtras(s)).toEqual(DEFAULT_EXTRAS);
    // What the old page saved is kept: the rules it asked, not the league.
    s.setItem(
      "ontheclock.keepers.format.v1",
      JSON.stringify({ teams: 10, maxKeepers: 2, reversalRound: 3, draftType: "linear" }),
    );
    expect(loadExtras(s)).toEqual({ maxKeepers: 2, reversalRound: 3, linear: true });
    saveExtras(s, { maxKeepers: 4, reversalRound: 0, linear: false });
    expect(loadExtras(s)).toEqual({ maxKeepers: 4, reversalRound: 0, linear: false });
    const linked = formatFromLink(
      "?teams=10&lineup=sf&type=auction&slot=3&budget=x",
      DEFAULT_FORMAT,
    );
    expect(linked).toMatchObject({ teams: 10, lineup: "sf", draftType: "auction", slot: 3 });
    expect(linked.budget).toBe(200);
  });

  it("builds the format from Your league and the keeper rules", () => {
    const setup = {
      ...DEFAULT_SETUP,
      teams: 8,
      scoring: "half" as const,
      slot: 5,
      slots: withSlots(DEFAULT_SETUP.slots, { lineup: "sf", flex: 2, bench: 4 }),
    };
    const extras = { maxKeepers: 2, reversalRound: 3, linear: false };
    expect(formatFromSetup(setup, extras)).toMatchObject({
      teams: 8, scoring: "half", lineup: "sf", flex: 2, bench: 4, slot: 5,
      draftType: "snake", reversalRound: 3, maxKeepers: 2,
    }); // prettier-ignore
    expect(formatFromSetup(setup, { ...extras, linear: true })).toMatchObject({
      draftType: "linear",
      reversalRound: 0,
    });
    expect(formatFromSetup({ ...setup, auction: true, budget: 300 }, extras)).toMatchObject({
      draftType: "auction",
      budget: 300,
      reversalRound: 0,
    });
  });

  it("checks the plan's shape", () => {
    expect(looksLikePlan(PLAN)).toBe(true);
    expect(looksLikePlan({ options: [] })).toBe(false);
    expect(looksLikePlan(null)).toBe(false);
  });
});

describe("talking to the server", () => {
  it("posts the plan with the key and reads the answer", async () => {
    const seen: Seen[] = [];
    const loaded = await loadPlan(
      fake({ "/keepers": { status: 200, body: PLAN } }, seen),
      SERVER,
      "k",
      {},
    );
    expect(loaded).toEqual({ kind: "ok", value: PLAN });
    expect(seen[0]).toMatchObject({ method: "POST", auth: "Bearer k", body: "{}" });
  });

  it("says why it was refused", async () => {
    const refused = fake({
      "/keepers": { status: 422, body: { detail: "no candidate has a cost" } },
    });
    expect(await loadPlan(refused, SERVER, "", {})).toEqual({
      kind: "problem",
      message: "no candidate has a cost",
    });
    const key = fake({ "/keepers": { status: 401, body: {} } });
    expect(await loadPlan(key, SERVER, "bad", {})).toEqual({ kind: "needs-key", wrongKey: true });
    const odd = fake({ "/keepers": { status: 200, body: { nope: 1 } } });
    expect((await loadPlan(odd, SERVER, "", {})).kind).toBe("problem");
    const down: KeepersFetch = () => Promise.reject(new Error("offline"));
    expect((await loadPlan(down, SERVER, "", {})).kind).toBe("problem");
  });

  it("never sends the key to a plain http server", async () => {
    const seen: Seen[] = [];
    const answer = await findPlayers(
      fake({ "/players": { status: 401, body: {} } }, seen),
      "http://otc.example",
      "secret",
      "ann",
    );
    expect(seen[0]?.auth).toBeUndefined();
    expect(answer.kind).toBe("problem");
  });
});

describe("the page", () => {
  it("adds a player, takes his round and shows which to keep", async () => {
    const seen: Seen[] = [];
    const fetchFn = fake(
      {
        "/keepers/players": {
          status: 200,
          body: [{ playerId: "1", name: "Ann Back", position: "RB", team: "KC" }],
        },
        "/api/v1/keepers": { status: 200, body: PLAN },
      },
      seen,
    );
    render(<KeepersApp serverUrl={SERVER} storage={store()} fetch={fetchFn} />);
    const compare = screen.getByRole("button", { name: "Compare my keepers" });
    expect((compare as HTMLButtonElement).disabled).toBe(true);
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "ann" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /Ann Back/ }));
    fireEvent.input(screen.getByLabelText("Costs round"), { target: { value: "8" } });
    expect((compare as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(compare);
    await waitFor(() => expect(screen.getByText(/worth about/)).toBeTruthy());
    expect(screen.getByText("Keep")).toBeTruthy();
    expect(screen.getByText("Not worth it")).toBeTruthy();
    expect(screen.getByText(/Next best/).textContent).toContain("Ann Back + Bo Tight (+70)");
    const posted = seen.find((s) => s.method === "POST");
    expect(JSON.parse(posted?.body ?? "{}").candidates).toEqual([{ playerId: "1", round: 8 }]);
    // Another cost is another question: the old answer goes.
    fireEvent.input(screen.getByLabelText("Costs round"), { target: { value: "1" } });
    await waitFor(() => expect(screen.queryByText(/worth about/)).toBeNull());
  });

  it("saves the advice for the league's practice and leads there", async () => {
    localStorage.clear();
    const fetchFn = fake({
      "/keepers/players": {
        status: 200,
        body: [{ playerId: "1", name: "Ann Back", position: "RB", team: "KC" }],
      },
      "/api/v1/keepers": { status: 200, body: PLAN },
    });
    const storage = store();
    storage.setItem("ontheclock.setup.v1", JSON.stringify({ source: { kind: "espn", id: "77" } }));
    render(<KeepersApp serverUrl={SERVER} storage={storage} fetch={fetchFn} />);
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "ann" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /Ann Back/ }));
    fireEvent.input(screen.getByLabelText("Costs round"), { target: { value: "8" } });
    fireEvent.click(screen.getByRole("button", { name: "Compare my keepers" }));
    const link = await screen.findByRole("link", { name: "Practice with these keepers" });
    expect(link.getAttribute("href")).toBe("/app/practice/");
    expect(takeMine("espn:77")).toEqual([
      { player: "1", name: "Ann Back", position: "RB", round: 8 },
    ]);
    localStorage.clear();
  });

  it("drops a late answer to the old question and lets the new one be asked", async () => {
    const waiting: (() => void)[] = [];
    const players = fake({
      "/keepers/players": {
        status: 200,
        body: [{ playerId: "1", name: "Ann Back", position: "RB", team: "KC" }],
      },
    });
    const fetchFn: typeof players = (url, init) =>
      url.endsWith("/api/v1/keepers")
        ? new Promise((done) => {
            waiting.push(() => done({ status: 200, json: () => Promise.resolve(PLAN) }));
          })
        : players(url, init);
    render(<KeepersApp serverUrl={SERVER} storage={store()} fetch={fetchFn} />);
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "ann" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /Ann Back/ }));
    const cost = screen.getByLabelText("Costs round");
    fireEvent.input(cost, { target: { value: "8" } });
    fireEvent.click(screen.getByRole("button", { name: "Compare my keepers" }));
    fireEvent.input(cost, { target: { value: "1" } });
    const again = await screen.findByRole("button", { name: "Work it out again" });
    expect((again as HTMLButtonElement).disabled).toBe(false);
    waiting[0]?.();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText(/worth about/)).toBeNull();
  });

  it("asks for a key when the server wants one", async () => {
    const fetchFn = fake({ "/keepers/players": { status: 401, body: {} } });
    const s = store();
    render(<KeepersApp serverUrl={SERVER} storage={s} fetch={fetchFn} />);
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "ann" },
    });
    const key = await screen.findByLabelText("Access key");
    fireEvent.input(key, { target: { value: "new-key" } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    expect(s.getItem("ontheclock.dashboard.v1")).toContain("new-key");
  });

  it("uses the format a link gives for that visit only", () => {
    const s = store();
    render(
      <KeepersApp
        serverUrl={SERVER}
        storage={s}
        fetch={fake({})}
        search="?type=auction&teams=10"
      />,
    );
    expect(screen.getByText(/This visit uses the draft's own settings/)).toBeTruthy();
    // An auction has no round order or reversal round.
    expect(screen.queryByLabelText("Round order")).toBeNull();
    expect(s.getItem("ontheclock.setup.v1")).toBeNull();
    // Changing anything in the bar goes back to the saved league.
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "8" } });
    expect(screen.queryByText(/This visit uses the draft's own settings/)).toBeNull();
    expect(screen.getByLabelText("Round order")).toBeTruthy();
  });

  it("asks about the league set on any prep page, with no league form of its own", async () => {
    const seen: Seen[] = [];
    const fetchFn = fake(
      {
        "/keepers/players": { status: 200, body: [] },
        "/api/v1/keepers": { status: 200, body: PLAN },
      },
      seen,
    );
    const s = store();
    saveSetup(s, {
      ...DEFAULT_SETUP,
      teams: 8,
      scoring: "half",
      slot: 5,
      slots: withSlots(DEFAULT_SETUP.slots, { lineup: "sf", flex: 2, bench: 4 }),
    });
    render(
      <KeepersApp
        serverUrl={SERVER}
        storage={s}
        fetch={fetchFn}
        search={`?k=${encodeURIComponent("5|Ann Back|1")}`}
      />,
    );
    expect(screen.getByText("8 teams · half PPR · superflex · snake · pick 5")).toBeTruthy();
    expect(screen.queryByLabelText("Lineup")).toBeNull();
    expect(screen.queryByLabelText("Scoring")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Compare my keepers" }));
    await waitFor(() => expect(seen.some((x) => x.method === "POST")).toBe(true));
    const league = JSON.parse(seen.find((x) => x.method === "POST")?.body ?? "{}").league;
    expect(league).toMatchObject({
      teams: 8, scoring: "half", lineup: "sf", flex: 2, bench: 4, slot: 5, draftType: "snake",
    }); // prettier-ignore
  });

  it("sends no draft spot when it isn't known, and one when it is", async () => {
    const seen: Seen[] = [];
    const answers = {
      "/keepers/players": { status: 200, body: [] },
      "/api/v1/keepers": { status: 200, body: PLAN },
    };
    const link = `?k=${encodeURIComponent("5|Ann Back|1")}`;
    const leagueOf = async (s: ReturnType<typeof store>) => {
      seen.length = 0;
      cleanup();
      render(
        <KeepersApp serverUrl={SERVER} storage={s} fetch={fake(answers, seen)} search={link} />,
      );
      fireEvent.click(await screen.findByRole("button", { name: "Compare my keepers" }));
      await waitFor(() => expect(seen.some((x) => x.method === "POST")).toBe(true));
      return JSON.parse(seen.find((x) => x.method === "POST")?.body ?? "{}").league;
    };
    expect(await leagueOf(store())).not.toHaveProperty("slot");
    const old = store();
    old.setItem("ontheclock.keepers.format.v1", JSON.stringify({ teams: 10, slot: 0 }));
    expect(await leagueOf(old)).not.toHaveProperty("slot");
    const known = store();
    saveSetup(known, { ...DEFAULT_SETUP, slot: 7 });
    expect((await leagueOf(known)).slot).toBe(7);
  });

  it("reads the league named in the bar after it changes, until something is typed", async () => {
    const fetchFn = fake({ "/keepers/sleeper/": { status: 200, body: READ } });
    const s = store();
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: "1180000000000000001" } });
    render(<KeepersApp serverUrl={SERVER} storage={s} fetch={fetchFn} />);
    expect(screen.getByLabelText<HTMLInputElement>("League link or id").value).toBe(
      "1180000000000000001",
    );
    // Another league filled in from the bar is the one the box follows.
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.input(screen.getByLabelText("Sleeper league link"), {
      target: { value: "1180000000000000002" },
    });
    fireEvent.input(screen.getAllByLabelText("Your Sleeper username")[0] as HTMLElement, {
      target: { value: "me" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await waitFor(() =>
      expect(screen.getByLabelText<HTMLInputElement>("League link or id").value).toBe(
        "1180000000000000002",
      ),
    );
    // What the person types stays.
    fireEvent.input(screen.getByLabelText("League link or id"), { target: { value: "99999999" } });
    expect(screen.getByLabelText<HTMLInputElement>("League link or id").value).toBe("99999999");
  });

  it("keeps the keeper rules between visits", () => {
    const s = store();
    render(<KeepersApp serverUrl={SERVER} storage={s} fetch={fake({})} />);
    fireEvent.change(screen.getByLabelText("Most keepers"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Round order"), { target: { value: "linear" } });
    expect(loadExtras(s)).toMatchObject({ maxKeepers: 5, linear: true });
    expect(screen.queryByLabelText(/Order flips again in round/)).toBeNull();
  });
});

const READ: LeagueReadOut = {
  leagueName: "Porch League",
  league: {
    teams: 10, lineup: "sf", scoring: "half", bench: 7, flex: 2, tePremium: 0.5, kicker: false, defenders: 0,
    draftType: "snake", reversalRound: 3, slot: 4, budget: 200, maxKeepers: 2, slots: {}, passTd: null, draftDate: null, drafted: false,
    scoringLeftOut: [], catchPoints: null, leagueTeams: null, leagueBudget: null, formatName: "",
  },
  players: [
    { playerId: "1", name: "Ann Back", position: "RB", team: "KC", points: 250, round: 5, price: null, drafted: true },
    { playerId: "2", name: "Bo Tight", position: "TE", team: null, points: 120, round: null, price: null, drafted: false },
    { playerId: "3", name: null, position: null, team: null, points: null, round: 2, price: null, drafted: true },
  ],
  costSeason: "2026",
  roundsEarlier: 1,
}; // prettier-ignore

describe("reading a Sleeper league", () => {
  it("finds the league id in a link or on its own", () => {
    expect(leagueIdFrom("https://sleeper.com/leagues/1180000000000000001/team")).toBe(
      "1180000000000000001",
    );
    expect(leagueIdFrom("1180000000000000001")).toBe("1180000000000000001");
    expect(leagueIdFrom("sleeper.com/leagues/abc")).toBeNull();
    expect(leagueIdFrom("12")).toBeNull();
  });

  it("lists the projected players, blank where nothing was read", () => {
    const candidates = candidatesFromRead(READ);
    expect(candidates.map((c) => [c.playerId, c.cost])).toEqual([
      ["1", "5"],
      ["2", ""],
    ]);
    const gone = " 1 of your players has no projection yet, so he isn't listed.";
    expect(readSummary(READ, candidates)).toBe(
      `Costs are the 2026 draft's rounds, 1 round earlier. Fill in the empty red box: he was a waiver pickup.${gone}`,
    );
    const both = candidates.map((c) => ({ ...c, cost: "" }));
    expect(readSummary({ ...READ, roundsEarlier: 0 }, both)).toBe(
      `Costs are the 2026 draft's rounds. Fill in the 2 empty red boxes: they were waiver pickups.${gone}`,
    );
    const auction = { ...READ, roundsEarlier: 0, league: { ...READ.league, draftType: "auction" } };
    expect(readSummary(auction as LeagueReadOut, [])).toBe(
      `Costs are the 2026 draft's prices.${gone}`,
    );
    const none = readSummary({ ...READ, costSeason: null }, []);
    expect(none).toContain("No finished draft was found");
    expect(looksLikeRead(READ)).toBe(true);
    expect(looksLikeRead({ players: [] })).toBe(false);
  });

  it("says how many players it can't list: none, one or three (#1456)", () => {
    const nameless = (playerId: string) => ({ ...READ.players[2]!, playerId });
    const said = (ids: readonly string[]) =>
      readSummary({ ...READ, players: [...READ.players.slice(0, 2), ...ids.map(nameless)] }, []);
    expect(said([])).not.toContain("projection");
    expect(said(["KC"])).not.toContain("projection"); // a defense stays as before
    expect(said(["3"])).toContain("1 of your players has no projection yet, so he isn't listed.");
    expect(said(["3", "4", "5"])).toContain(
      "3 of your players have no projection yet, so they aren't listed.",
    );
  });

  it("asks the server with the username and rounds earlier", async () => {
    const seen: Seen[] = [];
    const answer = await readLeague(
      fake({ "/keepers/sleeper/": { status: 200, body: READ } }, seen),
      SERVER,
      "k",
      "118",
      " me ",
      1,
    );
    expect(answer.kind).toBe("ok");
    expect(seen[0]?.url).toBe(`${SERVER}/api/v1/keepers/sleeper/118?user=me&roundsEarlier=1`);
  });

  it("fills the page from the league", async () => {
    const fetchFn = fake({ "/keepers/sleeper/": { status: 200, body: READ } });
    const s = store();
    render(<KeepersApp serverUrl={SERVER} storage={s} fetch={fetchFn} />);
    const read = screen.getByRole("button", { name: "Read my league" });
    expect((read as HTMLButtonElement).disabled).toBe(true);
    fireEvent.input(screen.getByLabelText("League link or id"), {
      target: { value: "https://sleeper.com/leagues/1180000000000000001" },
    });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(read);
    await waitFor(() => expect(screen.getByText(/Costs are the 2026 draft's/)).toBeTruthy());
    // The league went into "Your league" (and so every prep page); the rules stayed here.
    expect(screen.getByText(/10 teams · half PPR · superflex · snake/)).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>(/Order flips again in round/).value).toBe("3");
    expect(screen.getByLabelText<HTMLInputElement>("Most keepers").value).toBe("2");
    expect(loadSetup(s)).toMatchObject({
      teams: 10, scoring: "half", slot: 4, source: { kind: "sleeper", id: "1180000000000000001" },
    }); // prettier-ignore
    expect(loadExtras(s)).toEqual({ maxKeepers: 2, reversalRound: 3, linear: false });
    // And it is the League page's league too.
    expect(loadChoice(s)).toEqual({ leagueId: "1180000000000000001", username: "me" });
    expect(listed()).toEqual(["5", ""]);
    expect(s.getItem("ontheclock.keepers.sleeperUser.v1")).toBe("me");
  });

  it("says why a league can't be read", async () => {
    const fetchFn = fake({
      "/keepers/sleeper/": { status: 404, body: { detail: "you have no team in this league" } },
    });
    render(<KeepersApp serverUrl={SERVER} storage={store()} fetch={fetchFn} />);
    fireEvent.input(screen.getByLabelText("League link or id"), {
      target: { value: "1180000000000000001" },
    });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(screen.getByRole("button", { name: "Read my league" }));
    expect((await screen.findByRole("alert")).textContent).toBe("You have no team in this league.");
  });
});

/** Requests that read Sleeper: the bar's read of the league's ticks (#2979) is our own. */
const sleeperReads = (seen: Seen[]) =>
  seen.filter((r) => r.url.includes("sleeper") && !r.url.includes("/prep-done/"));

describe("filling the list in one tap", () => {
  const LEAGUE = "1180000000000000001";

  function known(source: LeagueSetup["source"] = { kind: "sleeper", id: LEAGUE }) {
    const s = store();
    saveSetup(s, { ...DEFAULT_SETUP, source });
    saveChoice(s, { leagueId: LEAGUE, username: "me", name: "Porch" });
    return s;
  }

  function open(s: ReturnType<typeof store>, fetchFn: KeepersFetch, hash = "") {
    render(<KeepersApp serverUrl={SERVER} storage={s} fetch={fetchFn} hash={hash} />);
  }

  const FILL = { name: "Fill in my players" };
  const costs = listed;
  const ok = { "/keepers/sleeper/": { status: 200, body: READ } };

  it("reads nothing until the tap, then lists the players", async () => {
    const seen: Seen[] = [];
    open(known(), fake(ok, seen));
    expect(document.querySelector(".otk-fill-from")?.textContent).toBe("From Porch on Sleeper");
    expect(sleeperReads(seen)).toEqual([]);
    expect(screen.getByText("Use another league or username")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", FILL));
    const note = await screen.findByText(/Costs are the 2026 draft's/);
    expect(seen.map((r) => r.url)).toContain(
      `${SERVER}/api/v1/keepers/sleeper/${LEAGUE}?user=me&roundsEarlier=0`,
    );
    expect(costs()).toEqual(["5", ""]);
    expect(screen.queryByRole("button", FILL)).toBeNull();
    expect(screen.getByText("Read my keepers from Sleeper")).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(note));
  });

  it("does the same for a link that asks for it, without the tap", async () => {
    const seen: Seen[] = [];
    open(known(), fake(ok, seen), "#fill");
    await screen.findByText(/Costs are the 2026 draft's/);
    expect(seen.filter((r) => r.url.includes("/keepers/sleeper/"))).toHaveLength(1);
  });

  it("fills the fold's boxes with what is known, and lets them be emptied", () => {
    open(known(), fake({}));
    expect(screen.getByLabelText<HTMLInputElement>("League link or id").value).toBe(LEAGUE);
    const user = screen.getByLabelText<HTMLInputElement>("Your Sleeper username");
    expect(user.value).toBe("me");
    fireEvent.input(user, { target: { value: "" } });
    expect(user.value).toBe("");
  });

  it("uses the League page's league when Your league names none", () => {
    open(known({ kind: "typed" }), fake({}));
    expect(screen.getByRole("button", FILL)).toBeTruthy();
  });

  it("is not there for an ESPN league, no league, or no username, link or not", () => {
    const seen: Seen[] = [];
    const nameless = store();
    saveSetup(nameless, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: LEAGUE } });
    for (const s of [known({ kind: "espn", id: "123456" }), store(), nameless]) {
      open(s, fake(ok, seen), "#fill");
      expect(screen.queryByRole("button", FILL)).toBeNull();
      expect(screen.getByLabelText("Add a player (type a name)")).toBeTruthy();
      cleanup();
    }
    expect(sleeperReads(seen)).toEqual([]);
  });

  it("says in one sentence what went wrong, and typing still works", async () => {
    const cases = [
      [{ status: 200, body: { ...READ, players: [] } }, "Your team has no players on Sleeper yet, so add them by name."],
      [{ status: 200, body: { ...READ, players: READ.players.slice(2) } }, "None of your players has a projection yet, so there is nobody to compare."],
      [{ status: 404, body: { detail: "you have no team in this league" } }, "You have no team in this league."],
      [{ status: 500, body: {} }, /^Something went wrong on our side/],
    ] as const; // prettier-ignore
    for (const [answer, text] of cases) {
      const s = known();
      open(
        s,
        fake({
          "/keepers/sleeper/": answer,
          "/keepers/players": {
            status: 200,
            body: [{ playerId: "9", name: "Cy Wide", position: "WR", team: "KC" }],
          },
        }),
      );
      fireEvent.click(screen.getByRole("button", FILL));
      expect((await screen.findByRole("alert")).textContent).toMatch(text);
      // Nothing was taken from a read that gave nobody.
      expect(loadSetup(s).teams).toBe(DEFAULT_SETUP.teams);
      expect(screen.getByRole("button", FILL)).toBeTruthy();
      fireEvent.click(screen.getByRole("button", { name: "Change league or username" }));
      expect(document.activeElement).toBe(screen.getByLabelText("Your Sleeper username"));
      fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
        target: { value: "Cy" },
      });
      fireEvent.click(await screen.findByRole("button", { name: /Cy Wide/ }));
      expect(costs()).toEqual([""]);
      cleanup();
    }
  });

  /** Another league filled in from the bar's Change form, as a person does it. */
  async function switchLeague(id: string): Promise<void> {
    fireEvent.click(screen.getByRole("button", { name: /^Change/ }));
    fireEvent.input(await screen.findByLabelText(/Sleeper league link/i), {
      target: { value: id },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
  }

  it("doesn't keep one league's players and costs under another league", async () => {
    const s = known();
    open(s, fake(ok));
    fireEvent.click(screen.getByRole("button", FILL));
    await screen.findByText(/Costs are the 2026 draft's/);
    await switchLeague("1180000000000000002");
    await waitFor(() => expect(loadSetup(s).source).toMatchObject({ id: "1180000000000000002" }));
    await waitFor(() => expect(screen.queryByText(/Costs are the 2026 draft's/)).toBeNull());
    expect(costs()).toEqual([]);
    expect(screen.getByRole("button", FILL)).toBeTruthy();
  });

  it("drops an answer for a league left while it was being read, and reads the new one", async () => {
    const s = known();
    s.setItem("ontheclock.keepers.sleeperUser.v1", "me");
    let arrive: () => void = () => undefined;
    const slow = fake(ok);
    let first = true;
    open(s, (url, init) => {
      if (!first || !url.includes("/keepers/sleeper/")) return slow(url, init);
      first = false;
      return new Promise((resolve) => {
        arrive = () => void slow(url, init).then(resolve);
      });
    });
    fireEvent.click(screen.getByRole("button", FILL));
    await switchLeague("1180000000000000002");
    await waitFor(() => expect(loadSetup(s).source).toMatchObject({ id: "1180000000000000002" }));
    arrive();
    await new Promise((done) => setTimeout(done, 20));
    expect(loadSetup(s).source).toMatchObject({ id: "1180000000000000002" });
    expect(costs()).toEqual([]);
    fireEvent.click(screen.getByRole("button", FILL));
    await screen.findByText(/Costs are the 2026 draft's/);
  });

  it("keeps players typed by hand when the league changes", async () => {
    const s = known();
    s.setItem("ontheclock.keepers.sleeperUser.v1", "me");
    const found = [{ playerId: "9", name: "Cy Wide", position: "WR", team: "KC" }];
    open(s, fake({ ...ok, "/keepers/players": { status: 200, body: found } }));
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "Cy" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /Cy Wide/ }));
    await switchLeague("1180000000000000002");
    await waitFor(() => expect(loadSetup(s).source).toMatchObject({ id: "1180000000000000002" }));
    expect(costs()).toEqual([""]);
  });

  it("asks before it replaces players typed by hand, and keeps them on a no", async () => {
    const s = known();
    open(s, fake(ok));
    fireEvent.click(screen.getByRole("button", FILL));
    await screen.findByText(/Costs are the 2026 draft's/);
    // A list just as it was read is read again without a question.
    fireEvent.click(screen.getByRole("button", { name: "Read my league" }));
    await waitFor(() => expect(screen.getAllByText(/Costs are the 2026 draft's/)).toHaveLength(1));
    // The person gives a cost: now the list is theirs.
    fireEvent.input(screen.getByLabelText("Costs round"), {
      target: { value: "9" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Read my league" }));
    await screen.findByText(/Your list already has 2 players/);
    expect(costs()).toEqual(["5", "9"]);
    fireEvent.click(screen.getByRole("button", { name: "Keep my list" }));
    expect(costs()).toEqual(["5", "9"]);
    expect(screen.queryByText(/Your list already has/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Read my league" }));
    fireEvent.click(await screen.findByRole("button", { name: "Replace my list" }));
    expect(costs()).toEqual(["5", ""]);
  });

  it("asks about a player added while the read was on its way", async () => {
    let give: (() => void) | undefined;
    const fetchFn: KeepersFetch = (url) =>
      url.includes("/keepers/sleeper/")
        ? new Promise((done) => {
            give = () => done({ status: 200, json: () => Promise.resolve(READ) });
          })
        : Promise.resolve({
            status: 200,
            json: () =>
              Promise.resolve([{ playerId: "9", name: "Cy Wide", position: "WR", team: "KC" }]),
          });
    open(known(), fetchFn, "#fill");
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "Cy" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /Cy Wide/ }));
    give?.();
    await screen.findByText(/Your list already has a player/);
    expect(costs()).toEqual([""]);
  });
});

describe("keepers named by the panel's link", () => {
  it("reads only well-formed entries", () => {
    expect(keepersFromLink("?k=5|Ann%20Back|1&k=x|Bad&k=3|A&k=7|Bo%20Tight")).toEqual([
      { cost: "5", name: "Ann Back", playerId: "1" },
      { cost: "7", name: "Bo Tight", playerId: null },
    ]);
  });

  it("uses a Sleeper id as it is and looks a name up", async () => {
    const asked: string[] = [];
    const found = await resolveLinked(
      [
        { cost: "5", name: "Ann Back", playerId: "1" },
        { cost: "7", name: "bo tight", playerId: null },
        { cost: "9", name: "Nobody", playerId: null },
      ],
      (name) => {
        asked.push(name);
        const players =
          name === "Nobody"
            ? []
            : [
                { playerId: "8", name: "Bo Tightly", position: "TE", team: null },
                { playerId: "2", name: "Bo Tight", position: "TE", team: "KC" },
              ];
        return Promise.resolve({ kind: "ok", value: players });
      },
    );
    expect(asked).toEqual(["bo tight", "Nobody"]);
    expect(found.map((c) => [c.playerId, c.cost])).toEqual([
      ["1", "5"],
      ["2", "7"],
    ]);
  });

  it("lists them on opening", async () => {
    const fetchFn = fake({
      "/keepers/players": {
        status: 200,
        body: [{ playerId: "2", name: "Bo Tight", position: "TE", team: "KC" }],
      },
    });
    render(
      <KeepersApp serverUrl={SERVER} storage={store()} fetch={fetchFn} search="?k=7|Bo%20Tight" />,
    );
    await waitFor(() => expect(screen.getByText("Bo Tight")).toBeTruthy());
    expect(listed()).toEqual(["7"]);
  });
});

describe("words", () => {
  it("signs numbers and gives verdicts", () => {
    expect(signed(12.4)).toBe("+12");
    expect(signed(-3)).toBe("−3");
    expect(signed(0)).toBe("0");
    expect(verdict(option("1", "A", { surplus: -1, keep: false }))).toBe("Not worth it");
    expect(verdict(option("1", "A", { surplus: 5, keep: false }))).toBe(
      "Good, but not with the rest",
    );
  });
});

describe("the panel's keeper hint", () => {
  function keeperSnapshot(status: "pre_draft" | "drafting", kind: "keeper" | "redraft") {
    const base = demoSnapshot(demo());
    return {
      ...base,
      status,
      context: { ...base.context, leagueKind: kind, status },
    } as DraftSnapshot;
  }

  it("links to the keeper page with the draft's format before a keeper draft", () => {
    const query = keeperQuery(keeperSnapshot("pre_draft", "keeper"), 7);
    expect(query).not.toBeNull();
    const q = new URLSearchParams(query ?? "");
    expect(q.get("type")).toBe("snake");
    expect(q.get("slot")).toBe("7");
    expect(Number(q.get("teams"))).toBeGreaterThan(1);
    expect(formatFromLink(query ?? "", DEFAULT_FORMAT).slot).toBe(7);
  });

  it("carries the reversal round, a linear draft and the person's keepers", () => {
    const base = keeperSnapshot("pre_draft", "keeper");
    const first = base.picks[0];
    if (first === undefined) throw new Error("the demo has picks");
    const kept = (round: number, slot: number, name: string, id: string): DraftPick => ({
      ...first,
      round,
      draftSlot: slot,
      isKeeper: true,
      platform: "sleeper",
      player: { ...first.player, name, platformId: id },
    });
    const snapshot = {
      ...base,
      context: {
        ...base.context,
        settings: { ...base.context.settings, draftType: "snake", reversalRound: 3 },
      },
      picks: [kept(5, 7, "Ann Back", "1"), kept(6, 2, "Not Mine", "9"), { ...first }],
    } as DraftSnapshot;
    const q = new URLSearchParams(keeperQuery(snapshot, 7) ?? "");
    expect(q.get("rr")).toBe("3");
    expect(q.getAll("k")).toEqual(["5|Ann Back|1"]);
    expect(formatFromLink(`?${q.toString()}`, DEFAULT_FORMAT).reversalRound).toBe(3);
    const espn = {
      ...snapshot,
      picks: [{ ...kept(5, 7, "Ann Back", "4040"), platform: "espn" }],
    } as DraftSnapshot;
    expect(new URLSearchParams(keeperQuery(espn, 7) ?? "").getAll("k")).toEqual(["5|Ann Back"]);
    const linear = {
      ...snapshot,
      context: {
        ...snapshot.context,
        settings: { ...snapshot.context.settings, draftType: "linear", reversalRound: 0 },
      },
    } as DraftSnapshot;
    const lq = new URLSearchParams(keeperQuery(linear, 7) ?? "");
    expect([lq.get("type"), lq.get("rr")]).toEqual(["linear", null]);
  });

  it("says nothing in a redraft or once the draft is on", () => {
    expect(keeperQuery(keeperSnapshot("pre_draft", "redraft"), 7)).toBeNull();
    expect(keeperQuery(keeperSnapshot("drafting", "keeper"), 7)).toBeNull();
  });

  it("shows the hint, with a link where the page is known", () => {
    const view = { ...buildView(demoState(), 7, NOW), keepers: "?teams=12" };
    render(<Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} keepersPage="keepers/" />);
    const link = screen.getByRole("link", { name: "the Keepers page" });
    expect(link.getAttribute("href")).toBe("keepers/?teams=12");
    cleanup();
    render(<Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} />);
    expect(screen.getByText(/dashboard's Keepers page/)).toBeTruthy();
  });
});

describe("why Compare is off", () => {
  const cand = (id: string, cost: string) => ({
    playerId: id,
    name: `Player ${id}`,
    position: "RB",
    team: "KC",
    cost,
  });
  it("is silent with no players or with every cost set", () => {
    expect(costProblem(DEFAULT_FORMAT, [])).toBeNull();
    expect(costProblem(DEFAULT_FORMAT, [cand("A", "5")])).toBeNull();
  });
  it("counts and names the players missing a round, up to three", () => {
    expect(costProblem(DEFAULT_FORMAT, [cand("A", "5"), cand("B", "")])).toBe(
      "1 player still needs a round (1 to 40): Player B.",
    );
    const four = ["A", "B", "C", "D"].map((id) => cand(id, ""));
    expect(costProblem(DEFAULT_FORMAT, four)).toBe(
      "4 players still need a round (1 to 40): Player A, Player B, Player C and 1 more.",
    );
  });
  it("treats a round out of range as missing", () => {
    expect(costProblem(DEFAULT_FORMAT, [cand("A", "99")])).toContain("Player A");
  });
  it("says price in an auction", () => {
    expect(costProblem({ ...DEFAULT_FORMAT, draftType: "auction" }, [cand("A", "")])).toBe(
      "1 player still needs a price in dollars: Player A.",
    );
  });
  it("shows on the page and marks the fields", async () => {
    const fetchFn = fake({
      "/keepers/players": {
        status: 200,
        body: [{ playerId: "1", name: "Ann Back", position: "RB", team: "KC" }],
      },
    });
    render(<KeepersApp serverUrl={SERVER} storage={store()} fetch={fetchFn} />);
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "ann" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /Ann Back/ }));
    expect(screen.getByText("1 player still needs a round (1 to 40): Ann Back.")).toBeTruthy();
    expect(screen.getByLabelText("Costs round").getAttribute("aria-invalid")).toBe("true");
    fireEvent.input(screen.getByLabelText("Costs round"), { target: { value: "8" } });
    expect(screen.queryByText(/still needs/)).toBeNull();
    expect(screen.getByLabelText("Costs round").getAttribute("aria-invalid")).toBe("false");
  });
});

describe("the answer first (#3198)", () => {
  const asked: string[] = [];
  const answering = (read: unknown) => {
    asked.length = 0;
    const inner = fake({
      "/keepers/sleeper/": { status: 200, body: read },
      "/api/v1/keepers": { status: 200, body: PLAN },
    });
    return ((url: string, init?: { method?: string }) => {
      if (init?.method === "POST") asked.push(url);
      return inner(url, init as never);
    }) as typeof inner;
  };
  const full = {
    ...READ,
    players: READ.players.map((p) => ({ ...p, round: p.round ?? 9 })),
  };
  const fill = () => fireEvent.click(screen.getByRole("button", { name: "Fill in my players" }));
  const start = (read: unknown) => {
    const s = store();
    saveSetup(s, {
      ...DEFAULT_SETUP,
      source: { kind: "sleeper", id: "1180000000000000001", name: "Sunday Crew" },
    });
    s.setItem("ontheclock.keepers.sleeperUser.v1", "me");
    render(<KeepersApp serverUrl={SERVER} storage={s} fetch={answering(read)} />);
  };

  it("works it out once after a fill, over a folded list, and not again on a change", async () => {
    start(full);
    fill();
    expect(await screen.findByText(/worth about/)).toBeTruthy();
    expect(asked).toHaveLength(1);
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings.indexOf("Which to keep")).toBeLessThan(
      headings.indexOf("Players you may keep"),
    );
    expect(screen.queryByLabelText("Costs round")).toBeNull();
    const pencil = screen.getAllByRole("button", { name: /^Edit / })[0] as HTMLElement;
    fireEvent.click(pencil);
    const box = screen.getByLabelText("Costs round");
    await waitFor(() => expect(document.activeElement).toBe(box));
    expect(pencil.getAttribute("aria-expanded")).toBe("true");
    fireEvent.input(box, { target: { value: "2" } });
    expect(await screen.findByText("Changed.")).toBeTruthy();
    expect(screen.queryByText(/worth about/)).toBeNull();
    expect(asked).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Work it out again" }));
    expect(await screen.findByText(/worth about/)).toBeTruthy();
    expect(asked).toHaveLength(2);
  });

  it("asks nothing while a player has no cost, and opens his line", async () => {
    start(READ);
    fill();
    expect(await screen.findByText(/1 player still needs a round/)).toBeTruthy();
    expect(asked).toHaveLength(0);
    expect(screen.getAllByLabelText("Costs round")).toHaveLength(1);
  });

  it("keeps the button with the list once two players are typed by hand", async () => {
    const found = [
      { playerId: "1", name: "Ann Back", position: "RB", team: "KC" },
      { playerId: "2", name: "Bo Tight", position: "TE", team: "KC" },
    ];
    render(
      <KeepersApp
        serverUrl={SERVER}
        storage={store()}
        fetch={fake({
          "/keepers/players": { status: 200, body: found },
          "/api/v1/keepers": { status: 200, body: PLAN },
        })}
      />,
    );
    for (const player of found) {
      fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
        target: { value: player.name },
      });
      fireEvent.click(await screen.findByRole("button", { name: new RegExp(player.name) }));
    }
    const compare = () => screen.getByRole("button", { name: "Compare my keepers" });
    expect(compare().closest(".otk-stick")).not.toBeNull();
    for (const box of screen.getAllByLabelText("Costs round")) {
      fireEvent.input(box, { target: { value: "8" } });
    }
    fireEvent.click(compare());
    expect(await screen.findByText(/worth about/)).toBeTruthy();
    expect(document.querySelector(".otk-stick")).toBeNull();
    // Boxes typed into stay open.
    expect(screen.getAllByLabelText("Costs round")).toHaveLength(2);
  });
});
